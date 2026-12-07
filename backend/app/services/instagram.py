"""Instagram Messaging API client + webhook payload parsing.

With no IG_ACCESS_TOKEN, outbound messages are only logged (and stored in
message_log), so the full flow can be exercised in mock mode.
"""

import hashlib
import hmac
import logging
from dataclasses import dataclass, field

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import MessageLog

log = logging.getLogger(__name__)


# ---------- Signature verification ----------

def verify_signature(body: bytes, signature_header: str | None) -> bool:
    """Validate X-Hub-Signature-256. Skipped (returns True) when IG_APP_SECRET is unset."""
    secret = get_settings().ig_app_secret
    if not secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.removeprefix("sha256="))


# ---------- Inbound parsing ----------

@dataclass
class Attachment:
    type: str  # image | video | story_mention | location | share | ...
    url: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    title: str | None = None


@dataclass
class InboundMessage:
    sender_id: str
    message_id: str | None
    text: str | None = None
    quick_reply_payload: str | None = None
    attachments: list[Attachment] = field(default_factory=list)
    is_echo: bool = False
    raw: dict = field(default_factory=dict)

    @property
    def media(self) -> list[Attachment]:
        return [a for a in self.attachments if a.url and a.type in ("image", "video", "story_mention", "ig_reel", "reel")]

    @property
    def location(self) -> Attachment | None:
        return next((a for a in self.attachments if a.latitude is not None and a.longitude is not None), None)


def _parse_attachment(att: dict) -> Attachment:
    payload = att.get("payload") or {}
    coords = payload.get("coordinates") or {}
    # Location pins: Messenger-style payload.coordinates {lat, long}. Instagram may not
    # deliver these; if it doesn't, the user's typed address is the fallback.
    lat = coords.get("lat", payload.get("latitude"))
    lng = coords.get("long", coords.get("lng", payload.get("longitude")))
    return Attachment(
        type=att.get("type", "unknown"),
        url=payload.get("url"),
        latitude=float(lat) if lat is not None else None,
        longitude=float(lng) if lng is not None else None,
        title=att.get("title") or payload.get("title"),
    )


def parse_messaging_event(event: dict) -> InboundMessage | None:
    """Parse one entry.messaging[] item. Returns None for non-message events (reads, reactions...)."""
    msg = event.get("message")
    if not msg:
        return None
    return InboundMessage(
        sender_id=str(event.get("sender", {}).get("id", "")),
        message_id=msg.get("mid"),
        text=msg.get("text"),
        quick_reply_payload=(msg.get("quick_reply") or {}).get("payload"),
        attachments=[_parse_attachment(a) for a in msg.get("attachments", [])],
        is_echo=bool(msg.get("is_echo")),
        raw=event,
    )


def parse_webhook(body: dict) -> tuple[list[InboundMessage], list[dict]]:
    """Split a webhook body into DM messages and `changes` events (e.g. mentions)."""
    messages: list[InboundMessage] = []
    changes: list[dict] = []
    # Other IG accounts subscribed to the same app also deliver here; only handle our own inbox.
    account_id = get_settings().ig_account_id
    for entry in body.get("entry", []):
        if account_id.isdigit() and str(entry.get("id")) != account_id:
            log.info("Ignoring webhook entry for other account %s", entry.get("id"))
            continue
        for event in entry.get("messaging", []):
            parsed = parse_messaging_event(event)
            if parsed and not parsed.is_echo:
                messages.append(parsed)
        for change in entry.get("changes", []):
            changes.append(change)
    return messages, changes


# ---------- Outbound ----------

class InstagramClient:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()

    @property
    def is_mock(self) -> bool:
        return not self.settings.ig_access_token

    def send_message(
        self,
        recipient_id: str,
        text: str,
        quick_replies: list[tuple[str, str]] | None = None,
        report_id: int | None = None,
    ) -> None:
        """Send a DM. quick_replies is a list of (title, payload). Failures are logged, not raised,
        so a send error never loses the report state."""
        self.db.add(
            MessageLog(
                instagram_user_id=recipient_id,
                report_id=report_id,
                direction="out",
                text=text,
                quick_replies=[{"title": t, "payload": p} for t, p in quick_replies] if quick_replies else None,
            )
        )
        if self.is_mock:
            log.info("[mock IG] -> %s: %s %s", recipient_id, text, quick_replies or "")
            return

        message: dict = {"text": text}
        if quick_replies:
            message["quick_replies"] = [
                {"content_type": "text", "title": t, "payload": p} for t, p in quick_replies
            ]
        try:
            resp = httpx.post(
                f"{self.settings.ig_graph_base}/{self.settings.ig_account_id}/messages",
                params={"access_token": self.settings.ig_access_token},
                json={"recipient": {"id": recipient_id}, "message": message},
                timeout=15,
            )
            resp.raise_for_status()
        except httpx.HTTPError as e:
            body = getattr(getattr(e, "response", None), "text", "")
            log.error("Instagram send failed to %s: %s %s", recipient_id, e, body)

    def get_media(self, media_id: str) -> dict | None:
        """Fetch a media object (used for @mentions). Returns None in mock mode or on error."""
        if self.is_mock:
            return None
        try:
            resp = httpx.get(
                f"{self.settings.ig_graph_base}/{media_id}",
                params={
                    "fields": "id,media_type,media_url,caption,permalink,username",
                    "access_token": self.settings.ig_access_token,
                },
                timeout=15,
            )
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError:
            log.exception("Failed to fetch IG media %s", media_id)
            return None
