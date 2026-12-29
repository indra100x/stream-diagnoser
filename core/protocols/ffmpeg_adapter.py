from __future__ import annotations

import queue
import re
import threading
import time
from dataclasses import dataclass

from core.protocols.artifact import ArtifactSink
from core.protocols.base import (
    AcquisitionOptions,
    AcquisitionResult,
    AcquisitionStats,
    AdapterCapabilities,
    ChunkCallback,
    ProtocolAdapter,
)
from core.utils.subprocess import CancellationToken, StreamProcess
from core.utils.time import utc_now
from core.utils.validation import ValidationError, redact_text, validate_source

_FFMPEG_STAT_RE = re.compile(
    r"frame=\s*(?P<frame>\S+).*?fps=\s*(?P<fps>\S+).*?(?:size=\s*(?P<size>\S+).*?)?"
    r"time=(?P<time>\d+:\d+:\d+(?:\.\d+)?).*?(?:bitrate=\s*(?P<bitrate>\S+).*?)?"
    r"(?:speed=\s*(?P<speed>\S+))?"
)
_ERROR_HINT_RE = re.compile(
    r"(?i)\b(error|invalid data|failed|connection refused|no such file|not found|timed out|could not)\b"
)


@dataclass(frozen=True)
class FFmpegAdapterSpec:
    protocol: str
    display_name: str
    schemes: tuple[str, ...]
    can_handle_extensions: tuple[str, ...] = ()
    output_format: str = "mpegts"
    supported_modules: tuple[str, ...] = (
        "timestamps",
        "media.audio",
        "media.video",
        "bitrate",
        "network.ffmpeg_stats",
    )
    exposed_transport_stats: tuple[str, ...] = ("ffmpeg_decode_stats", "ffmpeg_exit_code")
    limitations: tuple[str, ...] = ()
    extra_input_args: tuple[str, ...] = ()


