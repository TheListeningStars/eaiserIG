"""Admin API used by the dashboard."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.constants import ISSUE_TYPES, SEVERITIES
from app.db import get_db
from app.models import Report, ReportStatus
from app.schemas import ReportDetail, ReportList, ReportOut, ReportUpdate, Stats
from app.services import conversation
from app.services.geocoding import geocode_text
from app.services.jurisdiction import route
from app.services.media import public_media_url

router = APIRouter(prefix="/api", tags=["admin"])


def _out(report: Report, schema=ReportOut):
    data = schema.model_validate(report)
    data.media_public_url = public_media_url(report.media_path)
    return data


def _get(db: Session, report_id: int) -> Report:
    report = db.scalar(select(Report).options(selectinload(Report.messages)).where(Report.id == report_id))
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@router.get("/reports", response_model=ReportList)
def list_reports(
    status: str | None = None,
    city: str | None = None,
    issue_type: str | None = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
    db: Session = Depends(get_db),
):
    q = select(Report)
    if status:
        q = q.where(Report.status == status)
    if city:
        q = q.where(Report.city == city)
    if issue_type:
        q = q.where(Report.issue_type == issue_type)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(Report.created_at.desc(), Report.id.desc()).limit(limit).offset(offset))
    return ReportList(items=[_out(r) for r in rows], total=total)


@router.get("/reports/{report_id}", response_model=ReportDetail)
def get_report(report_id: int, db: Session = Depends(get_db)):
    return _out(_get(db, report_id), ReportDetail)


@router.patch("/reports/{report_id}", response_model=ReportDetail)
def update_report(report_id: int, body: ReportUpdate, db: Session = Depends(get_db)):
    report = _get(db, report_id)
    if body.issue_type is not None:
        if body.issue_type not in ISSUE_TYPES:
            raise HTTPException(400, f"issue_type must be one of {ISSUE_TYPES}")
        report.issue_type = body.issue_type
    if body.severity is not None:
        if body.severity not in SEVERITIES:
            raise HTTPException(400, f"severity must be one of {SEVERITIES}")
        report.severity = body.severity
    if body.description is not None:
        report.description = body.description
    if body.address is not None:
        geo = geocode_text(db, body.address)
        if geo is None:
            raise HTTPException(400, "Could not geocode that address")
        report.latitude, report.longitude, report.address, report.city = geo.latitude, geo.longitude, geo.address, geo.city
        report.location_source, report.location_text = "admin", body.address
    if body.issue_type is not None or body.address is not None:
        routing = route(db, report.city, report.issue_type or "other")
        if routing:
            report.agency, report.department, report.submission_method = (
                routing.agency, routing.department, routing.submission_method,
            )
        else:
            report.agency = report.department = report.submission_method = None
    if body.status is not None:
        if body.status not in {s.value for s in ReportStatus}:
            raise HTTPException(400, "Invalid status")
        report.status = body.status
    db.commit()
    return _out(_get(db, report_id), ReportDetail)


@router.post("/reports/{report_id}/submit", response_model=ReportDetail)
def submit_report(report_id: int, db: Session = Depends(get_db)):
    """Manually submit (pending_review / needs_location / failed reports)."""
    report = _get(db, report_id)
    if report.status == ReportStatus.SUBMITTED.value:
        raise HTTPException(409, "Already submitted")
    if report.latitude is None or not report.agency:
        raise HTTPException(400, "Report needs a location and agency before submitting")
    result = conversation.submit(report)
    db.commit()
    if not result["success"]:
        raise HTTPException(502, f"Eaiser submission failed: {result.get('error')}")
    return _out(_get(db, report_id), ReportDetail)


@router.get("/stats", response_model=Stats)
def stats(db: Session = Depends(get_db)):
    def group(col):
        return {k or "unknown": v for k, v in db.execute(select(col, func.count()).group_by(col)).all()}

    return Stats(
        total=db.scalar(select(func.count(Report.id))) or 0,
        by_status=group(Report.status),
        by_issue_type=group(Report.issue_type),
        by_city=group(Report.city),
    )
