"""CLI entry point with SIGTERM/SIGINT graceful shutdown."""

from __future__ import annotations

import logging
import signal
import sys
from threading import Event

from .config import Settings
from .service import GeneratorService


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def main() -> int:
    try:
        settings = Settings.from_env()
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    configure_logging(settings.log_level)
    logger = logging.getLogger("generator")
    stop_event = Event()
    service = GeneratorService(settings, stop_event)

    def request_shutdown(signum, _frame) -> None:
        logger.info("Received signal %s; finishing current operation and shutting down", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)

    try:
        service.run()
    except InterruptedError as exc:
        logger.info("Generator stopped: %s", exc)
    except Exception:
        logger.exception("Generator terminated unexpectedly")
        return 1
    finally:
        service.close()
        logger.info("ClickHouse connection closed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
