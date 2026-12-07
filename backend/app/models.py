import enum
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ReportStatus(str, enum.Enum):
    RECEIVED = "received"
    ANALYZING = "analyzing"
    AWAITING_LOCATION = "awaiting_location"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    PENDING_REVIEW = "pending_review"  # from @mentions: no DM channel to confirm, admin submits
    SUBMITTED = "submitted"
    CANCELLED = "cancelled"
    ABANDONED = "abandoned"  # user started a new report before finishing this one
    NEEDS_LOCATION = "needs_location"  # gave up asking; needs admin review
    UNSUPPORTED_AREA = "unsupported_area"
    FAILED = "failed"


class ConversationState(str, enum.Enum):
    IDLE = "idle"
    AWAITING_LOCATION = "awaiting_location"
    AWAITING_CONFIRMATION = "awaiting_confirmation"


class InstagramEvent(Base):
    """Raw inbound webhook event, stored before any processing."""

    __tablename__ = "instagram_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    sender_id: Mapped[str] = mapped_column(String(64), index=True)
    event_type: Mapped[str] = mapped_column(String(32))  # message | mention
    payload: Mapped[dict] = mapped_column(JSON)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    instagram_user_id: Mapped[str] = mapped_column(String(64), index=True)
    instagram_message_id: Mapped[str | None] = mapped_column(String(255))
    media_url: Mapped[str | None] = mapped_column(Text)  # original IG CDN url (expires)
    media_path: Mapped[str | None] = mapped_column(Text)  # our stored copy, relative to MEDIA_DIR
    media_type: Mapped[str | None] = mapped_column(String(16))  # image | video
    caption: Mapped[str | None] = mapped_column(Text)

    issue_type: Mapped[str | None] = mapped_column(String(64))
    severity: Mapped[str | None] = mapped_column(String(16))
    confidence: Mapped[float | None] = mapped_column(Float)
    description: Mapped[str | None] = mapped_column(Text)
    ai_needs_confirmation: Mapped[bool | None] = mapped_column()
    ai_raw: Mapped[dict | None] = mapped_column(JSON)

    location_text: Mapped[str | None] = mapped_column(Text)  # what the user told us
    location_source: Mapped[str | None] = mapped_column(String(32))  # caption | reply_text | pin
    location_attempts: Mapped[int] = mapped_column(Integer, default=0)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(128))

    agency: Mapped[str | None] = mapped_column(String(255))
    department: Mapped[str | None] = mapped_column(String(255))
    submission_method: Mapped[str | None] = mapped_column(String(32))

    status: Mapped[str] = mapped_column(String(32), default=ReportStatus.RECEIVED.value, index=True)
    tracking_id: Mapped[str | None] = mapped_column(String(128))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    messages: Mapped[list["MessageLog"]] = relationship(back_populates="report", order_by="MessageLog.id")


class Location(Base):
    """Geocode cache, keyed by IG location id or normalized query text."""

    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(primary_key=True)
    instagram_location_id: Mapped[str | None] = mapped_column(String(64), index=True)
    query: Mapped[str | None] = mapped_column(String(512), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    jurisdiction: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Agency(Base):
    __tablename__ = "agencies"
    __table_args__ = (UniqueConstraint("city", "issue_type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    city: Mapped[str] = mapped_column(String(128), index=True)
    issue_type: Mapped[str] = mapped_column(String(64))
    agency_name: Mapped[str] = mapped_column(String(255))
    department: Mapped[str | None] = mapped_column(String(255))
    submission_method: Mapped[str] = mapped_column(String(32), default="eaiser")


class Conversation(Base):
    """Per-user chat state so replies attach to the right pending report."""

    __tablename__ = "conversations"

    instagram_user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    state: Mapped[str] = mapped_column(String(32), default=ConversationState.IDLE.value)
    report_id: Mapped[int | None] = mapped_column(ForeignKey("reports.id"))
    # Text sent shortly before a photo (IG delivers text and media as separate messages)
    pending_text: Mapped[str | None] = mapped_column(Text)
    pending_text_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MessageLog(Base):
    """Every inbound/outbound DM, for the dashboard and for debugging mock mode."""

    __tablename__ = "message_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    instagram_user_id: Mapped[str] = mapped_column(String(64), index=True)
    report_id: Mapped[int | None] = mapped_column(ForeignKey("reports.id"), index=True)
    direction: Mapped[str] = mapped_column(String(8))  # in | out
    text: Mapped[str | None] = mapped_column(Text)
    quick_replies: Mapped[list | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    report: Mapped[Report | None] = relationship(back_populates="messages")
