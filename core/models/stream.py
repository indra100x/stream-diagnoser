from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from core.utils.validation import redact_url


class StreamKind(StrEnum):
    AUDIO = "audio"
    VIDEO = "video"
    SUBTITLE = "subtitle"
    DATA = "data"
    UNKNOWN = "unknown"


@dataclass
class TrackInfo:
    index: int
    kind: StreamKind = StreamKind.UNKNOWN
    codec: str | None = None
    codec_long_name: str | None = None
    pid: int | None = None
    stream_type: int | None = None
    language: str | None = None
    sample_rate: int | None = None
    channels: int | None = None
    width: int | None = None
    height: int | None = None
    frame_rate: float | None = None
    bit_rate: int | None = None
    time_base: str | None = None
    start_time: float | None = None
    duration: float | None = None

    def __post_init__(self) -> None:
        if isinstance(self.kind, str):
            self.kind = StreamKind(self.kind)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "kind": self.kind.value,
            "codec": self.codec,
            "codec_long_name": self.codec_long_name,
            "pid": self.pid,
            "stream_type": self.stream_type,
            "language": self.language,
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "width": self.width,
            "height": self.height,
            "frame_rate": self.frame_rate,
            "bit_rate": self.bit_rate,
            "time_base": self.time_base,
            "start_time": self.start_time,
            "duration": self.duration,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TrackInfo:
        kind = StreamKind(data.get("kind", "unknown"))
        return cls(
            index=int(data["index"]),
            kind=kind,
            codec=data.get("codec"),
            codec_long_name=data.get("codec_long_name"),
            pid=data.get("pid"),
            stream_type=data.get("stream_type"),
            language=data.get("language"),
            sample_rate=data.get("sample_rate"),
            channels=data.get("channels"),
            width=data.get("width"),
            height=data.get("height"),
            frame_rate=data.get("frame_rate"),
            bit_rate=data.get("bit_rate"),
            time_base=data.get("time_base"),
            start_time=data.get("start_time"),
            duration=data.get("duration"),
        )


@dataclass
class Stream:
    """A stream target (URL or file) with redacted source identifier."""

    source: str
    protocol: str = "unknown"
    scheme: str = ""
    container: str | None = None
    is_local: bool = False
    display_name: str | None = None

    def __post_init__(self) -> None:
        if not self.source:
            raise ValueError("Stream source must not be empty")
        self.source = redact_url(self.source)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "protocol": self.protocol,
            "scheme": self.scheme,
            "container": self.container,
            "is_local": self.is_local,
            "display_name": self.display_name,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Stream:
        return cls(
            source=data["source"],
            protocol=data.get("protocol", "unknown"),
            scheme=data.get("scheme", ""),
            container=data.get("container"),
            is_local=bool(data.get("is_local", False)),
            display_name=data.get("display_name"),
        )


@dataclass
class StreamInfo:
    """Probed metadata about a stream/capture."""

    source_identifier: str = ""
    container_format: str | None = None
    format_long_name: str | None = None
    duration_seconds: float | None = None
    bit_rate: int | None = None
    start_time: float | None = None
    tracks: list[TrackInfo] = field(default_factory=list)
    programs: list[dict[str, Any]] = field(default_factory=list)
    detected_protocol: str | None = None
    probed: bool = False
    probe_error: str | None = None

    def __post_init__(self) -> None:
        if self.source_identifier:
            self.source_identifier = redact_url(self.source_identifier)

    def track_by_index(self, index: int) -> TrackInfo | None:
        for track in self.tracks:
            if track.index == index:
                return track
        return None

    def audio_tracks(self) -> list[TrackInfo]:
        return [t for t in self.tracks if t.kind == StreamKind.AUDIO]

    def video_tracks(self) -> list[TrackInfo]:
        return [t for t in self.tracks if t.kind == StreamKind.VIDEO]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_identifier": self.source_identifier,
            "container_format": self.container_format,
            "format_long_name": self.format_long_name,
            "duration_seconds": self.duration_seconds,
            "bit_rate": self.bit_rate,
            "start_time": self.start_time,
            "tracks": [t.to_dict() for t in self.tracks],
            "programs": self.programs,
            "detected_protocol": self.detected_protocol,
            "probed": self.probed,
            "probe_error": self.probe_error,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StreamInfo:
        return cls(
            source_identifier=data.get("source_identifier", ""),
            container_format=data.get("container_format"),
            format_long_name=data.get("format_long_name"),
            duration_seconds=data.get("duration_seconds"),
            bit_rate=data.get("bit_rate"),
            start_time=data.get("start_time"),
            tracks=[TrackInfo.from_dict(t) for t in data.get("tracks", [])],
            programs=data.get("programs", []),
            detected_protocol=data.get("detected_protocol"),
            probed=bool(data.get("probed", False)),
            probe_error=data.get("probe_error"),
        )
