"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config.logging_setup import setup_logging
from app.config.settings import get_settings
from app.web.datetime_format import format_human_datetime
from app.web.dependencies import get_app_settings
from app.web.routes import api, pages

logger = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = WEB_DIR / "templates"
STATIC_DIR = WEB_DIR / "static"


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    settings.ensure_directories()
    setup_logging(settings.log_dir, settings.log_level, name="web")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info(
            "Web application starting on http://%s:%s",
            settings.web_host,
            settings.web_port,
        )
        yield
        logger.info("Web application shutting down")

    app = FastAPI(
        title="Outlook Service Ticket Integration",
        description="Local web interface for ingested Outlook emails",
        version="2.0.0",
        lifespan=lifespan,
    )

    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    templates.env.filters["human_datetime"] = format_human_datetime
    app.state.templates = templates
    app.state.settings = settings

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    app.include_router(pages.router)
    app.include_router(api.router, prefix="/api")

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        response = await call_next(request)
        logger.debug("%s %s -> %s", request.method, request.url.path, response.status_code)
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith("/api/"):
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "title": f"Error {exc.status_code}",
                "message": exc.detail,
                "status_code": exc.status_code,
                "settings": get_app_settings(),
            },
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/"):
            return JSONResponse(status_code=422, content={"detail": exc.errors()})
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "title": "Invalid Request",
                "message": "The request contained invalid parameters.",
                "status_code": 422,
                "settings": get_app_settings(),
            },
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("Unhandled exception: %s", exc)
        if request.url.path.startswith("/api/"):
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal server error"},
            )
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "title": "Server Error",
                "message": "An unexpected error occurred.",
                "status_code": 500,
                "settings": get_app_settings(),
            },
            status_code=500,
        )

    return app
