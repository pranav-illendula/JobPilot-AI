"""Pydantic schemas for modular job discovery endpoints."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class DiscoveryRunRequest(BaseModel):
    """Optional parameters for triggering a discovery run."""

    queries: list[str] | None = None
    sources: list[str] | None = None
    board_slugs: dict[str, list[str]] | None = None
    rss_urls: list[str] | None = None
    max_jobs_per_connector: int | None = Field(default=None, ge=1, le=100)


class SourceRunResult(BaseModel):
    """Per-connector execution summary for a discovery run."""

    source_key: str
    display_name: str
    status: str  # success | failed | disabled
    fetched_count: int = 0
    error: str = ""


class DiscoveryRunResponse(BaseModel):
    """Summary returned by POST /api/v1/discovery/run."""

    discovered_count: int
    new_count: int
    updated_count: int
    expired_count: int
    source_results: list[SourceRunResult] = Field(default_factory=list)


class JobSourceOut(BaseModel):
    """Serialized JobSource status record returned by GET /api/v1/discovery/sources."""

    id: str
    source_key: str
    display_name: str
    source_type: str
    is_enabled: bool
    requires_api_key: bool
    last_run_at: datetime | None = None
    last_status: str
    last_error: str
