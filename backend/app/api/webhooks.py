"""Meta Instagram webhook: verification handshake + event intake.

Events are stored and queued; nothing is processed in the request so Meta gets a fast 200.
"""

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import InstagramEvent
from app.queue import enqueue_event
from app.services.instagram import parse_webhook, verify_signature

log = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.get("/instagram", response_class=PlainTextResponse)
def verify(
    hub_mode: str = Query(alias="hub.mode"),
    hub_verify_token: str = Query(alias="hub.verify_token"),
    hub_challenge: str = Query(alias="hub.challenge"),
):
    """Meta subscription verification: echo hub.challenge if the token matches."""
    if hub_mode == "subscribe" and hub_verify_token == get_settings().ig_verify_token:
        return hub_challenge
    raise HTTPException(status_code=403, detail="Verification failed")


def store_and_enqueue(db: Session, body: dict) -> list[int]:
    """Persist each message/change in a webhook body and queue it. Duplicate message ids are skipped
    (Meta retries deliveries)."""
    messages, changes = parse_webhook(body)
    new_ids: list[int] = []

    for msg in messages:
        if msg.message_id and db.scalar(select(InstagramEvent.id).where(InstagramEvent.message_id == msg.message_id)):
            continue
        event = InstagramEvent(message_id=msg.message_id, sender_id=msg.sender_id, event_type="message", payload=msg.raw)
        db.add(event)
        db.flush()
        new_ids.append(event.id)

    for change in changes:
        if change.get("field") != "mentions":
            log.info("Ignoring webhook change field %r", change.get("field"))
            continue
        value = change.get("value", {})
        event = InstagramEvent(
            message_id=f"mention:{value.get('media_id')}:{value.get('comment_id', '')}",
            sender_id=str(value.get("from", {}).get("id", "unknown")),
            event_type="mention",
            payload=change,
        )
        if db.scalar(select(InstagramEvent.id).where(InstagramEvent.message_id == event.message_id)):
            continue
        db.add(event)
        db.flush()
        new_ids.append(event.id)

    db.commit()
    for event_id in new_ids:
        enqueue_event(event_id)
    return new_ids


@router.post("/instagram")
async def receive(request: Request, db: Session = Depends(get_db)):
    raw = await request.body()
    log.info("Webhook POST: %s", raw[:2000].decode(errors="replace"))
    if not verify_signature(raw, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(status_code=401, detail="Invalid signature")
    try:
        body = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    if body.get("object") not in ("instagram", "page"):
        return {"status": "ignored"}

    ids = store_and_enqueue(db, body)
    return {"status": "ok", "queued": len(ids)}
