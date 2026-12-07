"""Background job entry point: process one stored Instagram event."""

import logging
from datetime import datetime, timezone

from app.db import session_scope
from app.models import InstagramEvent
from app.services import conversation
from app.services.instagram import parse_messaging_event

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)


def process_event(event_id: int) -> None:
    try:
        with session_scope() as db:
            event = db.get(InstagramEvent, event_id)
            if event is None:
                log.warning("Event %s not found", event_id)
                return
            if event.processed_at is not None:
                log.info("Event %s already processed", event_id)
                return

            if event.event_type == "message":
                msg = parse_messaging_event(event.payload)
                if msg:
                    conversation.handle_message(db, msg)
            elif event.event_type == "mention":
                conversation.handle_mention(db, event.payload)

            event.processed_at = datetime.now(timezone.utc)
    except Exception as e:
        # Don't re-raise: retrying would re-send DMs. Record the failure for the dashboard instead.
        log.exception("Processing event %s failed", event_id)
        with session_scope() as db:
            event = db.get(InstagramEvent, event_id)
            if event:
                event.error = f"{type(e).__name__}: {e}"[:2000]
                event.processed_at = datetime.now(timezone.utc)
                conversation.notify_failure(db, event.sender_id)
