from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from core.models.codes import DiagnosticCategory, DiagnosticCode, code_info
from core.utils.time import utc_now


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class EventNature(StrEnum):
    OBSERVATION = "observation"
    HYPOTHESIS = "hypothesis"


@dataclass
class DiagnosticEvent:
    """A single diagnostic observation or inferred hypothesis with evidence."""

    session_id: str
    code: str
    category: str
    severity: Severity
    description: str
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    nature: EventNature = EventNature.OBSERVATION
    start_time: float | None = None
    end_time: float | None = None
    stream_index: int | None = None
    pid: int | None = None
    track: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0
    detector: str = ""
    detector_version: str = "1.0.0"

    def __post_init__(self) -> None:
        if isinstance(self.code, DiagnosticCode):
            self.code = self.code.value
        if isinstance(self.category, DiagnosticCategory):
            self.category = self.category.value
        if isinstance(self.severity, str):
            self.severity = Severity(self.severity)
        if isinstance(self.nature, str):
            self.nature = EventNature(self.nature)
        if not self.code:
            raise ValueError("DiagnosticEvent.code is required")
        if not self.category:
            try:
                self.category = code_info(self.code).category.value
            except (ValueError, KeyError):
                raise ValueError(f"DiagnosticEvent.category is required for code {self.code}") from None
        if not self.session_id:
            raise ValueError("DiagnosticEvent.session_id is required")
        if not self.description:
            raise ValueError("DiagnosticEvent.description is required")
        if self.start_time is not None and self.end_time is not None and self.end_time < self.start_time:
            raise ValueError("DiagnosticEvent.end_time must not precede start_time")
        if not (0.0 <= self.confidence <= 1.0) or math.isnan(self.confidence):
            raise ValueError("DiagnosticEvent.confidence must be within [0, 1]")
        if self.pid is not None and not (0 <= self.pid <= 0x1FFF):
            raise ValueError("DiagnosticEvent.pid must be within [0, 0x1FFF]")
        if self.evidence is None:
            self.evidence = {}

    @property
    def duration(self) -> float | None:
        if self.start_time is None or self.end_time is None:
            return None
        return max(0.0, self.end_time - self.start_time)

    @classmethod
    def create(
        cls,
        *,
        session_id: str,
        code: DiagnosticCode | str,
        severity: Severity | str,
        description: str,
        detector: str,
        detector_version: str = "1.0.0",
        category: DiagnosticCategory | str | None = None,
        nature: EventNature = EventNature.OBSERVATION,
        start_time: float | None = None,
        end_time: float | None = None,
        stream_index: int | None = None,
        pid: int | None = None,
        track: str | None = None,
        evidence: dict[str, Any] | None = None,
        confidence: float = 1.0,
        event_id: str | None = None,
    ) -> DiagnosticEvent:
        code_str = code.value if isinstance(code, DiagnosticCode) else code
        if category is None:
            try:
                category = code_info(code_str).category
            except (ValueError, KeyError):
                category = DiagnosticCategory.TRANSPORT
        return cls(
            event_id=event_id or str(uuid.uuid4()),
            session_id=session_id,
            code=code_str,
            category=category.value if isinstance(category, DiagnosticCategory) else str(category),
            severity=Severity(severity),
            description=description,
            nature=EventNature(nature),
            start_time=start_time,
            end_time=end_time,
            stream_index=stream_index,
            pid=pid,
            track=track,
            evidence=dict(evidence or {}),
            confidence=confidence,
            detector=detector,
            detector_version=detector_version,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "session_id": self.session_id,
            "nature": self.nature.value,
            "code": self.code,
            "category": self.category,
            "severity": self.severity.value,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "stream_index": self.stream_index,
            "pid": self.pid,
            "track": self.track,
            "description": self.description,
            "evidence": self.evidence,
            "confidence": self.confidence,
            "detector": self.detector,
            "detector_version": self.detector_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DiagnosticEvent:
        return cls(
            event_id=data.get("event_id", str(uuid.uuid4())),
            session_id=data["session_id"],
            code=data["code"],
            category=data.get("category", ""),
            severity=Severity(data["severity"]),
            nature=EventNature(data.get("nature", "observation")),
            description=data["description"],
            start_time=data.get("start_time"),
            end_time=data.get("end_time"),
            stream_index=data.get("stream_index"),
            pid=data.get("pid"),
            track=data.get("track"),
            evidence=dict(data.get("evidence", {})),
            confidence=float(data.get("confidence", 1.0)),
            detector=data.get("detector", ""),
            detector_version=data.get("detector_version", "1.0.0"),
        )

    def sort_key(self) -> tuple[float, str]:
        return (self.start_time if self.start_time is not None else -1.0, self.event_id)


def default_event_time(now: float | None = None) -> float:
    return utc_now() if now is None else now
