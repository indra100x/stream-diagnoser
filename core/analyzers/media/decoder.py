from __future__ import annotations

import array
import math
import queue
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.utils.subprocess import CancellationToken, CommandSpec, StreamProcess, run_command
from core.utils.validation import redact_text

DECODER_DETECTOR = "analyzers.media.decoder"
DECODER_VERSION = "1.0.0"

_ERROR_LINE_RE = re.compile(
    r"(?i)(?:^|[\s\]])(error|invalid data|packet corrupt|corrupt input|"
    r"could not|failed|input buffer exhausted|error decoding|error submitting|"
    r"decode_slice_header error|no frame!|header missing|concealing|"
    r"truncated|missing picture|illegal|out of range|non-existing|"
    r"channel element|scalefactor bands|reserved bit|prediction is not allowed|"
    r"dependent coupling|skip_data_stream_element|decode_pce|input overread|"
    r"overread|invalid frame|decoding error|decode error)"
)


@dataclass
class DecodeCheckResult:
    source: str
    stream_selector: str | None = None
    returncode: int | None = None
    completed: bool = False
    errors: list[str] = field(default_factory=list)
    error_count: int = 0
    stderr_tail: str | None = None
    command: list[str] = field(default_factory=list)
    cancelled: bool = False
    timed_out: bool = False
    start_failed: bool = False
    duration_s: float = 0.0
    error: str | None = None

    @property
    def has_decoder_errors(self) -> bool:
        return bool(self.errors) or (self.returncode not in (0, None) and not self.timed_out)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": redact_text(self.source),
            "stream_selector": self.stream_selector,
            "returncode": self.returncode,
            "completed": self.completed,
            "errors": self.errors,
            "error_count": self.error_count,
            "stderr_tail": self.stderr_tail,
            "command": [redact_text(a) for a in self.command],
            "cancelled": self.cancelled,
            "timed_out": self.timed_out,
            "start_failed": self.start_failed,
            "duration_s": self.duration_s,
            "error": self.error,
        }


def build_decode_command(
    source: str | Path,
    *,
    ffmpeg_path: str = "ffmpeg",
    stream_selector: str | None = None,
    extra_input_args: list[str] | None = None,
) -> list[str]:
    args = [ffmpeg_path, "-hide_banner", "-nostdin", "-v", "warning"]
    if extra_input_args:
        args.extend(str(a) for a in extra_input_args)
    args.extend(["-i", str(source)])
    if stream_selector:
        args.extend(["-map", stream_selector])
    else:
        args.extend(["-map", "0"])
    args.extend(["-f", "null", "-"])
    return args


def run_decode_check(
    source: str | Path,
    *,
    ffmpeg_path: str = "ffmpeg",
    stream_selector: str | None = None,
    cancel: CancellationToken | None = None,
    timeout: float = 60.0,
    extra_input_args: list[str] | None = None,
    max_error_lines: int = 50,
) -> DecodeCheckResult:
    """Run FFmpeg decode-to-null and capture decoder error lines as observations."""
    args = build_decode_command(
        source, ffmpeg_path=ffmpeg_path, stream_selector=stream_selector,
        extra_input_args=extra_input_args,
    )
    result = DecodeCheckResult(source=str(source), stream_selector=stream_selector, command=list(args))
    try:
        cmd = run_command(CommandSpec(args=args, timeout=timeout, max_output_bytes=1024 * 1024), cancel)
    except (OSError, ValueError) as exc:
        result.start_failed = True
        result.error = redact_text(f"FFmpeg decoder could not be started: {exc}")
        return result
    result.returncode = cmd.returncode
    result.cancelled = cmd.cancelled
    result.timed_out = cmd.timed_out
    result.duration_s = cmd.duration
    stderr_text = redact_text(cmd.stderr_text)
    if stderr_text:
        result.stderr_tail = stderr_text[-4096:]
    if cmd.cancelled:
        result.error = "Decode check cancelled"
        return result
    if cmd.timed_out:
        result.error = "Decode check timed out"
        return result
    seen: set[str] = set()
    total = 0
    for raw_line in stderr_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        repeated = re.match(r"(?i)^last message repeated (\d+) times?$", line)
        if repeated:
            count = int(repeated.group(1))
            total += count
            continue
        if _ERROR_LINE_RE.search(line):
            total += 1
            cleaned = redact_text(line)[:500]
            if cleaned not in seen and len(result.errors) < max_error_lines:
                seen.add(cleaned)
                result.errors.append(cleaned)
        elif "estimating duration from bitrate" in line.lower():
            # Informational about probing, not a decoder failure.
            continue
    result.error_count = total
    if result.returncode not in (0, None) and not result.errors:
        message = f"FFmpeg exited during decode with code {result.returncode}"
        result.errors.append(message)
        result.error_count = max(result.error_count, 1)
    if result.returncode is not None and result.returncode != 0 and result.error is None:
        result.error = f"FFmpeg decode exited with code {result.returncode}"
    result.completed = cmd.returncode == 0
    return result


