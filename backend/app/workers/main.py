"""Worker entry point. M1: heartbeat only; the job-claiming loop arrives in M2 (ADR-0004)."""

import logging
import signal
import threading

from app.core.config import get_settings
from app.core.logging import configure_logging

HEARTBEAT_INTERVAL_SECONDS = 30
logger = logging.getLogger(__name__)


def run_worker() -> None:
    """Run until SIGINT/SIGTERM, logging a heartbeat."""
    configure_logging(get_settings().log_level)
    stop_requested = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop_requested.set())
    signal.signal(signal.SIGINT, lambda *_: stop_requested.set())
    logger.info("Worker started; no job types registered yet (M1).")
    while not stop_requested.wait(HEARTBEAT_INTERVAL_SECONDS):
        logger.info("Worker heartbeat")
    logger.info("Worker stopped.")


if __name__ == "__main__":
    run_worker()
