from __future__ import annotations

import math
import queue
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.utils.subprocess import CancellationToken
from core.utils.validation import redact_text

DETECTOR = "analyzers.media.frame_inspector"
DETECTOR_VERSION = "1.0.0"

MAX_RECORD_LINE_BYTES = 64 * 1024


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if text in ("", "N/A", "nan"):
        return None
    try:
        result = float(text)
    except ValueError:
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    if text in ("", "N/A"):
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def _parse_compact_line(line: str) -> dict[str, str]:
    record: dict[str, str] = {}
    for part in line.strip().rstrip("|").split("|"):
        if "=" not in part:
            continue
        key, _, value = part.partition("=")
        key = key.strip()
        if key:
            record[key] = value.strip()
    return record


@dataclass
class RecordScan:
    entry: str
    select_streams: str | None = None
    records_seen: int = 0
    records_parsed: int = 0
    skipped_lines: int = 0
    records: list[dict[str, str]] = field(default_factory=list)
    truncated: bool = False
    timed_out: bool = False
    cancelled: bool = False
    start_failed: bool = False
    error: str | None = None
    returncode: int | None = None
    stderr_tail: str | None = None
    command: list[str] = field(default_factory=list)
    duration_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry": self.entry,
            "select_streams": self.select_streams,
            "records_seen": self.records_seen,
            "records_parsed": self.records_parsed,
            "skipped_lines": self.skipped_lines,
            "truncated": self.truncated,
            "timed_out": self.timed_out,
            "cancelled": self.cancelled,
            "error": self.error,
            "returncode": self.returncode,
            "stderr_tail": self.stderr_tail,
            "command": [redact_text(a) for a in self.command],
            "duration_s": self.duration_s,
        }


def build_record_command(
    source: str | Path,
    *,
    entry: str,
    fields: list[str],
    select_streams: str | None = None,
    ffprobe_path: str = "ffprobe",
) -> list[str]:
    args = [ffprobe_path, "-v", "error"]
    if select_streams:
        args.extend(["-select_streams", select_streams])
    args.extend([
        "-show_entries", f"{entry}={','.join(fields)}",
        "-of", "compact=p=0:nk=0",
        str(source),
    ])
    return args


def scan_ffprobe_records(
    source: str | Path,
    *,
    entry: str,
    fields: list[str],
    select_streams: str | None = None,
    ffprobe_path: str = "ffprobe",
    cancel: CancellationToken | None = None,
    timeout: float | None = 60.0,
    max_records: int = 20000,
    collect_records: bool = False,
    on_record: Callable[[dict[str, str]], None] | None = None,
) -> RecordScan:
    """Stream FFprobe frame/packet records incrementally with bounded memory."""
    args = build_record_command(
        source, entry=entry, fields=fields, select_streams=select_streams, ffprobe_path=ffprobe_path
    )
    scan = RecordScan(entry=entry, select_streams=select_streams, command=list(args))
    started = time.monotonic()
    try:
        proc = subprocess.Popen(
            args,
            shell=False,
            stdout=subprocess.PIPE,
            stderr=tempfile.TemporaryFile(mode="w+b"),
            stdin=subprocess.DEVNULL,
        )
    except (OSError, ValueError) as exc:
        scan.start_failed = True
        scan.error = redact_text(f"FFprobe could not be started: {exc}")
        scan.duration_s = time.monotonic() - started
        return scan
    assert proc.stdout is not None
    queue_lines: queue.Queue[str | None] = queue.Queue(maxsize=256)

    def _reader() -> None:
        try:
            while True:
                raw = proc.stdout.readline(MAX_RECORD_LINE_BYTES + 1)
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace")
                queue_lines.put(line)
                if len(raw) > MAX_RECORD_LINE_BYTES:
                    queue_lines.put("__OVERSIZE_LINE__")
        except Exception:
            pass
        finally:
            try:
                queue_lines.put(None)
            except Exception:
                pass

    reader = threading.Thread(target=_reader, daemon=True)
    reader.start()
    deadline = started + timeout if timeout and timeout > 0 else None
    try:
        while True:
            if cancel is not None and cancel.cancelled:
                scan.cancelled = True
                scan.error = "Record scan cancelled"
                break
            if deadline is not None and time.monotonic() >= deadline:
                scan.timed_out = True
                scan.error = "Record scan timed out"
                break
            try:
                line = queue_lines.get(timeout=0.1)
            except queue.Empty:
                if proc.poll() is not None:
                    try:
                        line = queue_lines.get_nowait()
                    except queue.Empty:
                        break
                else:
                    continue
            if line is None:
                break
            if line == "__OVERSIZE_LINE__":
                scan.error = "FFprobe record line exceeded the safe length limit"
                break
            if scan.records_seen >= max_records:
                scan.truncated = True
                break
            scan.records_seen += 1
            record = _parse_compact_line(line)
            if not record:
                scan.skipped_lines += 1
                continue
            scan.records_parsed += 1
            if collect_records:
                scan.records.append(record)
            if on_record is not None:
                on_record(record)
            if scan.records_seen >= max_records:
                scan.truncated = True
                break
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2.0)
        scan.returncode = proc.returncode
        reader.join(timeout=1.0)
        try:
            proc.stderr.seek(0, 2)  # type: ignore[union-attr]
            size = proc.stderr.tell()  # type: ignore[union-attr]
            proc.stderr.seek(max(0, size - 4096))  # type: ignore[union-attr]
            stderr = proc.stderr.read().decode("utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:
            stderr = ""
        finally:
            try:
                proc.stderr.close()  # type: ignore[union-attr]
            except Exception:
                pass
        if stderr.strip():
            scan.stderr_tail = redact_text(stderr)[-2048:]
        if (
            scan.returncode not in (0, None)
            and scan.error is None
            and not scan.cancelled
            and not scan.timed_out
            and not scan.truncated
        ):
            scan.error = f"FFprobe record scan failed with exit code {scan.returncode}"
        if scan.error is None and scan.records_parsed == 0 and not scan.truncated:
            scan.error = "FFprobe produced no records"
    finally:
        if proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=1.0)
            except Exception:
                pass
        scan.duration_s = time.monotonic() - started
    return scan


