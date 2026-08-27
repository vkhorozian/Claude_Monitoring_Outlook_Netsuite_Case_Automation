"""Web application entry point."""

from __future__ import annotations

import sys

import uvicorn

from app.config.settings import get_settings


def main() -> int:
    settings = get_settings()
    uvicorn.run(
        "app.web.app:create_app",
        factory=True,
        host=settings.web_host,
        port=settings.web_port,
        log_level=settings.log_level.lower(),
        reload=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
