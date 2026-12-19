"""15-question onboarding endpoints."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user
from app.core.rate_limit import rate_limit_api
from app.db.models import JobListing, User
from app.db.session import get_db
from app.schemas.onboarding import OnboardingPayload, OnboardingStateResponse
from app.services.onboarding_service import get_onboarding_state, save_onboarding

router = APIRouter(prefix="/onboarding", tags=["onboarding"], dependencies=[Depends(rate_limit_api)])
_INDIA_CITIES_PATH = Path(__file__).resolve().parents[2] / "data" / "india_tech_cities.json"


@router.get("/options/locations")
def read_location_options(
    country: str | None = Query(default=None, max_length=120),
    query: str = Query(default="", max_length=100),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, list[str]]:
    """Return selectable countries and city suggestions grounded in listings and India hubs."""
    countries = set(
        db.scalars(
            select(JobListing.country)
            .where(JobListing.country.not_in(["", "Unavailable", "Remote", "Worldwide"]))
            .distinct()
            .order_by(JobListing.country)
        ).all()
    )
    countries.add("India")

    city_names: set[str] = set()
    selected_country = (country or "").strip()
    if selected_country:
        rows = db.scalars(
            select(JobListing.location)
            .where(
                JobListing.country == selected_country,
                JobListing.location.not_in(["", "Unavailable", "Remote"]),
            )
            .distinct()
            .limit(500)
        ).all()
        for location in rows:
            city = str(location).split(",", maxsplit=1)[0].strip()
            if city and city.lower() not in {"remote", "worldwide", "anywhere"}:
                city_names.add(city)

    if selected_country.casefold() == "india":
        with _INDIA_CITIES_PATH.open(encoding="utf-8") as city_file:
            city_names.update(
                item["name"] for item in json.load(city_file) if item.get("name")
            )

    needle = query.strip().casefold()
    if needle:
        city_names = {city for city in city_names if needle in city.casefold()}
    return {
        "countries": sorted(countries, key=str.casefold),
        "cities": sorted(city_names, key=str.casefold)[:100],
    }


@router.get("", response_model=OnboardingStateResponse)
def read_onboarding(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OnboardingStateResponse:
    return get_onboarding_state(db, current_user)


@router.put("", response_model=OnboardingStateResponse)
def submit_onboarding(
    payload: OnboardingPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OnboardingStateResponse:
    return save_onboarding(db, current_user, payload)
