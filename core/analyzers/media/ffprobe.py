from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.models.stream import StreamInfo, StreamKind, TrackInfo
from core.utils.subprocess import CancellationToken, CommandSpec, run_command
from core.utils.time import utc_now
from core.utils.validation import Redactor, redact_text

DETECTOR = "analyzers.media.ffprobe"
DETECTOR_VERSION = "1.0.0"
_VERSION_CACHE: dict[str, str | None] = {}


def _safe_float(value: Any) -> float | None:
    if value is None or value == "N/A":
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def _safe_int(value: Any) -> int | None:
    if value is None or value == "N/A":
        return None
    try:
        result = int(float(value))
    except (TypeError, ValueError):
        return None
    return result


def _parse_rate(value: Any) -> float | None:
    if value is None or value in ("N/A", "0/0", ""):
        return None
    text = str(value)
    if "/" in text:
        num, _, den = text.partition("/")
        try:
            n = float(num)
            d = float(den)
        except ValueError:
            return None
        if d == 0:
            return None
        rate = n / d
    else:
        try:
            rate = float(text)
        except ValueError:
            return None
    if rate <= 0 or rate != rate:
        return None
    return rate


def _parse_pid(stream: dict[str, Any]) -> int | None:
    raw = stream.get("id")
    if isinstance(raw, str) and raw.lower().startswith("0x"):
        try:
            return int(raw, 16)
        except ValueError:
            return None
    return None


def _kind(codec_type: Any) -> StreamKind:
    text = str(codec_type or "").lower()
    if text == "audio":
        return StreamKind.AUDIO
    if text == "video":
        return StreamKind.VIDEO
    if text == "subtitle":
        return StreamKind.SUBTITLE
    if text in ("data", "attachment"):
        return StreamKind.DATA
    return StreamKind.UNKNOWN


def _track_info(stream: dict[str, Any]) -> TrackInfo:
    index = _safe_int(stream.get("index"))
    if index is None:
        index = 0
    frame_rate = _parse_rate(stream.get("avg_frame_rate"))
    if frame_rate is None:
        frame_rate = _parse_rate(stream.get("r_frame_rate"))
    tags = stream.get("tags") if isinstance(stream.get("tags"), dict) else {}
    language = tags.get("language") if isinstance(tags.get("language"), str) else None
    return TrackInfo(
        index=index,
        kind=_kind(stream.get("codec_type")),
        codec=stream.get("codec_name"),
        codec_long_name=stream.get("codec_long_name"),
        pid=_parse_pid(stream),
        language=language,
        sample_rate=_safe_int(stream.get("sample_rate")) or None,
        channels=_safe_int(stream.get("channels")),
        width=_safe_int(stream.get("width")),
        height=_safe_int(stream.get("height")),
        frame_rate=frame_rate,
        bit_rate=_safe_int(stream.get("bit_rate")),
        time_base=stream.get("time_base"),
        start_time=_safe_float(stream.get("start_time")),
        duration=_safe_float(stream.get("duration")),
    )


def _stream_detail(stream: dict[str, Any], redactor: Redactor) -> dict[str, Any]:
    keys = (
        "index", "codec_name", "codec_long_name", "profile", "codec_type",
        "sample_fmt", "sample_rate", "channels", "channel_layout",
        "bits_per_sample", "width", "height", "pix_fmt", "level",
        "r_frame_rate", "avg_frame_rate", "time_base", "start_time",
        "duration", "duration_ts", "bit_rate", "nb_frames", "id",
        "ts_id", "ts_packetsize", "disposition",
    )
    selected = {k: stream.get(k) for k in keys if k in stream}
    if isinstance(stream.get("tags"), dict):
        tags = stream["tags"]
        selected["tags"] = redactor.mapping({k: v for k, v in tags.items() if isinstance(k, str)})
    return redactor.mapping(selected)


def ffprobe_version(ffprobe_path: str = "ffprobe", cancel: CancellationToken | None = None) -> str | None:
    key = str(ffprobe_path)
    if key in _VERSION_CACHE:
        return _VERSION_CACHE[key]
    if not shutil.which(ffprobe_path) and not Path(ffprobe_path).exists():
        _VERSION_CACHE[key] = None
        return None
    try:
        result = run_command(CommandSpec(args=[ffprobe_path, "-version"], timeout=5.0), cancel)
    except OSError:
        _VERSION_CACHE[key] = None
        return None
    if not result.ok:
        _VERSION_CACHE[key] = None
        return None
    first = result.stdout_text.splitlines()[0] if result.stdout_text else ""
    parts = first.split()
    version = parts[2] if len(parts) >= 3 and parts[0].lower() == "ffprobe" else (first or None)
    _VERSION_CACHE[key] = version
    return version