AUDIO_FRAME_FIELDS = [
    "best_effort_timestamp_time", "pts_time", "pkt_duration_time", "duration_time", "nb_samples",
]
VIDEO_FRAME_FIELDS = [
    "best_effort_timestamp_time", "pts_time", "pkt_duration_time", "duration_time",
    "width", "height", "key_frame", "pict_type",
]
PACKET_FIELDS = ["stream_index", "pts_time", "dts_time", "duration_time", "size", "flags"]


@dataclass
class AudioTimelineAnalysis:
    frame_count: int = 0
    first_timestamp: float | None = None
    last_timestamp: float | None = None
    span_s: float = 0.0
    gaps: list[dict[str, Any]] = field(default_factory=list)
    gap_overflow: bool = False
    backward_count: int = 0
    missing_timestamp_frames: int = 0
    max_gap_s: float = 0.0
    estimated_frame_duration_s: float | None = None
    gap_threshold_s: float = 0.25
    last_frame_duration_s: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_count": self.frame_count,
            "first_timestamp": self.first_timestamp,
            "last_timestamp": self.last_timestamp,
            "span_s": self.span_s,
            "gaps": list(self.gaps),
            "gap_overflow": self.gap_overflow,
            "backward_count": self.backward_count,
            "missing_timestamp_frames": self.missing_timestamp_frames,
            "max_gap_s": self.max_gap_s,
            "estimated_frame_duration_s": self.estimated_frame_duration_s,
            "gap_threshold_s": self.gap_threshold_s,
        }


