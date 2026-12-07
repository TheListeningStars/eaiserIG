from datetime import datetime

from pydantic import BaseModel, ConfigDict


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    direction: str
    text: str | None
    quick_replies: list | None
    created_at: datetime


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    instagram_user_id: str
    media_url: str | None
    media_public_url: str | None = None
    media_type: str | None
    caption: str | None
    issue_type: str | None
    severity: str | None
    confidence: float | None
    description: str | None
    ai_needs_confirmation: bool | None
    location_text: str | None
    location_source: str | None
    latitude: float | None
    longitude: float | None
    address: str | None
    city: str | None
    agency: str | None
    department: str | None
    submission_method: str | None
    status: str
    tracking_id: str | None
    error: str | None
    created_at: datetime
    updated_at: datetime


class ReportDetail(ReportOut):
    messages: list[MessageOut] = []


class ReportList(BaseModel):
    items: list[ReportOut]
    total: int


class ReportUpdate(BaseModel):
    """Admin corrections. Changing city or issue_type re-runs routing."""

    issue_type: str | None = None
    severity: str | None = None
    description: str | None = None
    address: str | None = None  # re-geocoded
    status: str | None = None


class Stats(BaseModel):
    total: int
    by_status: dict[str, int]
    by_issue_type: dict[str, int]
    by_city: dict[str, int]


class SimulateMessage(BaseModel):
    """Dev-only: fake an inbound DM without Meta."""

    sender_id: str = "demo_user"
    text: str | None = None
    media_url: str | None = None
    media_type: str = "image"
    quick_reply_payload: str | None = None
    latitude: float | None = None
    longitude: float | None = None
