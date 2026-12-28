from __future__ import annotations

import json
import logging
import sys
from typing import Any

from core.utils.time import utc_iso
from core.utils.validation import Redactor

_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str = "stream-diagnoser"):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": utc_iso(record.created),
            "level": record.levelname,
            "service": self.service,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        extras = getattr(record, "extra_fields", None)
        if isinstance(extras, dict):
            payload.update(extras)
        return json.dumps(payload, default=str, ensure_ascii=True)


class RedactingFilter(logging.Filter):
    def __init__(self, redactor: Redactor):
        super().__init__()
        self.redactor = redactor

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self.redactor.text(record.msg)
        if record.args:
            try:
                if isinstance(record.args, dict):
                    record.args = self.redactor.mapping(record.args)
                else:
                    record.args = tuple(
                        self.redactor.text(a) if isinstance(a, str) else a for a in record.args
                    )
            except Exception:
                pass
        extras = getattr(record, "extra_fields", None)
        if isinstance(extras, dict):
            record.extra_fields = self.redactor.mapping(extras)
        return True


def get_logger(name: str = "stream_diagnoser") -> logging.Logger:
    return logging.getLogger(name)


def configure_logging(
    level: str = "INFO",
    *,
    stream: Any | None = None,
    extra_secrets: tuple[str, ...] = (),
    service: str = "stream-diagnoser",
) -> logging.Logger:
    logger = logging.getLogger("stream_diagnoser")
    logger.setLevel(_LEVELS.get(level.upper(), logging.INFO))
    logger.handlers.clear()
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(JsonFormatter(service=service))
    handler.addFilter(RedactingFilter(Redactor(extra_secrets)))
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def log_event(logger: logging.Logger, level: int, message: str, **fields: Any) -> None:
    logger.log(level, message, extra={"extra_fields": fields})