@dataclass
class SilenceInterval:
    start_time: float
    end_time: float
    duration_s: float
    mean_rms_dbfs: float
    min_rms_dbfs: float
    max_rms_dbfs: float
    window_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_s": self.duration_s,
            "mean_rms_dbfs": self.mean_rms_dbfs,
            "min_rms_dbfs": self.min_rms_dbfs,
            "max_rms_dbfs": self.max_rms_dbfs,
            "window_count": self.window_count,
        }


@dataclass
class PcmSilenceResult:
    source: str
    stream_selector: str | None = None
    sample_rate: int = 48000
    channels_decoded: int = 1
    threshold_dbfs: float = -50.0
    min_silence_s: float = 0.5
    window_ms: float = 20.0
    decoded_samples: int = 0
    decoded_duration_s: float = 0.0
    windows_total: int = 0
    silent_windows: int = 0
    silence_intervals: list[SilenceInterval] = field(default_factory=list)
    intervals_truncated: bool = False
    total_silence_s: float = 0.0
    truncated: bool = False
    cancelled: bool = False
    timed_out: bool = False
    start_failed: bool = False
    error: str | None = None
    returncode: int | None = None
    stderr_tail: str | None = None
    command: list[str] = field(default_factory=list)
    duration_s: float = 0.0
    reached_eof: bool = False

    def coverage_notes(self) -> list[str]:
        notes: list[str] = []
        if self.truncated:
            notes.append("PCM analysis stopped at the configured duration or byte limit")
        if self.timed_out:
            notes.append("PCM analysis timed out before decoding all audio")
        if not self.reached_eof:
            notes.append("PCM analysis did not reach the end of the audio stream")
        return notes

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": redact_text(self.source),
            "stream_selector": self.stream_selector,
            "sample_rate": self.sample_rate,
            "channels_decoded": self.channels_decoded,
            "threshold_dbfs": self.threshold_dbfs,
            "min_silence_s": self.min_silence_s,
            "window_ms": self.window_ms,
            "decoded_samples": self.decoded_samples,
            "decoded_duration_s": self.decoded_duration_s,
            "windows_total": self.windows_total,
            "silent_windows": self.silent_windows,
            "silence_intervals": [i.to_dict() for i in self.silence_intervals],
            "total_silence_s": self.total_silence_s,
            "truncated": self.truncated,
            "timed_out": self.timed_out,
            "cancelled": self.cancelled,
            "error": self.error,
            "returncode": self.returncode,
            "reached_eof": self.reached_eof,
            "duration_s": self.duration_s,
        }


def build_pcm_command(
    source: str | Path,
    *,
    ffmpeg_path: str = "ffmpeg",
    stream_selector: str = "0:a:0",
    sample_rate: int = 48000,
) -> list[str]:
    return [
        ffmpeg_path, "-hide_banner", "-nostdin", "-v", "error",
        "-i", str(source),
        "-map", stream_selector,
        "-vn", "-ac", "1", "-ar", str(sample_rate),
        "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1",
    ]


