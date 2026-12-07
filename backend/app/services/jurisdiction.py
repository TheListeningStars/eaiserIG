"""Jurisdiction engine: (city, issue_type) -> responsible agency.

The city comes from the geocoder's structured result. Supporting a new city is a
data change (see app/seed.py), not a code change.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Agency

# Geocoders return a few spellings; normalize to the names used in the agencies table.
CITY_ALIASES = {
    "san josé": "San Jose",
    "san jose": "San Jose",
    "fremont": "Fremont",
    "milpitas": "Milpitas",
}


@dataclass
class Routing:
    agency: str
    department: str | None
    submission_method: str
    city: str


def normalize_city(city: str | None) -> str | None:
    if not city:
        return None
    return CITY_ALIASES.get(city.strip().lower(), city.strip())


def supported_cities(db: Session) -> list[str]:
    return sorted(set(db.scalars(select(Agency.city))))


def route(db: Session, city: str | None, issue_type: str) -> Routing | None:
    """Return routing for a city/issue, or None if the city isn't supported."""
    city = normalize_city(city)
    if not city:
        return None
    agencies = {a.issue_type: a for a in db.scalars(select(Agency).where(Agency.city == city))}
    agency = agencies.get(issue_type) or agencies.get("other")
    if agency is None:
        return None
    return Routing(
        agency=agency.agency_name,
        department=agency.department,
        submission_method=agency.submission_method,
        city=city,
    )
