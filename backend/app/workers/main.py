"""Worker entry point: polls the job queue (a database table, ADR-0004) and runs import jobs."""

import logging
import signal
import threading

from app.core.config import get_settings
from app.core.database import get_engine
from app.core.logging import configure_logging
from app.storage.local_file_storage import LocalFileStorage
from app.workers.job_runner import JobRunner

logger = logging.getLogger(__name__)


def run_worker() -> None:
    """Run until SIGINT/SIGTERM. A stop request is honoured between jobs, never mid-job."""
    settings = get_settings()
    configure_logging(settings.log_level)
    stop_requested = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop_requested.set())
    signal.signal(signal.SIGINT, lambda *_: stop_requested.set())

    runner = JobRunner(get_engine(), LocalFileStorage(settings.storage_root), settings)
    logger.info("Worker started; polling every %.1f s", settings.worker_poll_interval_seconds)
    runner.recover_stale_jobs()

    while not stop_requested.is_set():
        try:
            ran_a_job = runner.run_one_job()
        except Exception:
            # Database unavailable, for example. Log it and keep the worker alive.
            logger.exception("Worker loop error; retrying")
            ran_a_job = False
        if not ran_a_job:
            stop_requested.wait(settings.worker_poll_interval_seconds)
    logger.info("Worker stopped.")


if __name__ == "__main__":
    run_worker()
