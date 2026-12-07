"""Geocoding abstraction: Google, Nominatim (OpenStreetMap), or an offline mock."""

import logging
import math
import re
from dataclasses import dataclass
from typing import Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Location
from app.services.jurisdiction import normalize_city

log = logging.getLogger(__name__)

# Rough box around Fremont / Milpitas / San Jose, used to bias (not restrict) results.
BAY_SOUTH = (-122.2, 37.65, -121.5, 37.1)  # west, north, east, south


@dataclass
class GeoResult:
    latitude: float
    longitude: float
    address: str
    city: str | None


class Geocoder(Protocol):
    def geocode(self, query: str) -> GeoResult | None: ...
    def reverse(self, latitude: float, longitude: float) -> GeoResult | None: ...


class GoogleGeocoder:
    URL = "https://maps.googleapis.com/maps/api/geocode/json"

    def __init__(self, api_key: str):
        self.api_key = api_key

    def _parse(self, data: dict) -> GeoResult | None:
        results = data.get("results") or []
        if data.get("status") != "OK" or not results:
            return None
        r = results[0]
        city = next(
            (c["long_name"] for c in r["address_components"] if "locality" in c["types"]),
            None,
        )
        loc = r["geometry"]["location"]
        return GeoResult(loc["lat"], loc["lng"], r["formatted_address"], city)

    def geocode(self, query: str) -> GeoResult | None:
        w, n, e, s = BAY_SOUTH
        resp = httpx.get(
            self.URL,
            params={
                "address": query,
                "bounds": f"{s},{w}|{n},{e}",
                "components": "country:US",
                "key": self.api_key,
            },
            timeout=10,
        )
        resp.raise_for_status()
        return self._parse(resp.json())

    def reverse(self, latitude: float, longitude: float) -> GeoResult | None:
        resp = httpx.get(self.URL, params={"latlng": f"{latitude},{longitude}", "key": self.api_key}, timeout=10)
        resp.raise_for_status()
        return self._parse(resp.json())


class NominatimGeocoder:
    """Free, no key. Weak at intersections, so we fall back to the first street name.
    Usage policy: max 1 req/s and a real User-Agent."""

    def __init__(self, base_url: str, user_agent: str):
        self.base_url = base_url.rstrip("/")
        self.headers = {"User-Agent": user_agent}

    @staticmethod
    def _parse(item: dict) -> GeoResult:
        addr = item.get("address", {})
        city = addr.get("city") or addr.get("town") or addr.get("village") or addr.get("municipality")
        return GeoResult(float(item["lat"]), float(item["lon"]), item.get("display_name", ""), city)

    def _search(self, query: str) -> GeoResult | None:
        w, n, e, s = BAY_SOUTH
        resp = httpx.get(
            f"{self.base_url}/search",
            params={
                "q": query,
                "format": "jsonv2",
                "addressdetails": 1,
                "limit": 1,
                "countrycodes": "us",
                "viewbox": f"{w},{n},{e},{s}",
            },
            headers=self.headers,
            timeout=10,
        )
        resp.raise_for_status()
        items = resp.json()
        return self._parse(items[0]) if items else None

    def geocode(self, query: str) -> GeoResult | None:
        result = self._search(query)
        if result:
            return result
        # "Mission Blvd & Washington Blvd, Fremont" -> "Mission Blvd, Fremont"
        parts = re.split(r"\s*(?:&|\band\b|/|\bat\b)\s*", query, maxsplit=1, flags=re.I)
        if len(parts) == 2:
            first_street = parts[0]
            tail = parts[1].split(",", 1)
            city_part = f", {tail[1].strip()}" if len(tail) == 2 else ""
            return self._search(first_street + city_part)
        return None

    def reverse(self, latitude: float, longitude: float) -> GeoResult | None:
        resp = httpx.get(
            f"{self.base_url}/reverse",
            params={"lat": latitude, "lon": longitude, "format": "jsonv2", "addressdetails": 1},
            headers=self.headers,
            timeout=10,
        )
        resp.raise_for_status()
        item = resp.json()
        return None if "error" in item else self._parse(item)


class MockGeocoder:
    """Offline geocoder for tests/demos. Matches a handful of known places by keyword."""

    PLACES: list[tuple[str, GeoResult]] = [
        ("mission blvd", GeoResult(37.5308, -121.9195, "Mission Blvd, Fremont, CA", "Fremont")),
        ("mission san jose", GeoResult(37.5334, -121.9196, "Mission San Jose, Fremont, CA", "Fremont")),
        ("fremont", GeoResult(37.5485, -121.9886, "Fremont, CA", "Fremont")),
        ("santana row", GeoResult(37.3209, -121.9479, "Santana Row, San Jose, CA", "San Jose")),
        ("san jose", GeoResult(37.3382, -121.8863, "San Jose, CA", "San Jose")),
        ("great mall", GeoResult(37.4159, -121.8977, "Great Mall, Milpitas, CA", "Milpitas")),
        ("milpitas", GeoResult(37.4323, -121.8996, "Milpitas, CA", "Milpitas")),
        ("oakland", GeoResult(37.8044, -122.2712, "Oakland, CA", "Oakland")),
    ]

    def geocode(self, query: str) -> GeoResult | None:
        q = query.lower()
        for keyword, result in self.PLACES:
            if keyword in q:
                return result
        return None

    def reverse(self, latitude: float, longitude: float) -> GeoResult | None:
        best = min(self.PLACES, key=lambda p: math.dist((latitude, longitude), (p[1].latitude, p[1].longitude)))[1]
        if math.dist((latitude, longitude), (best.latitude, best.longitude)) > 0.15:  # ~15 km
            return GeoResult(latitude, longitude, f"{latitude:.5f}, {longitude:.5f}", None)
        return GeoResult(latitude, longitude, best.address, best.city)


def get_geocoder() -> Geocoder:
    s = get_settings()
    if s.geocoder == "google" and s.google_maps_api_key:
        return GoogleGeocoder(s.google_maps_api_key)
    if s.geocoder == "nominatim":
        return NominatimGeocoder(s.nominatim_url, s.nominatim_user_agent)
    return MockGeocoder()


def _normalize_query(query: str) -> str:
    return re.sub(r"\s+", " ", query.strip().lower())[:512]


def geocode_text(db: Session, query: str) -> GeoResult | None:
    """Geocode free text, caching results in the locations table. Returns None on no match or API error."""
    key = _normalize_query(query)
    if not key:
        return None
    cached = db.scalar(select(Location).where(Location.query == key))
    if cached:
        return GeoResult(cached.latitude, cached.longitude, cached.name or query, cached.jurisdiction)
    try:
        result = get_geocoder().geocode(query)
    except httpx.HTTPError:
        log.exception("Geocoding failed for %r", query)
        return None
    if result:
        result.city = normalize_city(result.city)
        db.add(
            Location(
                query=key,
                name=result.address,
                latitude=result.latitude,
                longitude=result.longitude,
                jurisdiction=result.city,
            )
        )
        db.flush()
    return result


def reverse_geocode(latitude: float, longitude: float) -> GeoResult | None:
    try:
        result = get_geocoder().reverse(latitude, longitude)
    except httpx.HTTPError:
        log.exception("Reverse geocoding failed for %s,%s", latitude, longitude)
        return None
    if result:
        result.city = normalize_city(result.city)
    return result
