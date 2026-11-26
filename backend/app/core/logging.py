"""Logging configuration."""

import logging


def configure_logging(log_level: str) -> None:
    """Configure root logging once at process start."""
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