class AudioTimelineAggregator:
    def __init__(self, *, sample_rate: int | None, gap_threshold_s: float = 0.25, max_gaps: int = 50) -> None:
        self.sample_rate = sample_rate
        self.gap_threshold_s = max(0.0, float(gap_threshold_s))
        self.max_gaps = max_gaps
        self.analysis = AudioTimelineAnalysis(gap_threshold_s=self.gap_threshold_s)

    def add(self, record: dict[str, str]) -> None:
        a = self.analysis
        ts = _to_float(record.get("best_effort_timestamp_time"))
        if ts is None:
            ts = _to_float(record.get("pts_time"))
        if ts is None:
            a.missing_timestamp_frames += 1
            return
        nb_samples = _to_int(record.get("nb_samples"))
        duration: float | None = None
        if nb_samples and self.sample_rate:
            duration = nb_samples / self.sample_rate
        if duration is None:
            duration = _to_float(record.get("pkt_duration_time")) or _to_float(record.get("duration_time"))
        a.frame_count += 1
        if a.first_timestamp is None:
            a.first_timestamp = ts
        if a.last_timestamp is not None:
            delta = ts - a.last_timestamp
            if delta > self.gap_threshold_s:
                if len(a.gaps) < self.max_gaps:
                    a.gaps.append(
                        {
                            "previous_timestamp": a.last_timestamp,
                            "next_timestamp": ts,
                            "delta_s": delta,
                            "previous_frame_duration_s": a.last_frame_duration_s,
                            "frame_index": a.frame_count - 1,
                        }
                    )
                else:
                    a.gap_overflow = True
                a.max_gap_s = max(a.max_gap_s, delta)
            elif delta < -self.gap_threshold_s:
                a.backward_count += 1
        if duration is not None and duration > 0:
            a.last_frame_duration_s = duration
        a.last_timestamp = ts

    def finalize(self) -> AudioTimelineAnalysis:
        a = self.analysis
        if a.first_timestamp is not None and a.last_timestamp is not None:
            a.span_s = max(0.0, a.last_timestamp - a.first_timestamp)
            if a.frame_count >= 2 and a.span_s > 0:
                a.estimated_frame_duration_s = a.span_s / (a.frame_count - 1)
            elif a.last_frame_duration_s is not None:
                a.estimated_frame_duration_s = a.last_frame_duration_s
        elif a.last_frame_duration_s is not None:
            a.estimated_frame_duration_s = a.last_frame_duration_s
        return a


@dataclass
class VideoTimelineAnalysis:
    frame_count: int = 0
    first_timestamp: float | None = None
    last_timestamp: float | None = None
    span_s: float = 0.0
    observed_fps: float | None = None
    gaps: list[dict[str, Any]] = field(default_factory=list)
    gap_overflow: bool = False
    backward_count: int = 0
    missing_timestamp_frames: int = 0
    max_gap_s: float = 0.0
    resolution_changes: list[dict[str, Any]] = field(default_factory=list)
    resolution_change_overflow: bool = False
    initial_width: int | None = None
    initial_height: int | None = None
    final_width: int | None = None
    final_height: int | None = None
    keyframe_count: int = 0
    picture_types: dict[str, int] = field(default_factory=dict)
    gap_threshold_s: float = 0.5
    last_frame_duration_s: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_count": self.frame_count,
            "first_timestamp": self.first_timestamp,
            "last_timestamp": self.last_timestamp,
            "span_s": self.span_s,
            "observed_fps": self.observed_fps,
            "gaps": list(self.gaps),
            "gap_overflow": self.gap_overflow,
            "backward_count": self.backward_count,
            "missing_timestamp_frames": self.missing_timestamp_frames,
            "max_gap_s": self.max_gap_s,
            "resolution_changes": list(self.resolution_changes),
            "resolution_change_overflow": self.resolution_change_overflow,
            "initial_width": self.initial_width,
            "initial_height": self.initial_height,
            "final_width": self.final_width,
            "final_height": self.final_height,
            "keyframe_count": self.keyframe_count,
            "picture_types": dict(self.picture_types),
            "gap_threshold_s": self.gap_threshold_s,
        }


