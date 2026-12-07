import sys

from loguru import logger

LOG_FORMAT = "{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}"
LOG_FILE = "logs/fast_api.log"


def configure_logging() -> None:
    """Configure loguru sinks for the API process.

    Sinks, in every environment: stdout (INFO) and the ``logs/fast_api.log``
    file sink (DEBUG, weekly rotation), each added exactly once. The Streamlit
    Status page reads the file. ``RUNNING_IN_DOCKER`` no longer changes the
    sink set.
    """
    logger.remove()  # Remove default handler
    logger.add(
        sys.stdout,
        level="INFO",
        format=LOG_FORMAT,
        enqueue=False,
    )
    logger.add(
        LOG_FILE,
        rotation="1 week",
        retention="7 days",
        level="DEBUG",
        enqueue=False,
        format=LOG_FORMAT,
    )