class FFmpegRemuxAdapter(ProtocolAdapter):
    """Acquisition through FFmpeg remuxing, used where raw bytes are not exposed.

    The output is a remuxed MPEG-TS; packet-level diagnostics are NOT claimed for
    the original transport because the adapter only sees FFmpeg's output.
    """

    spec = FFmpegAdapterSpec(
        protocol="ffmpeg",
        display_name="FFmpeg remux",
        schemes=(),
        limitations=("Remuxed output only; original transport packet boundaries are not preserved.",),
    )

    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(
            protocol=self.spec.protocol,
            display_name=self.spec.display_name,
            supported_schemes=self.spec.schemes,
            acquisition_method=f"ffmpeg_remux_to_{self.spec.output_format}",
            supports_packet_level_diagnostics=False,
            supports_raw_bytes=False,
            supported_modules=self.spec.supported_modules,
            exposed_transport_stats=self.spec.exposed_transport_stats,
            known_limitations=(
                "Original transport packet boundaries/continuity counters are not exposed; only FFmpeg remuxed output and media timing are inspectable.",
                *self.spec.limitations,
            ),
            requires_ffmpeg=True,
        )

    def can_handle(self, source: str) -> bool:
        lowered = source.strip().lower()
        if lowered.startswith(tuple(s + "://" for s in self.spec.schemes)):
            return True
        path = lowered.split("?", 1)[0]
        return bool(self.spec.can_handle_extensions) and path.endswith(self.spec.can_handle_extensions)

    def build_command(self, options: AcquisitionOptions) -> list[str]:
        args: list[str] = [
            options.ffmpeg_path,
            "-hide_banner",
            "-nostdin",
            "-loglevel",
            "warning",
        ]
        extra_in = list(self.spec.extra_input_args)
        user_in = options.options.get("ffmpeg_input_args") if options.options else None
        if isinstance(user_in, list) and all(isinstance(x, str) for x in user_in):
            extra_in.extend(user_in)
        args.extend(extra_in)
        args.extend(["-i", options.source, "-map", "0", "-c", "copy"])
        if self.spec.output_format == "mpegts":
            args.extend(["-f", "mpegts"])
        elif self.spec.output_format == "matroska":
            args.extend(["-f", "matroska"])
        args.append("pipe:1")
        return args

    def acquire(
        self,
        options: AcquisitionOptions,
        cancel: CancellationToken,
        on_chunk: ChunkCallback | None = None,
    ) -> AcquisitionResult:
        stats = AcquisitionStats()
        stats.start_time = utc_now()
        if cancel.cancelled:
            return AcquisitionResult(
                success=False,
                stats=stats,
                protocol=self.spec.protocol,
                adapter_name=self.spec.protocol,
                cancelled=True,
                error="Acquisition cancelled",
            )
        try:
            validate_source(options.source, allow_local=options.allow_local)
        except ValidationError as exc:
            stats.errors.append(str(exc))
            return AcquisitionResult(
                success=False,
                stats=stats,
                protocol=self.spec.protocol,
                adapter_name=self.spec.protocol,
                error=str(exc),
            )
        try:
            sink = ArtifactSink(options.capture_artifact, suffix=".ts", max_bytes=options.max_capture_bytes)
        except OSError as exc:
            return AcquisitionResult(
                success=False,
                stats=stats,
                protocol=self.spec.protocol,
                adapter_name=self.spec.protocol,
                error=f"Cannot open capture artifact: {exc}",
            )
        command = self.build_command(options)
        limits = [v for v in (options.total_timeout, options.run_seconds) if v is not None]
        deadline = time.monotonic() + min(limits) if limits else None
        run_deadline = time.monotonic() + options.run_seconds if options.run_seconds is not None else None
        cancelled = False
        truncated = False
        error: str | None = None
        stream_proc: StreamProcess | None = None
        try:
            try:
                stream_proc = StreamProcess.start(command)
            except OSError as exc:
                message = redact_text(f"FFmpeg could not be started: {exc}")
                stats.errors.append(message)
                sink.abort()
                return AcquisitionResult(
                    success=False,
                    stats=stats,
                    protocol=self.spec.protocol,
                    adapter_name=self.spec.protocol,
                    error=message,
                )
            assert stream_proc.proc.stdout is not None
            chunks: queue.Queue[bytes | None] = queue.Queue(maxsize=64)

            def _reader() -> None:
                try:
                    while True:
                        chunk = stream_proc.proc.stdout.read(32768)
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

            reader = threading.Thread(target=_reader, daemon=True)
            reader.start()
            last_chunk_wall: float | None = None
            stall_threshold = max(0.0, float(options.stall_threshold))
            while True:
                if cancel.cancelled:
                    cancelled = True
                    stream_proc.kill()
                    break
                if cancel.stop_requested:
                    truncated = True
                    stats.truncated = True
                    stats.transport_stats["stopped_by_user"] = True
                    stream_proc.kill()
                    break
                now_mono = time.monotonic()
                if deadline is not None and now_mono >= deadline:
                    if run_deadline is not None and now_mono >= run_deadline:
                        truncated = True
                        stats.truncated = True
                        stats.transport_stats["stopped_at_run_seconds"] = options.run_seconds
                    else:
                        error = "Acquisition timed out"
                        stats.truncated = True
                        stats.errors.append("NET_TIMEOUT: total acquisition timeout reached")
                    stream_proc.kill()
                    break
                try:
                    chunk = chunks.get(timeout=0.1)
                except queue.Empty:
                    if stream_proc.poll() is not None:
                        break
                    if last_chunk_wall is not None and stall_threshold > 0:
                        gap = utc_now() - last_chunk_wall
                        if gap >= stall_threshold:
                            stats.read_stalls += 1
                            if len(stats.stall_events) < 200:
                                stats.stall_events.append(
                                    {"time": utc_now(), "duration": gap, "kind": "ffmpeg_output_gap"}
                                )
                            last_chunk_wall = utc_now()
                    continue
                if chunk is None:
                    break
                arrival = utc_now()
                if last_chunk_wall is not None and stall_threshold > 0:
                    gap = arrival - last_chunk_wall
                    if gap >= stall_threshold:
                        stats.read_stalls += 1
                        if len(stats.stall_events) < 200:
                            stats.stall_events.append(
                                {"time": arrival, "duration": gap, "kind": "ffmpeg_output_gap"}
                            )
                last_chunk_wall = arrival
                if stats.first_byte_time is None:
                    stats.first_byte_time = arrival
                stats.end_time = arrival
                stats.bytes_received += len(chunk)
                if not sink.write(chunk):
                    truncated = True
                    stats.truncated = True
                    stats.capture_drops["max_capture_bytes"] = options.max_capture_bytes
                if on_chunk is not None:
                    on_chunk(chunk, arrival)
                if stats.truncated:
                    stream_proc.kill()
                    break
            returncode = stream_proc.close()
            reader.join(timeout=1.0)
            stderr_text = stream_proc.stderr_text
            if stderr_text:
                self._parse_stderr(stderr_text, stats)
            stats.transport_stats["ffmpeg_exit_code"] = returncode
            stats.transport_stats["remuxed_output"] = True
            stats.transport_stats["ffmpeg_command"] = [redact_text(a) for a in command]
            if returncode not in (0, None) and not cancelled and not truncated:
                error = error or "FFmpeg failed to acquire the stream"
                if error not in stats.errors:
                    stats.errors.append(error)
            if not cancelled and not truncated and stats.bytes_received == 0 and error is None:
                error = "FFmpeg produced no output"
                stats.errors.append(error)
        finally:
            if stream_proc is not None and stream_proc.proc.poll() is None:
                stream_proc.kill()
            sink_result = sink.close()
        stats.end_time = stats.end_time or utc_now()
        stats.total_time = max(0.0, stats.end_time - stats.start_time)
        if stats.total_time > 0 and sink_result.bytes_written:
            stats.throughput_bps = sink_result.bytes_written / stats.total_time
        stats.artifact_path = str(sink_result.path) if sink_result.path else None
        stats.artifact_sha256 = sink_result.sha256
        stats.bytes_received = sink_result.bytes_written
        if sink_result.truncated:
            stats.truncated = True
            stats.capture_drops["max_capture_bytes"] = options.max_capture_bytes
        success = error is None and not cancelled
        warnings = [
            "Output is remuxed by FFmpeg; packet-level diagnostics describe the remuxed output, not the original transport.",
        ]
        if sink_result.ephemeral:
            warnings.append("Capture is stored in a temporary file and removed after analysis unless kept.")
        if truncated and not cancelled and error is None:
            if stats.transport_stats.get("stopped_by_user"):
                warnings.append("Live capture was stopped by the user; the received portion was analyzed.")
            else:
                warnings.append("Capture stopped at the configured time/byte limit.")
        return AcquisitionResult(
            success=success,
            stats=stats,
            protocol=self.spec.protocol,
            adapter_name=self.spec.protocol,
            artifact_path=stats.artifact_path,
            error=error,
            cancelled=cancelled,
            artifact_ephemeral=sink_result.ephemeral,
            source_is_packet_preserving=False,
            media_container="mpegts" if sink_result.container_hint == "mpegts" else sink_result.container_hint,
            warnings=warnings,
        )

    @staticmethod
    def _parse_stderr(stderr_text: str, stats: AcquisitionStats) -> None:
        lines = stderr_text.splitlines()
        interesting: list[str] = []
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            match = _FFMPEG_STAT_RE.search(stripped)
            if match:
                stats.transport_stats["ffmpeg_stats"] = {
                    k: v for k, v in match.groupdict().items() if v is not None
                }
                continue
            if _ERROR_HINT_RE.search(stripped):
                interesting.append(redact_text(stripped))
        if interesting:
            for msg in interesting[:20]:
                if msg not in stats.errors:
                    stats.errors.append(msg)
            stats.transport_stats["ffmpeg_error_lines"] = len(interesting)
        if lines:
            tail = "\n".join(lines[-10:])
            stats.transport_stats["ffmpeg_stderr_tail"] = redact_text(tail[-2048:])
