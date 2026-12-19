"""FastAPI web application factory and entrypoint (`uvicorn app.web:app`)."""

from __future__ import annotations

import importlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import ModuleType

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import get_web_settings
from app.core.logging import get_logger, setup_web_logging
from app.db.session import init_db

logger = get_logger("web")


def _import_optional(module_path: str) -> ModuleType | None:
    """Import an optional module without swallowing nested import or syntax errors."""
    try:
        return importlib.import_module(module_path)
    except ModuleNotFoundError as exc:
        if exc.name == module_path:
            return None
        raise


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_web_settings()
    setup_web_logging()
    init_db()

    scheduler_mod = None
    if settings.scheduler_enabled:
        scheduler_mod = _import_optional("app.services.scheduler_service")
        if scheduler_mod is not None and hasattr(scheduler_mod, "register_scheduler"):
            scheduler_mod.register_scheduler(app)
            logger.info("Background scheduler registered.")

    try:
        yield
    finally:
        if scheduler_mod is not None and hasattr(scheduler_mod, "shutdown_scheduler"):
            scheduler_mod.shutdown_scheduler()
            logger.info("Background scheduler shut down.")


def create_app() -> FastAPI:
    """Create and configure the AI CAREER MATCH FastAPI application."""
    settings = get_web_settings()

    application = FastAPI(
        title="AI CAREER MATCH API",
        version="1.0.0",
        description=(
            "Multi-user privacy-preserving job/internship discovery, hybrid AI matching, "
            "resume intelligence, and human-in-the-loop application tracking platform."
        ),
        lifespan=_lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_v1_router)

    @application.get("/health", tags=["health"])
    def healthcheck() -> dict[str, str]:
        return {"status": "ok", "environment": settings.app_env}

    return application


app = create_app()