def _dbfs(mean_square: float) -> float:
    if mean_square <= 0:
        return -180.0
    rms = math.sqrt(mean_square) / 32768.0
    if rms <= 0:
        return -180.0
    return max(-180.0, 20.0 * math.log10(rms))


def analyze_pcm_silence(
    source: str | Path,
    *,
    ffmpeg_path: str = "ffmpeg",
    stream_selector: str = "0:a:0",
    sample_rate: int = 48000,
    threshold_dbfs: float = -50.0,
    min_silence_s: float = 0.5,
    window_ms: float = 20.0,
    max_seconds: float | None = None,
    max_pcm_bytes: int | None = 32 * 1024 * 1024,
    timeout: float = 60.0,
    max_intervals: int = 100,
    cancel: CancellationToken | None = None,
) -> PcmSilenceResult:
    """Decode audio to mono 16-bit PCM and measure RMS windows for silence.

    Silence here means decoded PCM was below ``threshold_dbfs``. It is distinct
    from missing packets or timestamp gaps and is labeled as decoded audio.
    """
    started = time.monotonic()
    if sample_rate <= 0:
        sample_rate = 48000
    window_ms = max(1.0, float(window_ms))
    args = build_pcm_command(
        source, ffmpeg_path=ffmpeg_path, stream_selector=stream_selector, sample_rate=sample_rate
    )
    result = PcmSilenceResult(
        source=str(source), stream_selector=stream_selector, sample_rate=sample_rate,
        threshold_dbfs=float(threshold_dbfs), min_silence_s=max(0.0, float(min_silence_s)),
        window_ms=window_ms, command=list(args),
    )
    if cancel is not None and cancel.cancelled:
        result.cancelled = True
        result.error = "PCM analysis cancelled"
        return result
    try:
        stream = StreamProcess.start(args)
    except (OSError, ValueError) as exc:
        result.start_failed = True
        result.error = redact_text(f"FFmpeg PCM decoder could not be started: {exc}")
        result.duration_s = time.monotonic() - started
        return result
    window_samples = max(1, int(round(sample_rate * window_ms / 1000.0)))
    window_bytes = window_samples * 2
    deadline = started + timeout if timeout and timeout > 0 else None
    chunks: queue.Queue[bytes | None] = queue.Queue(maxsize=64)
    assert stream.proc.stdout is not None

    def _drain_stdout() -> None:
        try:
            while True:
                chunk = stream.proc.stdout.read(16384)
                if not chunk:
                    break
                chunks.put(chunk)
        except Exception:
            pass
        finally:
            try:
                chunks.put(None)
            except Exception:
                pass

    reader = threading.Thread(target=_drain_stdout, daemon=True)
    reader.start()
    pcm_buffer = bytearray()
    total_bytes = 0
    decoded_samples = 0
    windows_total = 0
    silent_windows = 0
    active_start_sample: int | None = None
    active_start_time = 0.0
    active_sum_sq = 0.0
    active_windows = 0
    active_min = 180.0
    active_max = -180.0
    finished_normally = False
    eof = False

    def _close_interval(end_sample: int, end_time: float) -> None:
        nonlocal active_start_sample, active_sum_sq, active_windows, active_min, active_max
        if active_start_sample is None:
            return
        duration = max(0.0, end_time - active_start_time)
        if duration >= result.min_silence_s:
            mean_sq = active_sum_sq / active_windows if active_windows else 0.0
            interval = SilenceInterval(
                start_time=active_start_time,
                end_time=end_time,
                duration_s=duration,
                mean_rms_dbfs=_dbfs(mean_sq),
                min_rms_dbfs=active_min,
                max_rms_dbfs=active_max,
                window_count=active_windows,
            )
            result.silence_intervals.append(interval)
            result.total_silence_s += duration
            if len(result.silence_intervals) >= max_intervals:
                result.intervals_truncated = True
        active_start_sample = None
        active_sum_sq = 0.0
        active_windows = 0
        active_min = 180.0
        active_max = -180.0

    def _process_window(raw: bytes, sample_count: int) -> None:
        nonlocal windows_total, silent_windows, active_start_sample, active_start_time
        nonlocal active_sum_sq, active_windows, active_min, active_max
        samples = array.array("h")
        samples.frombytes(raw[: sample_count * 2])
        if sys.byteorder != "little":
            samples.byteswap()
        if not samples:
            return
        sum_sq = 0
        for value in samples:
            sum_sq += value * value
        mean_sq = sum_sq / len(samples)
        dbfs = _dbfs(mean_sq)
        windows_total += 1
        window_start_time = (windows_total - 1) * window_samples / sample_rate
        if dbfs <= result.threshold_dbfs:
            silent_windows += 1
            if active_start_sample is None and not result.intervals_truncated:
                active_start_sample = (windows_total - 1) * window_samples
                active_start_time = window_start_time
            if active_start_sample is not None:
                active_sum_sq += mean_sq
                active_windows += 1
                active_min = min(active_min, dbfs)
                active_max = max(active_max, dbfs)
        else:
            if active_start_sample is not None:
                _close_interval((windows_total - 1) * window_samples, window_start_time)
            elif result.intervals_truncated:
                pass

    try:
        while True:
            if cancel is not None and cancel.cancelled:
                result.cancelled = True
                result.error = "PCM analysis cancelled"
                break
            now = time.monotonic()
            if deadline is not None and now >= deadline:
                result.timed_out = True
                result.error = "PCM analysis timed out"
                break
            if max_seconds is not None and decoded_samples >= int(sample_rate * max_seconds):
                result.truncated = True
                break
            if max_pcm_bytes is not None and total_bytes >= max_pcm_bytes:
                result.truncated = True
                break
            try:
                chunk = chunks.get(timeout=0.1)
            except queue.Empty:
                if stream.proc.poll() is not None:
                    try:
                        chunk = chunks.get_nowait()
                    except queue.Empty:
                        break
                else:
                    continue
            if chunk is None:
                eof = True
                break
            total_bytes += len(chunk)
            pcm_buffer.extend(chunk)
            while len(pcm_buffer) >= window_bytes:
                raw = bytes(pcm_buffer[:window_bytes])
                del pcm_buffer[:window_bytes]
                _process_window(raw, window_samples)
                decoded_samples += window_samples
                if max_seconds is not None and decoded_samples >= int(sample_rate * max_seconds):
                    result.truncated = True
                    break
            if result.truncated:
                break
        # Process a final partial window so short clips are measurable.
        if len(pcm_buffer) >= 2 and not result.truncated:
            usable = len(pcm_buffer) // 2
            _process_window(bytes(pcm_buffer[: usable * 2]), usable)
            decoded_samples += usable
            pcm_buffer.clear()
        if active_start_sample is not None:
            current_end_time = decoded_samples / sample_rate
            _close_interval(decoded_samples, current_end_time)
        if stream.proc.poll() is None:
            stream.kill()
        result.returncode = stream.close()
        reader.join(timeout=1.0)
        stderr_text = redact_text(stream.stderr_text)
        if stderr_text.strip():
            result.stderr_tail = stderr_text[-2048:]
            if result.error is None and not stream.proc.returncode == 0:
                result.error = f"FFmpeg PCM decode failed: {stderr_text.strip().splitlines()[-1][:300]}"
        finished_normally = eof and not result.cancelled and not result.timed_out
        if finished_normally and result.returncode == 0 and result.error is None:
            result.reached_eof = True
        result.decoded_samples = decoded_samples
        result.decoded_duration_s = decoded_samples / sample_rate if sample_rate else 0.0
        result.windows_total = windows_total
        result.silent_windows = silent_windows
        result.duration_s = time.monotonic() - started
        if result.decoded_samples == 0 and result.error is None:
            result.error = "No PCM audio samples were decoded"
    finally:
        if stream.proc.poll() is None:
            stream.kill()
            try:
                stream.close()
            except Exception:
                pass
        try:
            stream.close()
        except Exception:
            pass
        reader.join(timeout=0.5)
    return result
