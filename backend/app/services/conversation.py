"""The DM conversation state machine.

    photo/video ──► analyze ──► location in text? ──yes──► route ──► confirm (YES / NO / EDIT LOCATION)
                                      │no                    ▲              │YES          │EDIT
                                      ▼                      │              ▼             ▼
                              ask for pin or address ────────┘          submit       ask again
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.constants import CONFIRM_NO, CONFIRM_YES, EDIT_LOCATION
from app.models import Conversation, ConversationState, MessageLog, Report, ReportStatus
from app.services import eaiser
from app.services.geocoding import GeoResult, geocode_text, reverse_geocode
from app.services.instagram import Attachment, InboundMessage, InstagramClient
from app.services.jurisdiction import route, supported_cities
from app.services.media import MediaError, download_media, load_images_for_analysis, public_media_url
from app.services.vision import get_vision_provider

log = logging.getLogger(__name__)

ASK_LOCATION = (
    "Thanks for reporting this! Where is this issue located?\n\n"
    "You can share a location pin 📍, or just type the address or nearest intersection "
    "(e.g. \"Mission Blvd & Washington Blvd, Fremont\")."
)
LOCATION_NOT_FOUND = (
    "I couldn't find that location. Could you add a cross street or the city? "
    "(e.g. \"Mission Blvd & Washington Blvd, Fremont\")"
)
GAVE_UP_LOCATION = (
    "I couldn't pin down that location, so I've saved your report for our team to review. "
    "Thanks for letting us know!"
)
HELP = (
    "Hi! Send me a photo or video of a civic issue (pothole, graffiti, broken streetlight, "
    "illegal dumping, etc.) and I'll report it to the right city department."
)
CONFIRM_BUTTONS = [("Yes", CONFIRM_YES), ("No", CONFIRM_NO), ("Edit location", EDIT_LOCATION)]

# Issue types read without "a" ("This is graffiti", not "This is a graffiti").
UNCOUNTABLE_ISSUES = {"graffiti", "illegal dumping", "sidewalk damage", "flooding"}

YES_WORDS ={"yes", "y", "yep", "yeah", "submit", "ok", "okay", "sure", "confirm"}
NO_WORDS = {"no", "n", "nope", "cancel", "stop"}
EDIT_WORDS = {"edit", "edit location", "wrong", "wrong location", "change location", "location"}


# ---------- Helpers ----------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _get_conversation(db: Session, user_id: str) -> Conversation:
    convo = db.get(Conversation, user_id)
    if convo is None:
        convo = Conversation(instagram_user_id=user_id, state=ConversationState.IDLE.value)
        db.add(convo)
        db.flush()
    return convo


def _set_state(convo: Conversation, state: ConversationState, report: Report | None = None) -> None:
    convo.state = state.value
    convo.report_id = report.id if report else None


def _short_address(address: str | None, city: str | None) -> str:
    """Nominatim returns very long display names; keep the first two parts plus the city."""
    if not address:
        return city or "Unknown"
    parts = [p.strip() for p in address.split(",")][:2]
    if city and city not in parts:
        parts.append(city)
    return ", ".join(parts)


def _issue_phrase(issue_type: str | None) -> str:
    """'This is a pothole' / 'This is graffiti' / 'This issue'."""
    if not issue_type or issue_type == "other":
        return "This issue"
    article = "" if issue_type in UNCOUNTABLE_ISSUES else "a "
    return f"This is {article}{issue_type}"


def _submitted_message(report: Report) -> str:
    agency = report.agency + (f" ({report.department})" if report.department else "")
    text = f"✅ {_issue_phrase(report.issue_type)}. I reported it to {agency}.\n\n"
    if template := get_settings().report_info_url:
        text += f"More info: {template.format(tracking_id=report.tracking_id)}\n"
    text += f"Tracking ID: {report.tracking_id}\n\nThanks for helping keep {report.city} in good shape!"
    return text


def _send(db: Session, report: Report | None, user_id: str, text: str, buttons=None) -> None:
    InstagramClient(db).send_message(user_id, text, buttons, report_id=report.id if report else None)


def _parse_choice(msg: InboundMessage) -> str | None:
    if msg.quick_reply_payload in (CONFIRM_YES, CONFIRM_NO, EDIT_LOCATION):
        return msg.quick_reply_payload
    text = (msg.text or "").strip().lower().rstrip("!.")
    if text in YES_WORDS:
        return CONFIRM_YES
    if text in NO_WORDS:
        return CONFIRM_NO
    if text in EDIT_WORDS:
        return EDIT_LOCATION
    return None


# ---------- Entry points ----------

def handle_message(db: Session, msg: InboundMessage) -> None:
    convo = _get_conversation(db, msg.sender_id)
    report = db.get(Report, convo.report_id) if convo.report_id else None

    db.add(
        MessageLog(
            instagram_user_id=msg.sender_id,
            report_id=report.id if report else None,
            direction="in",
            text=msg.text or msg.quick_reply_payload or ", ".join(a.type for a in msg.attachments) or None,
        )
    )

    if msg.media:
        start_report(db, convo, msg, msg.media[0])
    elif report and convo.state == ConversationState.AWAITING_CONFIRMATION.value:
        handle_confirmation(db, convo, report, msg)
    elif report and convo.state == ConversationState.AWAITING_LOCATION.value:
        handle_location_reply(db, convo, report, msg)
    elif msg.text:
        # IG delivers text and photos as separate messages; hold onto text in case a photo follows.
        convo.pending_text = msg.text
        convo.pending_text_at = _now()
        _send(db, None, msg.sender_id, HELP)
    else:
        _send(db, None, msg.sender_id, HELP)


def handle_mention(db: Session, payload: dict) -> None:
    """@mention in a post caption or comment. We can't DM the user to confirm, so the
    report is analyzed and routed, then left as pending_review for an admin to submit."""
    value = payload.get("value", {})
    media_id = value.get("media_id")
    media = InstagramClient(db).get_media(media_id) if media_id else None
    if not media or not media.get("media_url"):
        log.info("Mention %s: media unavailable (mock mode or missing permissions)", media_id)
        return

    report = Report(
        instagram_user_id=str(media.get("username") or payload.get("sender_id") or "unknown"),
        instagram_message_id=f"mention:{media_id}",
        media_url=media["media_url"],
        caption=media.get("caption"),
        status=ReportStatus.ANALYZING.value,
    )
    db.add(report)
    db.flush()
    analysis = _analyze(db, report)
    if analysis is None:
        return
    if analysis.location_text and (geo := geocode_text(db, analysis.location_text)):
        _apply_location(report, geo, "caption", analysis.location_text)
        if routing := route(db, report.city, report.issue_type):
            report.agency, report.department = routing.agency, routing.department
            report.submission_method = routing.submission_method
    report.status = ReportStatus.PENDING_REVIEW.value


def notify_failure(db: Session, user_id: str) -> None:
    convo = _get_conversation(db, user_id)
    if convo.report_id and (report := db.get(Report, convo.report_id)):
        if report.status in (ReportStatus.RECEIVED.value, ReportStatus.ANALYZING.value):
            report.status = ReportStatus.FAILED.value
    _set_state(convo, ConversationState.IDLE)
    _send(db, None, user_id, "Sorry, something went wrong on our end. Please try sending your photo again.")


# ---------- Steps ----------

def _analyze(db: Session, report: Report):
    """Download + classify. Returns the analysis, or None (report marked failed) on error."""
    try:
        report.media_path, report.media_type = download_media(report.media_url, f"report_{report.id}")
        images = load_images_for_analysis(report.media_path, report.media_type)
        analysis = get_vision_provider().analyze(images, report.caption)
    except MediaError as e:
        report.status, report.error = ReportStatus.FAILED.value, str(e)
        return None
    report.issue_type = analysis.issue_type
    report.severity = analysis.severity
    report.confidence = analysis.confidence
    report.description = analysis.description
    report.ai_needs_confirmation = analysis.needs_confirmation
    report.ai_raw = analysis.to_dict()
    return analysis


def start_report(db: Session, convo: Conversation, msg: InboundMessage, media: Attachment) -> None:
    # A new photo replaces any unfinished report.
    if convo.report_id and (old := db.get(Report, convo.report_id)):
        if old.status in (ReportStatus.AWAITING_LOCATION.value, ReportStatus.AWAITING_CONFIRMATION.value):
            old.status = ReportStatus.ABANDONED.value

    caption = msg.text
    window = timedelta(seconds=get_settings().pending_text_window_sec)
    pending_at = convo.pending_text_at
    if pending_at is not None and pending_at.tzinfo is None:  # sqlite drops tzinfo
        pending_at = pending_at.replace(tzinfo=timezone.utc)
    if not caption and convo.pending_text and pending_at and _now() - pending_at < window:
        caption = convo.pending_text
    convo.pending_text = convo.pending_text_at = None

    report = Report(
        instagram_user_id=msg.sender_id,
        instagram_message_id=msg.message_id,
        media_url=media.url,
        caption=caption,
        status=ReportStatus.ANALYZING.value,
    )
    db.add(report)
    db.flush()
    _set_state(convo, ConversationState.IDLE, report)

    analysis = _analyze(db, report)
    if analysis is None:
        _set_state(convo, ConversationState.IDLE)
        _send(db, report, msg.sender_id, "Sorry, I couldn't open that photo/video. Could you try sending it again?")
        return

    # Path A: location already in the caption
    if analysis.location_text and (geo := geocode_text(db, analysis.location_text)):
        _apply_location(report, geo, "caption", analysis.location_text)
        _route_and_confirm(db, convo, report)  # asks for a corrected location itself if out of area
        return

    # Path B: ask
    _ask_for_location(db, convo, report, ASK_LOCATION)


def _ask_for_location(db: Session, convo: Conversation, report: Report, text: str) -> None:
    report.status = ReportStatus.AWAITING_LOCATION.value
    _set_state(convo, ConversationState.AWAITING_LOCATION, report)
    _send(db, report, report.instagram_user_id, text)


def _apply_location(report: Report, geo: GeoResult, source: str, text: str | None) -> None:
    report.latitude, report.longitude = geo.latitude, geo.longitude
    report.address, report.city = geo.address, geo.city
    report.location_source, report.location_text = source, text


def _location_failed(db: Session, convo: Conversation, report: Report) -> None:
    report.location_attempts += 1
    if report.location_attempts >= get_settings().max_location_attempts:
        report.status = ReportStatus.NEEDS_LOCATION.value
        _set_state(convo, ConversationState.IDLE)
        _send(db, report, report.instagram_user_id, GAVE_UP_LOCATION)
        return
    _ask_for_location(db, convo, report, LOCATION_NOT_FOUND)


def handle_location_reply(db: Session, convo: Conversation, report: Report, msg: InboundMessage) -> None:
    geo: GeoResult | None = None
    if pin := msg.location:
        geo = reverse_geocode(pin.latitude, pin.longitude) or GeoResult(
            pin.latitude, pin.longitude, pin.title or f"{pin.latitude:.5f}, {pin.longitude:.5f}", None
        )
        source, text = "pin", pin.title
    elif msg.text:
        geo = geocode_text(db, msg.text)
        source, text = "reply_text", msg.text
    else:
        _send(db, report, report.instagram_user_id, "Please share a location pin 📍 or type the address.")
        return

    if geo is None:
        _location_failed(db, convo, report)
        return
    _apply_location(report, geo, source, text)
    _route_and_confirm(db, convo, report)


def _route_and_confirm(db: Session, convo: Conversation, report: Report) -> bool:
    """Route the report and ask for confirmation. Returns False if the location is outside coverage
    (the report is left as unsupported_area for the team to review, and the user is told so)."""
    routing = route(db, report.city, report.issue_type or "other")
    if routing is None:
        cities = ", ".join(supported_cities(db))
        where = report.city or "That area"
        report.status = ReportStatus.UNSUPPORTED_AREA.value
        _set_state(convo, ConversationState.IDLE)
        _send(
            db,
            report,
            report.instagram_user_id,
            f"Thanks for reporting this! {where} isn't one of the cities we've rolled out in yet "
            f"(currently {cities}), so someone on our team will take a look at it.",
        )
        return False

    report.city = routing.city
    report.agency, report.department = routing.agency, routing.department
    report.submission_method = routing.submission_method
    report.status = ReportStatus.AWAITING_CONFIRMATION.value
    _set_state(convo, ConversationState.AWAITING_CONFIRMATION, report)

    detected = report.issue_type or "other"
    if report.ai_needs_confirmation:
        detected += " (I'm not 100% sure, so please double-check)"
    agency = routing.agency + (f" ({routing.department})" if routing.department else "")
    _send(
        db,
        report,
        report.instagram_user_id,
        f"Detected: {detected}\nSeverity: {report.severity}\n\n"
        f"Location:\n{_short_address(report.address, report.city)}\n\n"
        f"Agency:\n{agency}\n\n"
        "Submit report?",
        CONFIRM_BUTTONS,
    )
    return True


def handle_confirmation(db: Session, convo: Conversation, report: Report, msg: InboundMessage) -> None:
    choice = _parse_choice(msg)
    user = report.instagram_user_id

    if choice == CONFIRM_YES:
        result = submit(report)
        _set_state(convo, ConversationState.IDLE)
        if result["success"]:
            _send(db, report, user, _submitted_message(report))
        else:
            _send(db, report, user, "Sorry, I couldn't submit your report right now. Our team will retry it shortly.")
    elif choice == CONFIRM_NO:
        report.status = ReportStatus.CANCELLED.value
        _set_state(convo, ConversationState.IDLE)
        _send(db, report, user, "No problem, I won't submit it. Send another photo anytime.")
    elif choice == EDIT_LOCATION:
        report.location_attempts = 0
        _ask_for_location(db, convo, report, "Sure! What's the correct location? Share a location pin 📍 or type the address.")
    else:
        _send(db, report, user, "Please tap Yes, No, or Edit location.", CONFIRM_BUTTONS)


def submit(report: Report) -> dict:
    """Submit to Eaiser and update the report. Also used by the admin 'submit' endpoint."""
    result = eaiser.submit_report(
        issue_type=report.issue_type or "other",
        description=report.description or "",
        location={
            "latitude": report.latitude,
            "longitude": report.longitude,
            "address": report.address,
            "city": report.city,
        },
        image_url=public_media_url(report.media_path),
        agency={
            "name": report.agency,
            "department": report.department,
            "submission_method": report.submission_method,
        },
    )
    if result["success"]:
        report.status = ReportStatus.SUBMITTED.value
        report.tracking_id = result["tracking_id"]
        report.error = None
    else:
        report.status = ReportStatus.FAILED.value
        report.error = result.get("error")
    return result
