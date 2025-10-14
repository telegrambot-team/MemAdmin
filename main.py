from __future__ import annotations

import logging

from app.core.config import get_settings
from app.core.logging import configure_logging


def main() -> None:
    settings = get_settings()
    configure_logging(settings.logging)

    logger = logging.getLogger("memadmin.main")
    logger.info("Application started", extra={"environment": settings.app.environment})
    logger.debug("Debug information", extra={"app_name": settings.app.name})


if __name__ == "__main__":
    main()
