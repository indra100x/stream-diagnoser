from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from core.models.capture_point import CapturePoint
from core.models.diagnostic_event import DiagnosticEvent
from core.models.finding import Finding
from core.models.health_report import HealthReport
from core.models.stream import Stream, StreamInfo
from core.utils.time import utc_now


class SessionState(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class AnalysisMode(StrEnum):
    LIVE = "live"
    OFFLINE = "offline"


@dataclass
class AnalysisSession:
    stream: Stream
    mode: AnalysisMode = AnalysisMode.OFFLINE
    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    state: SessionState = SessionState.CREATED
    created_at: float = field(default_factory=utc_now)
    started_at: float | None = None
    ended_at: float | None = None
    capture_points: list[CapturePoint] = field(default_factory=list)
    stream_info: StreamInfo | None = None
    events: list[DiagnosticEvent] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    health_report: HealthReport | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    checks_completed: list[str] = field(default_factory=list)
    checks_not_analyzed: dict[str, str] = field(default_factory=dict)
    config: dict[str, Any] = field(default_factory=dict)
    cancel_reason: str | None = None
    error: str | None = None
    tool_version: str = "0.1.0"

    def __post_init__(self) -> None:
        if isinstance(self.mode, str):
            self.mode = AnalysisMode(self.mode)
        if isinstance(self.state, str):
            self.state = SessionState(self.state)

    @property
    def duration(self) -> float | None:
        if self.started_at is None:
            return None
        end = self.ended_at if self.ended_at is not None else utc_now()
        return max(0.0, end - self.started_at)

    def capture_point(self, capture_id: str) -> CapturePoint | None:
        for cp in self.capture_points:
            if cp.capture_id == capture_id:
                return cp
        return None

    def by_role(self, role: str) -> list[CapturePoint]:
        wanted = getattr(role, "value", role)
        return [cp for cp in self.capture_points if cp.role.value == wanted]

    def start(self) -> None:
        if self.state not in (SessionState.CREATED,):
            raise ValueError(f"Cannot start session in state {self.state.value}")
        self.state = SessionState.RUNNING
        self.started_at = utc_now()

    def complete(self) -> None:
        if self.state in (SessionState.COMPLETED, SessionState.CANCELLED, SessionState.FAILED):
            raise ValueError(f"Session already terminal ({self.state.value})")
        self.state = SessionState.COMPLETED
        self.ended_at = utc_now()

    def cancel(self, reason: str | None = None) -> None:
        if self.state in (SessionState.COMPLETED, SessionState.CANCELLED, SessionState.FAILED):
            return
        self.cancel_reason = reason
        self.state = SessionState.CANCELLED
        self.ended_at = utc_now()

    def fail(self, error: str) -> None:
        if self.state in (SessionState.COMPLETED, SessionState.CANCELLED, SessionState.FAILED):
            return
        self.error = error
        self.state = SessionState.FAILED
        self.ended_at = utc_now()

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "mode": self.mode.value,
            "state": self.state.value,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "stream": self.stream.to_dict(),
            "capture_points": [cp.to_dict() for cp in self.capture_points],
            "stream_info": self.stream_info.to_dict() if self.stream_info else None,
            "events": [e.to_dict() for e in self.events],
            "findings": [f.to_dict() for f in self.findings],
            "metrics": self.metrics,
            "checks_completed": list(self.checks_completed),
            "checks_not_analyzed": dict(self.checks_not_analyzed),
            "health_report": self.health_report.to_dict() if self.health_report else None,
            "config": self.config,
            "cancel_reason": self.cancel_reason,
            "error": self.error,
            "tool_version": self.tool_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AnalysisSession:
        return cls(
            session_id=data.get("session_id", str(uuid.uuid4())),
            mode=AnalysisMode(data.get("mode", "offline")),
            state=SessionState(data.get("state", "created")),
            created_at=float(data.get("created_at", utc_now())),
            started_at=data.get("started_at"),
            ended_at=data.get("ended_at"),
            stream=Stream.from_dict(data["stream"]),
            capture_points=[CapturePoint.from_dict(c) for c in data.get("capture_points", [])],
            stream_info=StreamInfo.from_dict(data["stream_info"]) if data.get("stream_info") else None,
            events=[DiagnosticEvent.from_dict(e) for e in data.get("events", [])],
            findings=[Finding.from_dict(f) for f in data.get("findings", [])],
            metrics=dict(data.get("metrics", {})),
            checks_completed=list(data.get("checks_completed", [])),
            checks_not_analyzed=dict(data.get("checks_not_analyzed", {})),
            health_report=HealthReport.from_dict(data["health_report"]) if data.get("health_report") else None,
            config=dict(data.get("config", {})),
            cancel_reason=data.get("cancel_reason"),
            error=data.get("error"),
            tool_version=data.get("tool_version", "0.1.0"),
        )
