from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.utils.subprocess import CancellationToken

ChunkCallback = Callable[[bytes, float], None]


@dataclass(frozen=True)
class AdapterCapabilities:
    """Declares what an adapter can genuinely provide, without over-claiming."""

    protocol: str
    display_name: str
    supported_schemes: tuple[str, ...]
    acquisition_method: str
    supports_packet_level_diagnostics: bool
    supports_raw_bytes: bool
    supported_modules: tuple[str, ...]
    exposed_transport_stats: tuple[str, ...] = ()
    known_limitations: tuple[str, ...] = ()
    requires_ffmpeg: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol": self.protocol,
            "display_name": self.display_name,
            "supported_schemes": list(self.supported_schemes),
            "acquisition_method": self.acquisition_method,
            "supports_packet_level_diagnostics": self.supports_packet_level_diagnostics,
            "supports_raw_bytes": self.supports_raw_bytes,
            "supported_modules": list(self.supported_modules),
            "exposed_transport_stats": list(self.exposed_transport_stats),
            "known_limitations": list(self.known_limitations),
            "requires_ffmpeg": self.requires_ffmpeg,
        }


@dataclass
class AcquisitionOptions:
    source: str
    allow_local: bool = False
    capture_artifact: str | None = None
    connect_timeout: float = 10.0
    read_timeout: float = 10.0
    total_timeout: float | None = None
    stall_threshold: float = 3.0
    max_capture_bytes: int | None = None
    max_duration: float | None = None
    reconnect_attempts: int = 0
    reconnect_delay: float = 1.0
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    run_seconds: float | None = None
    keep_media: bool = False
    options: dict[str, Any] = field(default_factory=dict)


@dataclass
class AcquisitionStats:
    bytes_received: int = 0
    packet_count: int | None = None
    start_time: float | None = None
    end_time: float | None = None
    response_status: int | None = None
    content_type: str | None = None
    reconnect_count: int = 0
    read_stalls: int = 0
    stall_events: list[dict[str, Any]] = field(default_factory=list)
    connect_time: float | None = None
    first_byte_time: float | None = None
    total_time: float | None = None
    throughput_bps: float | None = None
    peak_throughput_bps: float | None = None
    min_throughput_bps: float | None = None
    throughput_samples: list[dict[str, Any]] = field(default_factory=list)
    final_url: str | None = None
    artifact_path: str | None = None
    artifact_sha256: str | None = None
    capture_drops: dict[str, Any] = field(default_factory=dict)
    transport_stats: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "bytes_received": self.bytes_received,
            "packet_count": self.packet_count,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "response_status": self.response_status,
            "content_type": self.content_type,
            "reconnect_count": self.reconnect_count,
            "read_stalls": self.read_stalls,
            "stall_events": self.stall_events,
            "connect_time": self.connect_time,
            "first_byte_time": self.first_byte_time,
            "total_time": self.total_time,
            "throughput_bps": self.throughput_bps,
            "peak_throughput_bps": self.peak_throughput_bps,
            "min_throughput_bps": self.min_throughput_bps,
            "throughput_samples": self.throughput_samples,
            "final_url": self.final_url,
            "artifact_path": self.artifact_path,
            "artifact_sha256": self.artifact_sha256,
            "capture_drops": self.capture_drops,
            "transport_stats": self.transport_stats,
            "errors": self.errors,
            "truncated": self.truncated,
        }


@dataclass
class AcquisitionResult:
    success: bool
    stats: AcquisitionStats
    protocol: str = "unknown"
    adapter_name: str = ""
    artifact_path: str | None = None
    error: str | None = None
    cancelled: bool = False
    stream_hint: str | None = None
    warnings: list[str] = field(default_factory=list)
    media_container: str | None = None
    artifact_ephemeral: bool = False
    source_is_packet_preserving: bool = False


class ProtocolAdapter(ABC):
    """Common acquisition interface. Adapters declare capabilities explicitly."""

    @abstractmethod
    def capabilities(self) -> AdapterCapabilities:
        raise NotImplementedError

    def can_handle(self, source: str) -> bool:
        return False

    @abstractmethod
    def acquire(
        self,
        options: AcquisitionOptions,
        cancel: CancellationToken,
        on_chunk: ChunkCallback | None = None,
    ) -> AcquisitionResult:
        raise NotImplementedError

    @staticmethod
    def prepare_artifact(options: AcquisitionOptions) -> Path | None:
        if not options.capture_artifact:
            return None
        path = Path(options.capture_artifact)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
