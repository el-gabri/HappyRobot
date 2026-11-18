"""Logging with secret redaction applied to every record, whatever logger emits it."""

import logging
from collections.abc import Iterable

from carrier_api.config import Settings

REDACTED = "[REDACTED]"
_MIN_SECRET_LEN = 4

_base_factory = None


class RedactingFilter(logging.Filter):
    def __init__(self, secrets: Iterable[str]) -> None:
        super().__init__()
        unique = {s for s in secrets if s and len(s) >= _MIN_SECRET_LEN}
        # Longest first so a secret that contains another is replaced whole.
        self._secrets = sorted(unique, key=len, reverse=True)

    def redact(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, REDACTED)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = self.redact(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def configure_logging(settings: Settings) -> None:
    """Set the level and install redaction at record creation.

    A record factory (rather than a handler filter) also covers uvicorn's own
    loggers and any handler added later, such as pytest's caplog.
    """
    global _base_factory
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    redactor = RedactingFilter(settings.secret_values())
    if _base_factory is None:
        _base_factory = logging.getLogRecordFactory()
    base = _base_factory

    def factory(*args, **kwargs) -> logging.LogRecord:
        record = base(*args, **kwargs)
        redactor.filter(record)
        return record

    logging.setLogRecordFactory(factory)
