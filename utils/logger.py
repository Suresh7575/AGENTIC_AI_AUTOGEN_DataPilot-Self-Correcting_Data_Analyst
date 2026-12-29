"""Console logging that can never print an API key."""

import logging
import re

_KEY = re.compile(r"\bsk-[A-Za-z0-9_\-*.]{6,}")


def redact(text: str) -> str:
    return _KEY.sub("[hidden key]", text)


class _RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg, record.args = redact(record.getMessage()), ()
        return True


def get_logger() -> logging.Logger:
    logger = logging.getLogger("datapilot")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
        logger.addHandler(handler)
        logger.addFilter(_RedactFilter())
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger
