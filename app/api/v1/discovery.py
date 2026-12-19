"""Modular job discovery API endpoints."""

from __future__ import annotations

from collections.abc import Callable

import httpx
from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user, require_onboarded
from app.core.rate_limit import rate_limit_api
from app.db.models import User
from app.db.session import get_db
from app.schemas.discovery import (
    DiscoveryRunRequest,
    DiscoveryRunResponse,
    JobSourceOut,
)
from app.services.discovery_service import list_job_sources, run_discovery

router = APIRouter(
    prefix="/discovery",
    tags=["discovery"],
    dependencies=[Depends(rate_limit_api)],
)


def get_discovery_transport() -> httpx.BaseTransport | None:
    """Dependency hook allowing tests to inject an offline httpx.MockTransport."""
    return None


def get_on_jobs_discovered_callback() -> Callable[[Session, list[str]], None] | None:
    """Optional callback hook for downstream match recomputation (decoupled from M3)."""
    return None


@router.post("/run", response_model=DiscoveryRunResponse)
def trigger_discovery_run(
    payload: DiscoveryRunRequest | None = Body(default=None),
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
    transport: httpx.BaseTransport | None = Depends(get_discovery_transport),
    on_jobs_discovered: Callable[[Session, list[str]], None] | None = Depends(
        get_on_jobs_discovered_callback
    ),
) -> DiscoveryRunResponse:
    """Run candidate-scoped multi-source job discovery, normalization, verification, and dedup."""
    return run_discovery(
        db,
        user=current_user,
        request=payload,
        transport=transport,
        on_jobs_discovered=on_jobs_discovered,
    )


@router.get("/sources", response_model=list[JobSourceOut])
def read_discovery_sources(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[JobSourceOut]:
    """List all registered discovery connectors and their enabled/run status."""
    _ = current_user
    return list_job_sources(db)
