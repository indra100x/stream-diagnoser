from __future__ import annotations

import hashlib
from pathlib import Path
from urllib.parse import unquote, urlsplit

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
from core.utils.validation import ValidationError, redact_url, validate_source


class FileAdapter(ProtocolAdapter):
    """Local files and file:// URIs, streamed incrementally in bounded chunks."""

    def __init__(self, chunk_size: int = 64 * 1024) -> None:
        self.chunk_size = chunk_size

    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(
            protocol="file",
            display_name="Local file",
            supported_schemes=("file", ""),
            acquisition_method="raw_byte_stream_from_file",
            supports_packet_level_diagnostics=True,
            supports_raw_bytes=True,
            supported_modules=("transport.mpegts", "timestamps", "media.audio", "media.video", "bitrate"),
            exposed_transport_stats=(),
            known_limitations=(
                "Local file capture is the artifact itself; no network transport statistics exist.",
                "Artifact hash is computed while reading the file.",
            ),
        )

    def can_handle(self, source: str) -> bool:
        if not source:
            return False
        parts = urlsplit(source.strip())
        return parts.scheme in ("", "file")

    def resolve_path(self, source: str) -> Path:
        parts = urlsplit(source.strip())
        if parts.scheme == "file":
            if parts.netloc and parts.netloc not in ("", "localhost"):
                raise ValidationError("Remote file:// hosts are not supported")
            return Path(unquote(parts.path))
        return Path(source.strip())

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
                success=False, stats=stats, protocol="file", adapter_name="file", error=str(exc)
            )
        try:
            path = self.resolve_path(options.source)
        except ValidationError as exc:
            return AcquisitionResult(success=False, stats=stats, protocol="file", adapter_name="file", error=str(exc))
        if not path.exists() or not path.is_file():
            error = f"Local file not found: {path}"
            stats.errors.append(error)
            return AcquisitionResult(success=False, stats=stats, protocol="file", adapter_name="file", error=error)

        stats.start_time = utc_now()
        stats.response_status = None
        wants_copy = bool(options.capture_artifact) and Path(options.capture_artifact).resolve() != path.resolve()
        sink: ArtifactSink | None = None
        if wants_copy:
            try:
                sink = ArtifactSink(
                    options.capture_artifact,
                    suffix=path.suffix or ".bin",
                    max_bytes=options.max_capture_bytes,
                )
            except OSError as exc:
                stats.errors.append(f"Cannot open capture artifact: {exc}")
                return AcquisitionResult(
                    success=False, stats=stats, protocol="file", adapter_name="file",
                    error=f"Cannot open capture artifact: {exc}",
                )
        hasher = hashlib.sha256()
        bytes_read = 0
        tampered = False
        try:
            with open(path, "rb") as fh:
                if not wants_copy:
                    stats.artifact_path = str(path)
                while True:
                    if cancel.cancelled:
                        stats.end_time = utc_now()
                        stats.bytes_received = bytes_read
                        stats.artifact_sha256 = hasher.hexdigest()
                        if sink is not None:
                            sink.abort()
                        return AcquisitionResult(
                            success=False,
                            stats=stats,
                            protocol="file",
                            adapter_name="file",
                            cancelled=True,
                            error="Acquisition cancelled",
                            artifact_path=str(path),
                            stream_hint="mpegts" if path.suffix.lower() in (".ts", ".mts", ".m2ts") else None,
                        )
                    chunk = fh.read(self.chunk_size)
                    if not chunk:
                        break
                    if options.max_capture_bytes is not None:
                        remaining = options.max_capture_bytes - bytes_read
                        if remaining <= 0:
                            stats.truncated = True
                            stats.capture_drops["max_capture_bytes"] = options.max_capture_bytes
                            break
                        if len(chunk) > remaining:
                            chunk = chunk[:remaining]
                            stats.truncated = True
                            stats.capture_drops["max_capture_bytes"] = options.max_capture_bytes
                    arrival = utc_now()
                    hasher.update(chunk)
                    bytes_read += len(chunk)
                    if sink is not None:
                        sink.write(chunk)
                    if on_chunk is not None:
                        on_chunk(chunk, arrival)
                    if stats.first_byte_time is None:
                        stats.first_byte_time = arrival
                    stats.end_time = arrival
                    if stats.truncated:
                        break
            stats.end_time = utc_now()
            stats.bytes_received = bytes_read
            stats.artifact_sha256 = hasher.hexdigest()
            stats.total_time = max(0.0, (stats.end_time or utc_now()) - stats.start_time)
            if stats.total_time > 0:
                stats.throughput_bps = bytes_read / stats.total_time
                stats.peak_throughput_bps = stats.throughput_bps
            stats.transport_stats["file_path"] = redact_url(str(path))
            stats.transport_stats["capture_drops"] = dict(stats.capture_drops)
            artifact_path = str(path)
            ephemeral = False
            container_hint = None
            if sink is not None:
                sink_result = sink.close()
                artifact_path = str(sink_result.path) if sink_result.path else artifact_path
                stats.artifact_sha256 = sink_result.sha256
                stats.bytes_received = sink_result.bytes_written
                container_hint = sink_result.container_hint
            return AcquisitionResult(
                success=True,
                stats=stats,
                protocol="file",
                adapter_name="file",
                artifact_path=artifact_path,
                artifact_ephemeral=ephemeral,
                source_is_packet_preserving=True,
                media_container=container_hint,
                stream_hint="mpegts" if path.suffix.lower() in (".ts", ".mts", ".m2ts") else None,
                warnings=(["Capture was truncated at max_capture_bytes"] if stats.truncated else []),
            )
        except OSError as exc:
            if sink is not None:
                sink.abort()
            stats.end_time = utc_now()
            stats.errors.append(f"Read error: {exc}")
            return AcquisitionResult(
                success=False,
                stats=stats,
                protocol="file",
                adapter_name="file",
                error=f"Read error: {exc}",
            )
        finally:
            tampered = True  # noqa: F841
