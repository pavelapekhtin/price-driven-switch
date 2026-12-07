import os
import sys

from loguru import logger

LOG_FORMAT = "{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}"


def configure_logging() -> None:
    """Configure loguru sinks for the API process.

    Moved verbatim from the former single-module app. Note: outside Docker the
    file sink is added twice, so every line is written to the log file twice
    (tracked separately; kept here to preserve behaviour).
    """
    logger.remove()  # Remove default handler
    if os.environ.get("RUNNING_IN_DOCKER"):
        # In Docker, log to stdout with immediate flushing
        logger.add(
            sys.stdout,
            level="INFO",
            format=LOG_FORMAT,
            enqueue=False,
        )
    else:
        # Outside Docker, log to file
        logger.add(
            "logs/fast_api.log",
            rotation="1 week",
            retention="7 days",
            level="DEBUG",
            enqueue=False,
            format=LOG_FORMAT,
        )
    logger.add(
        "logs/fast_api.log",
        rotation="1 week",
        retention="7 days",
        level="DEBUG",
        enqueue=False,
        format=LOG_FORMAT,
    )
