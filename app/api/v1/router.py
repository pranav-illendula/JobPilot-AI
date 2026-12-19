"""API v1 root router assembling M1-M4 routers and optionally M5 routers."""

from __future__ import annotations

import importlib
from types import ModuleType

from fastapi import APIRouter

from app.api.v1 import applications, auth, dashboard, discovery, jobs, matching, onboarding, profile


def _import_optional(module_path: str) -> ModuleType | None:
    """Import an optional downstream module without swallowing nested import errors."""
    try:
        return importlib.import_module(module_path)
    except ModuleNotFoundError as exc:
        if exc.name == module_path:
            return None
        raise


api_v1_router = APIRouter(prefix="/api/v1")

# Core M1-M4 routers
api_v1_router.include_router(auth.router)
api_v1_router.include_router(onboarding.router)
api_v1_router.include_router(profile.router)
api_v1_router.include_router(discovery.router)
api_v1_router.include_router(matching.router)
api_v1_router.include_router(jobs.router)
api_v1_router.include_router(dashboard.router)
api_v1_router.include_router(applications.router)

# Optional M5 routers (mounted when present)
for _optional_module in (
    "app.api.v1.resumes",
    "app.api.v1.settings",
    "app.api.v1.notifications",
):
    _mod = _import_optional(_optional_module)
    if _mod is not None and hasattr(_mod, "router"):
        api_v1_router.include_router(_mod.router)