@dataclass
class ProbeResult:
    source: str
    ok: bool = False
    returncode: int | None = None
    duration_seconds: float | None = None
    start_time: float | None = None
    bit_rate: int | None = None
    format_name: str | None = None
    format_long_name: str | None = None
    tracks: list[TrackInfo] = field(default_factory=list)
    streams_detail: list[dict[str, Any]] = field(default_factory=list)
    programs: list[dict[str, Any]] = field(default_factory=list)
    format_tags: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    stderr_tail: str | None = None
    command: list[str] = field(default_factory=list)
    tool_version: str | None = None
    timed_out: bool = False
    cancelled: bool = False
    duration_elapsed: float = 0.0

    def audio_tracks(self) -> list[TrackInfo]:
        return [t for t in self.tracks if t.kind == StreamKind.AUDIO]

    def video_tracks(self) -> list[TrackInfo]:
        return [t for t in self.tracks if t.kind == StreamKind.VIDEO]

    def track_by_index(self, index: int) -> TrackInfo | None:
        for track in self.tracks:
            if track.index == index:
                return track
        return None

    def expected_end_time(self, track: TrackInfo | None = None) -> float | None:
        if track is not None and track.duration is not None:
            start = track.start_time if track.start_time is not None else 0.0
            return start + track.duration
        if self.duration_seconds is not None:
            start = self.start_time if self.start_time is not None else 0.0
            return start + self.duration_seconds
        return None

    def to_stream_info(self, source_identifier: str = "", detected_protocol: str | None = None) -> StreamInfo:
        return StreamInfo(
            source_identifier=source_identifier or self.source,
            container_format=self.format_name,
            format_long_name=self.format_long_name,
            duration_seconds=self.duration_seconds,
            bit_rate=self.bit_rate,
            start_time=self.start_time,
            tracks=list(self.tracks),
            programs=list(self.programs),
            detected_protocol=detected_protocol,
            probed=self.ok,
            probe_error=self.error,
        )

    def to_summary(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "source": redact_text(self.source),
            "container_format": self.format_name,
            "format_long_name": self.format_long_name,
            "duration_seconds": self.duration_seconds,
            "start_time": self.start_time,
            "bit_rate": self.bit_rate,
            "tracks": [t.to_dict() for t in self.tracks],
            "ffprobe_version": self.tool_version,
            "error": self.error,
            "timed_out": self.timed_out,
            "stderr_tail": self.stderr_tail,
            "command": [redact_text(a) for a in self.command],
        }


def probe_media(
    source: str | Path,
    *,
    ffprobe_path: str = "ffprobe",
    cancel: CancellationToken | None = None,
    timeout: float = 30.0,
    count_frames: bool = False,
    show_programs: bool = True,
    tool_version: str | None = None,
) -> ProbeResult:
    """Extract container/stream metadata with FFprobe using an argument array."""
    source_str = str(source)
    started = utc_now()
    version = tool_version if tool_version is not None else ffprobe_version(ffprobe_path, cancel)
    args = [
        ffprobe_path,
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
    ]
    if show_programs:
        args.append("-show_programs")
    if count_frames:
        args.append("-count_frames")
    args.append(source_str)
    result = ProbeResult(source=source_str, command=list(args), tool_version=version)
    try:
        cmd = run_command(CommandSpec(args=args, timeout=timeout, max_output_bytes=8 * 1024 * 1024), cancel)
    except (OSError, ValueError) as exc:
        result.error = redact_text(f"FFprobe could not be started: {exc}")
        result.duration_elapsed = max(0.0, utc_now() - started)
        return result
    result.returncode = cmd.returncode
    result.timed_out = cmd.timed_out
    result.cancelled = cmd.cancelled
    result.duration_elapsed = max(cmd.duration, utc_now() - started)
    stderr_text = redact_text(cmd.stderr_text)
    if stderr_text:
        result.stderr_tail = stderr_text[-2048:]
    if cmd.cancelled:
        result.cancelled = True
        result.error = "Probe cancelled"
        return result
    if cmd.timed_out:
        result.timed_out = True
        result.error = "FFprobe timed out"
        return result
    if cmd.returncode != 0:
        result.error = "FFprobe failed to probe the input"
        if stderr_text.strip():
            result.error = f"{result.error}: {stderr_text.strip().splitlines()[-1][:300]}"
        return result
    try:
        payload = json.loads(cmd.stdout_text)
    except (json.JSONDecodeError, ValueError) as exc:
        result.error = redact_text(f"FFprobe returned invalid JSON: {exc}")
        return result
    if not isinstance(payload, dict):
        result.error = "FFprobe returned an unexpected payload"
        return result
    redactor = Redactor()
    fmt = payload.get("format") if isinstance(payload.get("format"), dict) else {}
    result.format_name = fmt.get("format_name")
    result.format_long_name = fmt.get("format_long_name")
    result.duration_seconds = _safe_float(fmt.get("duration"))
    result.start_time = _safe_float(fmt.get("start_time"))
    result.bit_rate = _safe_int(fmt.get("bit_rate"))
    if isinstance(fmt.get("tags"), dict):
        result.format_tags = redactor.mapping(
            {k: v for k, v in fmt["tags"].items() if isinstance(k, str)}
        )
    streams = payload.get("streams")
    if isinstance(streams, list):
        for stream in streams:
            if not isinstance(stream, dict):
                continue
            try:
                result.tracks.append(_track_info(stream))
            except Exception as exc:  # noqa: BLE001 - metadata should not crash probing
                result.warnings.append(f"Skipped malformed stream entry: {redact_text(str(exc))}")
            result.streams_detail.append(_stream_detail(stream, redactor))
    programs = payload.get("programs")
    if isinstance(programs, list):
        result.programs = [
            redactor.mapping(p) for p in programs if isinstance(p, dict)
        ]
    if not result.tracks:
        result.warnings.append("FFprobe reported no streams/tracks")
    if result.duration_seconds is None:
        result.warnings.append("Container duration is unavailable; gap coverage is limited")
    result.ok = True
    return result
