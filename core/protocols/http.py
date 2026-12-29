from __future__ import annotations

import socket
import time
import urllib.error
import urllib.request
from typing import Any

from core.protocols.artifact import ArtifactSink
from core.protocols.base import (
    AcquisitionOptions,
    AcquisitionResult,
    AcquisitionStats,
    AdapterCapabilities,
    ChunkCallback,
    ProtocolAdapter,
)
from core.utils.subprocess import CancellationToken
from core.utils.time import utc_now
from core.utils.validation import ValidationError, redact_text, redact_url, validate_source


def _throughput_summary(
    samples: list[dict[str, Any]],
    bytes_received: int,
    total_time: float | None,
) -> tuple[float | None, float | None, float | None]:
    avg = bytes_received / total_time if total_time and total_time > 0 else None
    if not samples:
        return avg, avg, avg
    rates = [s["bps"] for s in samples]
    return avg, max(rates), min(rates)


class HTTPAdapter(ProtocolAdapter):
    """Raw HTTP(S) byte streaming with stall detection, status capture, and reconnects."""

    def __init__(self, chunk_size: int = 64 * 1024) -> None:
        self.chunk_size = chunk_size

    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(
            protocol="http",
            display_name="HTTP(S) raw byte stream",
            supported_schemes=("http", "https"),
            acquisition_method="raw_byte_stream_http_get",
            supports_packet_level_diagnostics=True,
            supports_raw_bytes=True,
            supported_modules=("transport.mpegts", "timestamps", "media.audio", "media.video", "network", "bitrate"),
            exposed_transport_stats=(
                "response_status",
                "content_type",
                "read_stalls",
                "reconnects",
                "throughput",
                "final_url",
            ),
            known_limitations=(
                "Raw byte acquisition preserves the HTTP body but cannot see lower-layer TCP retransmissions.",
                "When reconnecting, HTTP servers may restart a static body from the beginning; duplicate bytes can appear.",
            ),
        )

    def can_handle(self, source: str) -> bool:
        return source.strip().lower().startswith(("http://", "https://"))

    def acquire(
        self,
        options: AcquisitionOptions,
        cancel: CancellationToken,
        on_chunk: ChunkCallback | None = None,
    ) -> AcquisitionResult:
        stats = AcquisitionStats()
        try:
            validate_source(options.source, allow_local=options.allow_local)
        except ValidationError as exc:
            stats.errors.append(str(exc))
            return AcquisitionResult(
                success=False, stats=stats, protocol="http", adapter_name="http", error=str(exc)
            )
        headers = {
            "User-Agent": "StreamDiagnoser/0.1.0",
            "Accept": "*/*",
        }
        extra_headers = options.options.get("headers") if options.options else None
        if isinstance(extra_headers, dict):
            for k, v in extra_headers.items():
                if isinstance(k, str) and isinstance(v, str):
                    headers[k] = v
        max_stall_records = int(options.options.get("max_stall_records", 200))
        max_throughput_samples = int(options.options.get("max_throughput_samples", 1200))
        read_timeout = max(0.05, float(options.read_timeout))
        stall_threshold = max(0.0, float(options.stall_threshold))
        attempts_left = max(0, int(options.reconnect_attempts))
        stats.start_time = utc_now()
        try:
            sink = ArtifactSink(
                options.capture_artifact,
                suffix=".ts",
                max_bytes=options.max_capture_bytes,
            )
        except OSError as exc:
            stats.errors.append(f"Cannot open capture artifact: {exc}")
            return AcquisitionResult(
                success=False, stats=stats, protocol="http", adapter_name="http",
                error=f"Cannot open capture artifact: {exc}",
            )
        total_bytes = 0
        window_start = time.monotonic()
        window_bytes = 0
        last_chunk_wall: float | None = None
        limit_deadline = (
            time.monotonic() + options.total_timeout if options.total_timeout is not None else None
        )
        if options.run_seconds is not None:
            run_deadline = time.monotonic() + options.run_seconds
            limit_deadline = run_deadline if limit_deadline is None else min(limit_deadline, run_deadline)
        else:
            run_deadline = None
        cancelled = False
        failed_error: str | None = None
        final_url: str | None = None
        try:
            while True:
                if cancel.cancelled:
                    cancelled = True
                    break
                if cancel.stop_requested:
                    stats.truncated = True
                    stats.transport_stats["stopped_by_user"] = True
                    break
                if limit_deadline is not None and time.monotonic() >= limit_deadline:
                    if run_deadline is not None and time.monotonic() >= run_deadline:
                        stats.truncated = True
                        stats.transport_stats["stopped_at_run_seconds"] = options.run_seconds
                    else:
                        stats.truncated = True
                        stats.errors.append("NET_TIMEOUT: total acquisition timeout reached")
                        failed_error = "Acquisition timed out"
                    break
                request = urllib.request.Request(options.source, headers=headers)
                try:
                    response = urllib.request.urlopen(request, timeout=read_timeout)
                except urllib.error.HTTPError as exc:
                    stats.response_status = exc.code
                    message = redact_text(f"HTTP {exc.code} {exc.reason}")
                    failed_error = message
                    break
                except urllib.error.URLError as exc:
                    reason = exc.reason
                    message = redact_text(f"Connection failed: {reason}")
                    stats.errors.append(message)
                    if attempts_left > 0 and not cancel.cancelled:
                        attempts_left -= 1
                        stats.reconnect_count += 1
                        self._sleep(options.reconnect_delay, cancel)
                        continue
                    if isinstance(reason, (socket.timeout, TimeoutError)):
                        failed_error = "Connection timed out"
                    else:
                        failed_error = message
                    break
                except TimeoutError as exc:
                    message = redact_text(f"Connection timeout: {exc}")
                    stats.errors.append(message)
                    if attempts_left > 0 and not cancel.cancelled:
                        attempts_left -= 1
                        stats.reconnect_count += 1
                        self._sleep(options.reconnect_delay, cancel)
                        continue
                    failed_error = "Connection timed out"
                    break
                with response:
                    stats.response_status = getattr(response, "status", None) or response.getcode()
                    stats.content_type = response.headers.get("Content-Type")
                    final_url = response.geturl()
                    last_chunk_wall = None
                    attempt_failed: str | None = None
                    read_fn = getattr(response, "read1", None)
                    try:
                        while True:
                            if cancel.cancelled:
                                cancelled = True
                                break
                            if cancel.stop_requested:
                                stats.truncated = True
                                stats.transport_stats["stopped_by_user"] = True
                                break
                            now_mono = time.monotonic()
                            if limit_deadline is not None and now_mono >= limit_deadline:
                                stats.truncated = True
                                if run_deadline is not None and now_mono >= run_deadline:
                                    stats.transport_stats["stopped_at_run_seconds"] = options.run_seconds
                                else:
                                    stats.errors.append("NET_TIMEOUT: total acquisition timeout reached")
                                    failed_error = "Acquisition timed out"
                                break
                            # Use socket timeout adjusted to remaining deadline
                            try:
                                chunk = read_fn(self.chunk_size) if read_fn is not None else response.read(self.chunk_size)
                            except TimeoutError:
                                stats.read_stalls += 1
                                record = {
                                    "time": utc_now(),
                                    "duration": read_timeout,
                                    "kind": "read_timeout",
                                }
                                if len(stats.stall_events) < max_stall_records:
                                    stats.stall_events.append(record)
                                if attempts_left > 0 and not cancel.cancelled:
                                    attempts_left -= 1
                                    stats.reconnect_count += 1
                                    attempt_failed = "read_timeout_reconnect"
                                    break
                                if stats.bytes_received == 0:
                                    stats.errors.append("NET_TIMEOUT: no bytes received before read timeout")
                                    failed_error = "Read timed out"
                                    break
                                stats.truncated = True
                                stats.errors.append("NET_READ_STALL: read timed out")
                                failed_error = "Read timed out while streaming"
                                break
                            if not chunk:
                                break
                            arrival = utc_now()
                            if last_chunk_wall is not None and stall_threshold > 0:
                                gap = arrival - last_chunk_wall
                                if gap >= stall_threshold:
                                    stats.read_stalls += 1
                                    if len(stats.stall_events) < max_stall_records:
                                        stats.stall_events.append(
                                            {"time": arrival, "duration": gap, "kind": "arrival_gap"}
                                        )
                            last_chunk_wall = arrival
                            if stats.first_byte_time is None:
                                stats.first_byte_time = arrival
                            stats.end_time = arrival
                            stats.bytes_received += len(chunk)
                            total_bytes += len(chunk)
                            window_bytes += len(chunk)
                            if not sink.write(chunk):
                                stats.truncated = True
                                stats.capture_drops["max_capture_bytes"] = options.max_capture_bytes
                            if on_chunk is not None:
                                on_chunk(chunk, arrival)
                            elapsed = now_mono - window_start
                            if elapsed >= 1.0:
                                bps = window_bytes / elapsed
                                if len(stats.throughput_samples) < max_throughput_samples:
                                    stats.throughput_samples.append({"time": arrival, "bps": bps, "bytes": window_bytes})
                                window_start = now_mono
                                window_bytes = 0
                            if stats.truncated:
                                break
                    except (OSError, ValueError) as exc:
                        attempt_failed = redact_text(f"Read error: {exc}")
                        stats.errors.append(attempt_failed)
                    if cancelled:
                        break
                    if stats.truncated:
                        break
                    if attempt_failed == "read_timeout_reconnect":
                        self._sleep(options.reconnect_delay, cancel)
                        continue
                    if attempt_failed:
                        if attempts_left > 0 and not cancel.cancelled:
                            attempts_left -= 1
                            stats.reconnect_count += 1
                            self._sleep(options.reconnect_delay, cancel)
                            continue
                        failed_error = failed_error or attempt_failed
                        break
                    break
        finally:
            sink_result = sink.close()
            if sink_result.write_errors:
                stats.capture_drops["artifact_write_errors"] = sink_result.write_errors
        stats.end_time = stats.end_time or utc_now()
        stats.total_time = max(0.0, stats.end_time - stats.start_time)
        avg, peak, minimum = _throughput_summary(stats.throughput_samples, total_bytes, stats.total_time)
        stats.throughput_bps = avg
        stats.peak_throughput_bps = peak
        stats.min_throughput_bps = minimum
        stats.final_url = redact_url(final_url) if final_url else None
        if sink_result.truncated:
            stats.truncated = True
        stats.artifact_path = str(sink_result.path) if sink_result.path else None
        stats.artifact_sha256 = sink_result.sha256
        stats.bytes_received = sink_result.bytes_written
        stats.transport_stats["content_length_captured"] = sink_result.bytes_written
        success = failed_error is None and not cancelled
        if not success and failed_error and failed_error not in stats.errors:
            stats.errors.append(failed_error)
        warnings: list[str] = []
        if sink_result.ephemeral:
            warnings.append("Capture is stored in a temporary file and removed after analysis unless kept.")
        if stats.truncated:
            if stats.transport_stats.get("stopped_by_user"):
                warnings.append("Live capture was stopped by the user; the received portion was analyzed.")
            else:
                warnings.append("Acquisition was truncated before the source ended.")
        return AcquisitionResult(
            success=success,
            stats=stats,
            protocol="http",
            adapter_name="http",
            artifact_path=stats.artifact_path,
            error=failed_error,
            cancelled=cancelled,
            artifact_ephemeral=sink_result.ephemeral,
            source_is_packet_preserving=True,
            media_container=sink_result.container_hint,
            warnings=warnings,
        )

    @staticmethod
    def _sleep(seconds: float, cancel: CancellationToken) -> None:
        if seconds > 0:
            cancel.wait(seconds)


