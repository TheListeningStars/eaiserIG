"""Agency routing table for supported cities.

To add a city: add an entry to AGENCIES. Every city must have an "other" row,
which is the fallback for issue types without a specific mapping.
Department names are best-effort for the MVP; verify with each city before launch.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Agency

# city -> issue_type -> (agency_name, department)
AGENCIES: dict[str, dict[str, tuple[str, str]]] = {
    "Fremont": {
        "pothole": ("Fremont Public Works", "Street Maintenance"),
        "sidewalk damage": ("Fremont Public Works", "Street Maintenance"),
        "damaged traffic sign": ("Fremont Public Works", "Traffic Signs & Markings"),
        "broken streetlight": ("Fremont Public Works", "Streetlight Maintenance"),
        "graffiti": ("Fremont Public Works", "Graffiti Abatement"),
        "illegal dumping": ("Fremont Environmental Services", "Illegal Dumping"),
        "flooding": ("Fremont Public Works", "Stormwater"),
        "fallen tree": ("Fremont Public Works", "Urban Forestry"),
        "abandoned vehicle": ("Fremont Police Department", "Abandoned Vehicle Abatement"),
        "other": ("Fremont Public Works", "General Maintenance"),
    },
    "San Jose": {
        "pothole": ("San Jose Department of Transportation", "Pavement Maintenance"),
        "sidewalk damage": ("San Jose Department of Transportation", "Sidewalk Repair"),
        "damaged traffic sign": ("San Jose Department of Transportation", "Signs & Markings"),
        "broken streetlight": ("San Jose Department of Transportation", "Streetlights"),
        "graffiti": ("San Jose Parks, Recreation & Neighborhood Services", "Anti-Graffiti Program"),
        "illegal dumping": ("San Jose Environmental Services", "Illegal Dumping"),
        "flooding": ("San Jose Department of Transportation", "Storm Sewer Maintenance"),
        "fallen tree": ("San Jose Department of Transportation", "Street Trees"),
        "abandoned vehicle": ("San Jose Department of Transportation", "Abandoned Vehicles"),
        "other": ("San Jose 311", "General Service Request"),
    },
    "Milpitas": {
        "pothole": ("Milpitas Public Works", "Street Maintenance"),
        "sidewalk damage": ("Milpitas Public Works", "Street Maintenance"),
        "damaged traffic sign": ("Milpitas Public Works", "Traffic Signs"),
        "broken streetlight": ("Milpitas Public Works", "Streetlights"),
        "graffiti": ("Milpitas Public Works", "Graffiti Removal"),
        "illegal dumping": ("Milpitas Public Works", "Solid Waste"),
        "flooding": ("Milpitas Public Works", "Storm Drains"),
        "fallen tree": ("Milpitas Public Works", "Trees & Landscaping"),
        "abandoned vehicle": ("Milpitas Police Department", "Abandoned Vehicles"),
        "other": ("Milpitas Public Works", "General Maintenance"),
    },
}


def seed_agencies(db: Session) -> None:
    """Insert any missing (city, issue_type) rows. Existing rows are left alone so admins can edit them."""
    existing = {(a.city, a.issue_type) for a in db.scalars(select(Agency))}
    for city, mapping in AGENCIES.items():
        for issue_type, (agency_name, department) in mapping.items():
            if (city, issue_type) not in existing:
                db.add(
                    Agency(
                        city=city,
                        issue_type=issue_type,
                        agency_name=agency_name,
                        department=department,
                        submission_method="eaiser",
                    )
                )