class VideoTimelineAggregator:
    def __init__(self, *, gap_threshold_s: float = 0.5, max_gaps: int = 50, max_resolution_changes: int = 20) -> None:
        self.gap_threshold_s = max(0.0, float(gap_threshold_s))
        self.max_gaps = max_gaps
        self.max_resolution_changes = max_resolution_changes
        self.analysis = VideoTimelineAnalysis(gap_threshold_s=self.gap_threshold_s)
        self._prev_width: int | None = None
        self._prev_height: int | None = None

    def add(self, record: dict[str, str]) -> None:
        a = self.analysis
        ts = _to_float(record.get("best_effort_timestamp_time"))
        if ts is None:
            ts = _to_float(record.get("pts_time"))
        if ts is None:
            a.missing_timestamp_frames += 1
            return
        a.frame_count += 1
        duration = _to_float(record.get("pkt_duration_time")) or _to_float(record.get("duration_time"))
        if a.first_timestamp is None:
            a.first_timestamp = ts
        if a.last_timestamp is not None:
            delta = ts - a.last_timestamp
            if delta > self.gap_threshold_s:
                if len(a.gaps) < self.max_gaps:
                    a.gaps.append(
                        {
                            "previous_timestamp": a.last_timestamp,
                            "next_timestamp": ts,
                            "delta_s": delta,
                            "previous_frame_duration_s": a.last_frame_duration_s,
                            "frame_index": a.frame_count - 1,
                        }
                    )
                else:
                    a.gap_overflow = True
                a.max_gap_s = max(a.max_gap_s, delta)
            elif delta < -self.gap_threshold_s:
                a.backward_count += 1
        width = _to_int(record.get("width"))
        height = _to_int(record.get("height"))
        if width is not None and height is not None:
            if a.initial_width is None:
                a.initial_width, a.initial_height = width, height
            if self._prev_width is not None and self._prev_height is not None:
                if (width, height) != (self._prev_width, self._prev_height):
                    if len(a.resolution_changes) < self.max_resolution_changes:
                        a.resolution_changes.append(
                            {
                                "timestamp_s": ts,
                                "frame_index": a.frame_count - 1,
                                "previous_width": self._prev_width,
                                "previous_height": self._prev_height,
                                "new_width": width,
                                "new_height": height,
                            }
                        )
                    else:
                        a.resolution_change_overflow = True
            self._prev_width, self._prev_height = width, height
            a.final_width, a.final_height = width, height
        if record.get("key_frame") == "1":
            a.keyframe_count += 1
        pict = record.get("pict_type")
        if pict:
            a.picture_types[pict] = a.picture_types.get(pict, 0) + 1
        if duration is not None and duration > 0:
            a.last_frame_duration_s = duration
        a.last_timestamp = ts

    def finalize(self) -> VideoTimelineAnalysis:
        a = self.analysis
        if a.first_timestamp is not None and a.last_timestamp is not None:
            a.span_s = max(0.0, a.last_timestamp - a.first_timestamp)
            if a.frame_count >= 2 and a.span_s > 0:
                a.observed_fps = (a.frame_count - 1) / a.span_s
        return a


@dataclass
class StreamBitrateAnalysis:
    stream_index: int
    total_bytes: int = 0
    total_packets: int = 0
    first_timestamp: float | None = None
    last_timestamp: float | None = None
    span_s: float = 0.0
    average_bitrate_bps: float | None = None
    window_duration_s: float = 1.0
    windows: list[dict[str, Any]] = field(default_factory=list)
    window_overflow: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "stream_index": self.stream_index,
            "total_bytes": self.total_bytes,
            "total_packets": self.total_packets,
            "first_timestamp": self.first_timestamp,
            "last_timestamp": self.last_timestamp,
            "span_s": self.span_s,
            "average_bitrate_bps": self.average_bitrate_bps,
            "window_duration_s": self.window_duration_s,
            "windows": list(self.windows),
            "window_overflow": self.window_overflow,
        }