class MpegTsHttpAdapter(HTTPAdapter):
    """MPEG-TS carried over HTTP(S), acquired as raw bytes without remuxing."""

    def capabilities(self) -> AdapterCapabilities:
        caps = super().capabilities()
        return AdapterCapabilities(
            protocol="mpegts_http",
            display_name="MPEG-TS over HTTP(S)",
            supported_schemes=caps.supported_schemes,
            acquisition_method="raw_byte_stream_http_get",
            supports_packet_level_diagnostics=True,
            supports_raw_bytes=True,
            supported_modules=caps.supported_modules,
            exposed_transport_stats=caps.exposed_transport_stats,
            known_limitations=(
                "MPEG-TS packet analysis operates on the raw HTTP body; HTTP chunking/transport is not part of TS packets.",
                *caps.known_limitations,
            ),
        )

    def can_handle(self, source: str) -> bool:
        text = source.strip().lower()
        if not text.startswith(("http://", "https://")):
            return False
        path = text.split("?", 1)[0].split("#", 1)[0]
        return path.endswith((".ts", ".mts", ".m2ts"))

    def acquire(self, options, cancel, on_chunk=None) -> AcquisitionResult:
        result = super().acquire(options, cancel, on_chunk)
        result.protocol = "mpegts_http"
        result.adapter_name = "mpegts_http"
        return result
