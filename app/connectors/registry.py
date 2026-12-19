"""Connector registry and JobSource catalog synchronization."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.connectors.ashby import AshbyConnector
from app.connectors.base import BaseConnector
from app.connectors.greenhouse import GreenhouseConnector
from app.connectors.himalayas import HimalayasConnector
from app.connectors.key_gated_stubs import (
    AdzunaConnector,
    JSearchConnector,
    USAJobsConnector,
)
from app.connectors.lever import LeverConnector
from app.connectors.remotive import RemotiveConnector
from app.connectors.rss_feeds import RSSFeedConnector
from app.db.models import JobSource


def build_connector_registry(
    *,
    transport: httpx.BaseTransport | None = None,
    client_factory: Callable[[], httpx.Client] | None = None,
    timeout_seconds: float | None = None,
    rate_limit_seconds: float | None = None,
    max_jobs: int | None = None,
    respect_robots: bool = True,
    board_slugs: dict[str, list[str]] | None = None,
    rss_urls: list[str] | None = None,
) -> list[BaseConnector]:
    """Instantiate all built-in free public connectors and key-gated stubs."""
    common: dict[str, Any] = {
        "transport": transport,
        "client_factory": client_factory,
        "timeout_seconds": timeout_seconds,
        "rate_limit_seconds": rate_limit_seconds,
        "max_jobs": max_jobs,
        "respect_robots": respect_robots,
    }
    slugs = board_slugs or {}
    return [
        RemotiveConnector(**common),
        HimalayasConnector(**common),
        GreenhouseConnector(board_slugs=slugs.get("greenhouse"), **common),
        LeverConnector(board_slugs=slugs.get("lever"), **common),
        AshbyConnector(board_slugs=slugs.get("ashby"), **common),
        RSSFeedConnector(feed_urls=rss_urls, **common),
        AdzunaConnector(**common),
        JSearchConnector(**common),
        USAJobsConnector(**common),
    ]


def get_enabled_connectors(
    connectors: list[BaseConnector],
    only_source_keys: list[str] | None = None,
) -> list[BaseConnector]:
    """Return enabled connectors, optionally filtered to specific source keys."""
    allowed = {k.strip().lower() for k in (only_source_keys or []) if k and k.strip()}
    result: list[BaseConnector] = []
    for conn in connectors:
        if allowed and conn.source_key.lower() not in allowed:
            continue
        if conn.is_enabled():
            result.append(conn)
    return result


def get_or_create_job_source(
    db: Session,
    *,
    source_key: str,
    display_name: str,
    source_type: str,
    is_enabled: bool,
    requires_api_key: bool,
) -> JobSource:
    """Concurrency-safe get-or-create for a JobSource row."""
    existing = db.scalar(select(JobSource).where(JobSource.source_key == source_key))
    if existing is not None:
        existing.display_name = display_name
        existing.source_type = source_type
        existing.is_enabled = is_enabled
        existing.requires_api_key = requires_api_key
        if not is_enabled and existing.last_status == "never":
            existing.last_status = "disabled"
        return existing

    try:
        with db.begin_nested():
            row = JobSource(
                source_key=source_key,
                display_name=display_name,
                source_type=source_type,
                is_enabled=is_enabled,
                requires_api_key=requires_api_key,
                last_status="disabled" if not is_enabled else "never",
            )
            db.add(row)
            db.flush()
            return row
    except IntegrityError:
        existing = db.scalar(select(JobSource).where(JobSource.source_key == source_key))
        if existing is not None:
            return existing
        raise


def sync_job_sources(db: Session, connectors: list[BaseConnector]) -> dict[str, JobSource]:
    """Ensure every registered connector has an up-to-date JobSource DB record."""
    source_map: dict[str, JobSource] = {}
    for conn in connectors:
        row = get_or_create_job_source(
            db,
            source_key=conn.source_key,
            display_name=conn.display_name,
            source_type=conn.source_type,
            is_enabled=conn.is_enabled(),
            requires_api_key=conn.requires_api_key,
        )
        source_map[conn.source_key] = row
    db.flush()
    return source_map
