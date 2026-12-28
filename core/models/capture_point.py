from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from core.utils.validation import redact_url


class CaptureRole(StrEnum):
    SOURCE_REFERENCE = "source_reference"
    RECEIVER_PRIMARY = "receiver_primary"
    RECEIVER_SECONDARY = "receiver_secondary"
    LOCAL_FILE_REFERENCE = "local_file_reference"


class ClockSource(StrEnum):
    SYSTEM_WALL = "system_wall"
    NTP_SYNCHRONIZED = "ntp_synchronized"
    OPERATOR_SUPPLIED = "operator_supplied"
    MONOTONIC_ESTIMATE = "monotonic_estimate"
    UNKNOWN = "unknown"


@dataclass
class CapturePoint:
    """Metadata about one observation point in an analysis session."""

    session_id: str
    role: CaptureRole
    capture_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    host_label: str = ""
    capture_method: str = ""
    source_identifier: str = ""
    start_time: float | None = None
    end_time: float | None = None
    clock_source: ClockSource = ClockSource.UNKNOWN
    clock_offset_estimate: float | None = None
    capture_drops: dict[str, Any] = field(default_factory=dict)
    artifact_path: str | None = None
    artifact_sha256: str | None = None
    byte_count: int = 0
    packet_count: int = 0
    protocol: str | None = None
    stream_metadata: dict[str, Any] = field(default_factory=dict)
    tool_version: str = "0.1.0"
    network_path_label: str | None = None
    interface_label: str | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.role, str):
            self.role = CaptureRole(self.role)
        if isinstance(self.clock_source, str):
            self.clock_source = ClockSource(self.clock_source)
        if not self.session_id:
            raise ValueError("CapturePoint.session_id is required")
        self.source_identifier = redact_url(self.source_identifier)
        if self.start_time is not None and self.end_time is not None and self.end_time < self.start_time:
            raise ValueError("CapturePoint.end_time must not precede start_time")
        if self.byte_count < 0 or self.packet_count < 0:
            raise ValueError("CapturePoint byte_count/packet_count must be non-negative")

    @property
    def duration(self) -> float | None:
        if self.start_time is None or self.end_time is None:
            return None
        return max(0.0, self.end_time - self.start_time)

    @property
    def is_source(self) -> bool:
        return self.role in (CaptureRole.SOURCE_REFERENCE, CaptureRole.LOCAL_FILE_REFERENCE)

    def timing_warnings(self) -> list[str]:
        warnings: list[str] = []
        if self.clock_source == ClockSource.UNKNOWN:
            warnings.append("clock source is unknown; cross-capture timestamps may not be comparable")
        elif self.clock_source == ClockSource.SYSTEM_WALL:
            warnings.append("system wall clock used; cross-host clocks may drift unless synchronized")
        if self.clock_offset_estimate is not None and abs(self.clock_offset_estimate) > 0.5:
            warnings.append(f"clock offset estimate is {self.clock_offset_estimate:.3f}s")
        if self.start_time is None or self.end_time is None:
            warnings.append("capture start/end time is incomplete")
        return warnings

    def to_dict(self) -> dict[str, Any]:
        return {
            "capture_id": self.capture_id,
            "session_id": self.session_id,
            "role": self.role.value,
            "host_label": self.host_label,
            "capture_method": self.capture_method,
            "source_identifier": self.source_identifier,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "clock_source": self.clock_source.value,
            "clock_offset_estimate": self.clock_offset_estimate,
            "capture_drops": self.capture_drops,
            "artifact_path": self.artifact_path,
            "artifact_sha256": self.artifact_sha256,
            "byte_count": self.byte_count,
            "packet_count": self.packet_count,
            "protocol": self.protocol,
            "stream_metadata": self.stream_metadata,
            "tool_version": self.tool_version,
            "network_path_label": self.network_path_label,
            "interface_label": self.interface_label,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CapturePoint:
        return cls(
            capture_id=data.get("capture_id", str(uuid.uuid4())),
            session_id=data["session_id"],
            role=CaptureRole(data["role"]),
            host_label=data.get("host_label", ""),
            capture_method=data.get("capture_method", ""),
            source_identifier=data.get("source_identifier", ""),
            start_time=data.get("start_time"),
            end_time=data.get("end_time"),
            clock_source=ClockSource(data.get("clock_source", "unknown")),
            clock_offset_estimate=data.get("clock_offset_estimate"),
            capture_drops=dict(data.get("capture_drops", {})),
            artifact_path=data.get("artifact_path"),
            artifact_sha256=data.get("artifact_sha256"),
            byte_count=int(data.get("byte_count", 0)),
            packet_count=int(data.get("packet_count", 0)),
            protocol=data.get("protocol"),
            stream_metadata=dict(data.get("stream_metadata", {})),
            tool_version=data.get("tool_version", "0.1.0"),
            network_path_label=data.get("network_path_label"),
            interface_label=data.get("interface_label"),
            notes=data.get("notes"),
        )


def intervals_overlap(
    a_start: float | None,
    a_end: float | None,
    b_start: float | None,
    b_end: float | None,
) -> bool | None:
    """Return whether two capture intervals overlap, or None if unknown."""
    if None in (a_start, a_end, b_start, b_end):
        return None
    return max(a_start, b_start) <= min(a_end, b_end)
