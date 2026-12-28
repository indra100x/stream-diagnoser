from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.models.capture_point import CapturePoint
from core.models.diagnostic_event import DiagnosticEvent
from core.models.finding import Finding
from core.models.stream import StreamInfo
from core.utils.subprocess import CancellationToken


@dataclass
class CaptureArtifact:
    capture_id: str
    role: str
    path: Path
    sha256: str | None = None
    byte_count: int = 0
    is_packet_preserving: bool = True
    container_hint: str | None = None


@dataclass
class DiagnosticContext:
    session_id: str
    config: dict[str, Any] = field(default_factory=dict)
    stream_info: StreamInfo | None = None
    capture_points: list[CapturePoint] = field(default_factory=list)
    artifacts: list[CaptureArtifact] = field(default_factory=list)
    cancel: CancellationToken = field(default_factory=CancellationToken)
    logger: logging.Logger = field(default_factory=lambda: logging.getLogger("stream_diagnoser"))
    metadata: dict[str, Any] = field(default_factory=dict)

    def artifact_for_capture(self, capture_id: str) -> CaptureArtifact | None:
        for artifact in self.artifacts:
            if artifact.capture_id == capture_id:
                return artifact
        return None

    def primary_artifact(self) -> CaptureArtifact | None:
        if not self.artifacts:
            return None
        for artifact in self.artifacts:
            if artifact.role == "receiver_primary":
                return artifact
        return self.artifacts[0]


@dataclass
class ModuleResult:
    events: list[DiagnosticEvent] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    checks_completed: list[str] = field(default_factory=list)
    checks_not_analyzed: dict[str, str] = field(default_factory=dict)
    statistics: dict[str, Any] = field(default_factory=dict)


class DiagnosticModule(ABC):
    """Interface for a diagnostic check module independent of the UI."""

    name: str = "unnamed"
    version: str = "1.0.0"

    @abstractmethod
    def analyze(self, context: DiagnosticContext) -> ModuleResult:
        raise NotImplementedError
