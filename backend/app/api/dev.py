"""Dev-only endpoints for exercising the bot without a Meta app. Disabled when ENABLE_DEV_ENDPOINTS=false."""

import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.webhooks import store_and_enqueue
from app.db import get_db
from app.models import Conversation, MessageLog
from app.schemas import MessageOut, SimulateMessage
from app.services.media import MAX_MEDIA_BYTES, media_root, public_media_url

router = APIRouter(prefix="/api/dev", tags=["dev"])


@router.post("/simulate")
def simulate(body: SimulateMessage, db: Session = Depends(get_db)):
    """Build an Instagram-shaped webhook payload and push it through the real intake path."""
    message: dict = {"mid": f"sim_{uuid.uuid4().hex}"}
    if body.text:
        message["text"] = body.text
    if body.quick_reply_payload:
        message["quick_reply"] = {"payload": body.quick_reply_payload}
        message.setdefault("text", body.quick_reply_payload)
    attachments = []
    if body.media_url:
        attachments.append({"type": body.media_type, "payload": {"url": body.media_url}})
    if body.latitude is not None and body.longitude is not None:
        attachments.append(
            {"type": "location", "title": "Pinned location",
             "payload": {"coordinates": {"lat": body.latitude, "long": body.longitude}}}
        )
    if attachments:
        message["attachments"] = attachments

    payload = {
        "object": "instagram",
        "entry": [{
            "id": "page",
            "time": int(time.time() * 1000),
            "messaging": [{
                "sender": {"id": body.sender_id},
                "recipient": {"id": "bot"},
                "timestamp": int(time.time() * 1000),
                "message": message,
            }],
        }],
    }
    ids = store_and_enqueue(db, payload)
    return {"queued": ids}


ALLOWED_UPLOAD_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov", ".webm"}


@router.post("/upload")
async def upload(file: UploadFile):
    """Store a photo/video and return a url the simulator can send as an attachment."""
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXT:
        raise HTTPException(400, f"Unsupported file type {ext!r}")
    data = await file.read()
    if len(data) > MAX_MEDIA_BYTES:
        raise HTTPException(413, "File too large")
    rel = f"upload_{uuid.uuid4().hex}{ext}"
    (media_root() / rel).write_bytes(data)
    return {"url": public_media_url(rel), "media_type": "video" if ext in {".mp4", ".mov", ".webm"} else "image"}


@router.get("/conversation/{sender_id}", response_model=list[MessageOut])
def conversation_log(sender_id: str, db: Session = Depends(get_db)):
    return db.scalars(select(MessageLog).where(MessageLog.instagram_user_id == sender_id).order_by(MessageLog.id)).all()


@router.delete("/conversation/{sender_id}")
def reset_conversation(sender_id: str, db: Session = Depends(get_db)):
    """Reset chat state and clear the simulator transcript (reports are kept)."""
    if convo := db.get(Conversation, sender_id):
        db.delete(convo)
    for m in db.scalars(select(MessageLog).where(MessageLog.instagram_user_id == sender_id)):
        db.delete(m)
    db.commit()
    return {"ok": True}
