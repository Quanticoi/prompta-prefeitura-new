from __future__ import annotations

import logging
import signal
import time

from . import db
from .scheduler import scheduler, start_scheduler
from .settings import settings


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def main() -> None:
    _configure_logging()
    logger = logging.getLogger(__name__)
    stop_requested = False

    def _request_stop(_signum: int, _frame: object) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)

    logger.info("[SCHEDULER_SERVICE] iniciando timezone=%s", settings.timezone_display)
    db.init_db()
    start_scheduler()

    while not stop_requested:
        time.sleep(5)

    logger.info("[SCHEDULER_SERVICE] encerrando")
    scheduler.shutdown(wait=False)


if __name__ == "__main__":
    main()
