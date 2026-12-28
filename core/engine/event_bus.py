from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from core.models.diagnostic_event import DiagnosticEvent
from core.utils.time import utc_now

EventCallback = Callable[[DiagnosticEvent], None]


@dataclass
class PublishedEvent:
    event: DiagnosticEvent
    published_at: float = field(default_factory=utc_now)


class EventBus:
    """Thread-safe event delivery with bounded history."""

    def __init__(self, max_history: int = 5000):
        self._lock = threading.RLock()
        self._subscribers: list[EventCallback] = []
        self._history: deque[PublishedEvent] = deque(maxlen=max_history)

    def subscribe(self, callback: EventCallback) -> Callable[[], None]:
        with self._lock:
            self._subscribers.append(callback)

        def unsubscribe() -> None:
            with self._lock:
                if callback in self._subscribers:
                    self._subscribers.remove(callback)

        return unsubscribe

    def publish(self, event: DiagnosticEvent) -> None:
        with self._lock:
            self._history.append(PublishedEvent(event=event))
            subscribers = list(self._subscribers)
        for callback in subscribers:
            try:
                callback(event)
            except Exception:
                continue

    def history(self, session_id: str | None = None) -> list[DiagnosticEvent]:
        with self._lock:
            items = list(self._history)
        if session_id is not None:
            items = [p for p in items if p.event.session_id == session_id]
        return [p.event for p in items]

    def clear_history(self) -> None:
        with self._lock:
            self._history.clear()

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)
