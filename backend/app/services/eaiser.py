"""Eaiser.ai submission layer. Falls back to a mock when EAISER_API_KEY is unset."""

import logging
import secrets
import string

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)


def _mock_tracking_id() -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "MOCK-" + "".join(secrets.choice(alphabet) for _ in range(8))


def submit_report(
    issue_type: str,
    description: str,
    location: dict,
    image_url: str | None,
    agency: dict,
) -> dict:
    """Submit a report to Eaiser.

    location: {"latitude", "longitude", "address", "city"}
    agency:   {"name", "department", "submission_method"}
    Returns {"success": bool, "tracking_id": str | None, "error": str | None}
    """
    s = get_settings()
    if not s.eaiser_api_key or not s.eaiser_api_url:
        tracking_id = _mock_tracking_id()
        log.info("[mock Eaiser] %s at %s -> %s (%s)", issue_type, location.get("address"), agency.get("name"), tracking_id)
        return {"success": True, "tracking_id": tracking_id, "error": None}

    # Payload shape is a placeholder until the Eaiser API spec is confirmed.
    payload = {
        "issue_type": issue_type,
        "description": description,
        "location": location,
        "image_url": image_url,
        "agency": agency,
        "source": "instagram",
    }
    try:
        resp = httpx.post(
            f"{s.eaiser_api_url.rstrip('/')}/reports",
            json=payload,
            headers={"Authorization": f"Bearer {s.eaiser_api_key}"},
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        return {"success": True, "tracking_id": data.get("tracking_id") or data.get("id"), "error": None}
    except httpx.HTTPError as e:
        log.exception("Eaiser submission failed")
        return {"success": False, "tracking_id": None, "error": str(e)}
