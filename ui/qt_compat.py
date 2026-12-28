from __future__ import annotations

from typing import Any

try:
    import PySide6  # noqa: F401
except ImportError as exc:  # pragma: no cover - environment dependent
    QT_AVAILABLE = False
    QT_IMPORT_ERROR: Exception | None = exc
else:
    QT_AVAILABLE = True
    QT_IMPORT_ERROR = None

QT_INSTALL_HINT = "The desktop UI requires PySide6. Install it with: pip install 'stream-diagnoser[gui]'"


def require_qt() -> None:
    if not QT_AVAILABLE:
        raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR


class _QtUnavailable:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