class BitrateAggregator:
    """Aggregate packet sizes into per-stream time windows using bounded state."""

    def __init__(
        self,
        *,
        window_duration_s: float = 1.0,
        max_streams: int = 16,
        max_windows_per_stream: int = 3600,
    ) -> None:
        self.window_duration_s = max(0.05, float(window_duration_s))
        self.max_streams = max(1, int(max_streams))
        self.max_windows_per_stream = max(1, int(max_windows_per_stream))
        self._streams: dict[int, dict[str, Any]] = {}
        self.dropped_stream_limit = 0
        self._window_overflow = False

    def add(self, record: dict[str, str]) -> None:
        stream_index = _to_int(record.get("stream_index"))
        size = _to_int(record.get("size"))
        ts = _to_float(record.get("pts_time"))
        if ts is None:
            ts = _to_float(record.get("dts_time"))
        if stream_index is None or size is None or ts is None or size < 0:
            return
        if stream_index not in self._streams:
            if len(self._streams) >= self.max_streams:
                self.dropped_stream_limit += 1
                return
            self._streams[stream_index] = {
                "total_bytes": 0,
                "total_packets": 0,
                "first_timestamp": ts,
                "last_timestamp": ts,
                "origin": ts,
                "windows": {},
                "window_overflow": False,
            }
        entry = self._streams[stream_index]
        entry["total_bytes"] += size
        entry["total_packets"] += 1
        entry["first_timestamp"] = min(entry["first_timestamp"], ts)
        entry["last_timestamp"] = max(entry["last_timestamp"], ts)
        window_index = math.floor((ts - entry["origin"]) / self.window_duration_s)
        windows = entry["windows"]
        if window_index not in windows:
            if len(windows) >= self.max_windows_per_stream:
                entry["window_overflow"] = True
                self._window_overflow = True
                return
            windows[window_index] = {
                "bytes": 0, "packets": 0,
                "first_timestamp": ts, "last_timestamp": ts,
            }
        window = windows[window_index]
        window["bytes"] += size
        window["packets"] += 1
        window["first_timestamp"] = min(window["first_timestamp"], ts)
        window["last_timestamp"] = max(window["last_timestamp"], ts)

    @property
    def window_overflow(self) -> bool:
        return self._window_overflow

    def finalize(self) -> dict[int, StreamBitrateAnalysis]:
        results: dict[int, StreamBitrateAnalysis] = {}
        for stream_index, entry in self._streams.items():
            span = max(0.0, entry["last_timestamp"] - entry["first_timestamp"])
            analysis = StreamBitrateAnalysis(
                stream_index=stream_index,
                total_bytes=entry["total_bytes"],
                total_packets=entry["total_packets"],
                first_timestamp=entry["first_timestamp"],
                last_timestamp=entry["last_timestamp"],
                span_s=span,
                window_duration_s=self.window_duration_s,
                window_overflow=entry["window_overflow"],
            )
            if span > 0:
                analysis.average_bitrate_bps = entry["total_bytes"] * 8.0 / span
            else:
                analysis.average_bitrate_bps = entry["total_bytes"] * 8.0 / self.window_duration_s
            for window_index in sorted(entry["windows"]):
                data = entry["windows"][window_index]
                start_offset = max(0.0, window_index * self.window_duration_s)
                end_offset = (window_index + 1) * self.window_duration_s
                observed_span = max(0.0, data["last_timestamp"] - data["first_timestamp"])
                analysis.windows.append(
                    {
                        "window_index": window_index,
                        "start_offset_s": start_offset,
                        "end_offset_s": end_offset,
                        "bytes": data["bytes"],
                        "packets": data["packets"],
                        "bitrate_bps": data["bytes"] * 8.0 / self.window_duration_s,
                        "nominal_window_s": self.window_duration_s,
                        "observed_span_s": observed_span,
                    }
                )
            results[stream_index] = analysis
        return results


def find_bitrate_changes(
    analyses: dict[int, StreamBitrateAnalysis],
    *,
    min_relative_change: float = 0.8,
    min_window_packets: int = 2,
    max_events_per_stream: int = 5,
) -> list[dict[str, Any]]:
    """Compare adjacent eligible fixed windows and return significant changes.

    Windows with fewer than ``min_window_packets`` (for example partial tails)
    and non-contiguous windows are skipped rather than treated as bitrate faults.
    """
    changes: list[dict[str, Any]] = []
    threshold = max(0.0, float(min_relative_change))
    for stream_index in sorted(analyses):
        analysis = analyses[stream_index]
        eligible = [
            w for w in analysis.windows
            if w.get("packets", 0) >= min_window_packets
            and w.get("bytes", 0) > 0
            and w.get("observed_span_s", analysis.window_duration_s)
            >= analysis.window_duration_s * 0.5
        ]
        emitted = 0
        for prev, cur in zip(eligible, eligible[1:], strict=False):
            if cur.get("window_index") != prev.get("window_index", 0) + 1:
                continue
            prev_bps = float(prev["bitrate_bps"])
            cur_bps = float(cur["bitrate_bps"])
            denominator = max(prev_bps, cur_bps)
            if denominator <= 0:
                continue
            relative = abs(cur_bps - prev_bps) / denominator
            if relative >= threshold:
                if emitted < max_events_per_stream:
                    changes.append(
                        {
                            "stream_index": stream_index,
                            "previous_window_index": prev["window_index"],
                            "current_window_index": cur["window_index"],
                            "previous_start_offset_s": prev["start_offset_s"],
                            "previous_end_offset_s": prev["end_offset_s"],
                            "current_start_offset_s": cur["start_offset_s"],
                            "current_end_offset_s": cur["end_offset_s"],
                            "previous_bitrate_bps": prev_bps,
                            "current_bitrate_bps": cur_bps,
                            "relative_change": relative,
                            "previous_packets": prev["packets"],
                            "current_packets": cur["packets"],
                            "window_duration_s": analysis.window_duration_s,
                        }
                    )
                emitted += 1
    return changes
