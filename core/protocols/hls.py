from __future__ import annotations

import hashlib
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from core.analyzers.hls.playlist import (
    HLSPlaylist,
    HLSPlaylistError,
    parse_hls_playlist,
)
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


class HLSAdapter(ProtocolAdapter):
    """HLS playlist and segment acquisition over HTTP(S) or local files."""

    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(
            protocol="hls",
            display_name="HTTP Live Streaming (HLS)",
            supported_schemes=("http", "https", "file", ""),
            acquisition_method="playlist_and_segment_download",
            supports_packet_level_diagnostics=True,
            supports_raw_bytes=True,
            supported_modules=("transport.mpegts", "timestamps", "media.audio", "media.video", "network", "bitrate"),
            exposed_transport_stats=(
                "playlist_metadata",
                "segment_durations",
                "segment_sequence_gaps",
                "segment_fetch_status",
                "throughput",
            ),
            known_limitations=(
                "Concatenated segments preserve segment bytes; fMP4 segments are not MPEG-TS packet streams.",
                "Encrypted segments (AES-128 or others) are fetched as-is and not decrypted; media-level analysis may be unavailable.",
                "Live playlist refresh is opt-in via adapter_options.follow_live and bounded by max_duration/run_seconds.",
                "Segment boundary continuity counter resets are expected when EXT-X-DISCONTINUITY applies.",
            ),
        )

    def can_handle(self, source: str) -> bool:
        text = source.strip().lower()
        if text.startswith(("http://", "https://")):
            path = urlsplit(text).path.lower()
            return path.endswith(".m3u8") or path.endswith(".m3u")
        if text.startswith("file://"):
            return text.split("?", 1)[0].endswith((".m3u8", ".m3u"))
        return text.endswith((".m3u8", ".m3u"))

    def acquire(
        self,
        options: AcquisitionOptions,
        cancel: CancellationToken,
        on_chunk: ChunkCallback | None = None,
    ) -> AcquisitionResult:
        stats = AcquisitionStats()
        stats.start_time = utc_now()
        try:
            validate_source(options.source, allow_local=options.allow_local)
        except ValidationError as exc:
            stats.errors.append(str(exc))
            return AcquisitionResult(
                success=False, stats=stats, protocol="hls", adapter_name="hls", error=str(exc)
            )
        try:
            sink = ArtifactSink(options.capture_artifact, suffix=".ts", max_bytes=options.max_capture_bytes)
        except OSError as exc:
            return AcquisitionResult(
                success=False, stats=stats, protocol="hls", adapter_name="hls",
                error=f"Cannot open capture artifact: {exc}",
            )
        warnings: list[str] = []
        segment_records: list[dict] = []
        segment_gaps: list[dict] = []
        max_segments_recorded = int(options.options.get("max_segments_recorded", 500))
        max_playlist_polls = int(options.options.get("max_playlist_polls", 200))
        follow_live = bool(options.options.get("follow_live", False))
        deadline = _deadline(options)
        cancelled = False
        failed_error: str | None = None
        seen_sequences: set[tuple[str, int]] = set()
        total_bytes = 0
        fetch_errors = 0
        try:
            playlist, playlist_source = self._load_media_playlist(options, cancel)
            if playlist.encryption_methods:
                warnings.extend(w for w in playlist.warnings if "Encryption" in w)
            polls = 0
            while True:
                polls += 1
                media_sequences: dict[str, list] = {}
                for segment in playlist.segments:
                    key = (segment.resolved_uri, segment.sequence)
                    if key in seen_sequences:
                        continue
                    media_sequences.setdefault(segment.resolved_uri, []).append(segment)
                fresh = [s for segs in media_sequences.values() for s in segs]
                for segment in fresh:
                    if cancel.cancelled:
                        cancelled = True
                        break
                    if deadline is not None and time.monotonic() >= deadline:
                        failed_error = "Acquisition timed out"
                        stats.truncated = True
                        stats.errors.append("NET_TIMEOUT: acquisition deadline reached")
                        break
                    try:
                        seg_bytes, fetch_info = self._fetch_segment_bytes(
                            segment.resolved_uri, options, cancel, deadline
                        )
                    except _Cancelled:
                        cancelled = True
                        break
                    except _Timeout as exc:
                        failed_error = "Acquisition timed out"
                        stats.truncated = True
                        stats.errors.append(f"NET_TIMEOUT: {exc}")
                        break
                    except Exception as exc:  # noqa: BLE001 - converted to diagnostic evidence
                        fetch_errors += 1
                        stats.errors.append(redact_text(f"Segment fetch failed: {exc}"))
                        if len(segment_records) < max_segments_recorded:
                            segment_records.append(
                                {
                                    "sequence": segment.sequence,
                                    "uri": redact_url(segment.resolved_uri),
                                    "duration": segment.duration,
                                    "error": redact_text(str(exc)),
                                }
                            )
                        if fetch_errors >= int(options.options.get("max_segment_fetch_errors", 3)):
                            failed_error = "Too many segment fetch errors"
                            break
                        continue
                    arrival = utc_now()
                    if stats.first_byte_time is None:
                        stats.first_byte_time = arrival
                    stats.end_time = arrival
                    total_bytes += len(seg_bytes)
                    if not sink.write(seg_bytes):
                        stats.truncated = True
                        stats.capture_drops["max_capture_bytes"] = options.max_capture_bytes
                    if on_chunk is not None:
                        on_chunk(seg_bytes, arrival)
                    if len(segment_records) < max_segments_recorded:
                        segment_records.append(
                            {
                                "sequence": segment.sequence,
                                "uri": redact_url(segment.resolved_uri),
                                "duration": segment.duration,
                                "bytes": len(seg_bytes),
                                "sha256": hashlib.sha256(seg_bytes).hexdigest(),
                                "status": fetch_info.get("status"),
                                "discontinuity": segment.discontinuity,
                            }
                        )
                    seen_sequences.add((segment.resolved_uri, segment.sequence))
                    if stats.truncated:
                        break
                if cancelled or failed_error or stats.truncated:
                    break
                if not follow_live or playlist.endlist:
                    break
                if polls >= max_playlist_polls:
                    stats.truncated = True
                    break
                # Refresh live playlist after target duration.
                wait_s = max(0.2, (playlist.target_duration or 1.0) * float(options.options.get("live_poll_fraction", 0.5)))
                if cancel.wait(wait_s):
                    cancelled = True
                    break
                if deadline is not None and time.monotonic() >= deadline:
                    stats.truncated = True
                    stats.transport_stats["stopped_at_deadline"] = True
                    break
                try:
                    text, base = self._fetch_playlist_text_with_base(playlist_source, options, cancel)
                    playlist = parse_hls_playlist(text, base_url=base or "")
                except _Cancelled:
                    cancelled = True
                    break
                except _Timeout as exc:
                    failed_error = "Acquisition timed out"
                    stats.errors.append(f"NET_TIMEOUT: {exc}")
                    break
                except Exception as exc:  # noqa: BLE001
                    failed_error = redact_text(f"Playlist refresh failed: {exc}")
                    stats.errors.append(failed_error)
                    break

        except _Cancelled:
            cancelled = True
        except _Timeout as exc:
            failed_error = "Acquisition timed out"
            stats.errors.append(f"NET_TIMEOUT: {exc}")
        except (HLSPlaylistError, ValidationError) as exc:
            failed_error = str(exc)
            stats.errors.append(redact_text(str(exc)))
        except OSError as exc:
            failed_error = redact_text(f"Playlist fetch error: {exc}")
            stats.errors.append(failed_error)
        finally:
            sink_result = sink.close()

        ordered = sorted(segment_records, key=lambda r: r.get("sequence", 0))
        for prev, cur in zip(ordered, ordered[1:], strict=False):
            if "error" in prev or "error" in cur:
                continue
            if cur.get("sequence", 0) > prev.get("sequence", 0) + 1:
                segment_gaps.append(
                    {
                        "previous_sequence": prev["sequence"],
                        "next_sequence": cur["sequence"],
                        "missing_count": cur["sequence"] - prev["sequence"] - 1,
                    }
                )
        stats.end_time = stats.end_time or utc_now()
        stats.total_time = max(0.0, stats.end_time - stats.start_time)
        stats.bytes_received = sink_result.bytes_written
        stats.artifact_path = str(sink_result.path) if sink_result.path else None
        stats.artifact_sha256 = sink_result.sha256
        if stats.total_time > 0:
            stats.throughput_bps = sink_result.bytes_written / stats.total_time
            rates = [r["bytes"] / r["duration"] for r in segment_records if r.get("duration") and r.get("bytes")]
            if rates:
                stats.peak_throughput_bps = max(rates)
                stats.min_throughput_bps = min(rates)
        if sink_result.truncated:
            stats.truncated = True
            stats.capture_drops["max_capture_bytes"] = options.max_capture_bytes
        stats.transport_stats.update(
            {
                "playlist_segments_seen": len(seen_sequences),
                "segments": segment_records,
                "segments_recorded_truncated": len(segment_records) >= max_segments_recorded,
                "segment_gaps": segment_gaps,
                "segment_fetch_errors": fetch_errors,
                "encryption_methods": list(playlist.encryption_methods) if "playlist" in locals() else [],
            }
        )
        if segment_gaps:
            warnings.append(
                f"Detected {len(segment_gaps)} HLS media sequence gap(s); this is a packaging observation, not automatically packet loss"
            )
        if sink_result.ephemeral:
            warnings.append("Capture is stored in a temporary file and removed after analysis unless kept.")
        if not segment_records and not failed_error and not cancelled:
            failed_error = "Playlist contained no downloadable segments"
        success = failed_error is None and not cancelled and len(segment_records) > 0
        return AcquisitionResult(
            success=success,
            stats=stats,
            protocol="hls",
            adapter_name="hls",
            artifact_path=stats.artifact_path,
            error=failed_error,
            cancelled=cancelled,
            artifact_ephemeral=sink_result.ephemeral,
            source_is_packet_preserving=True,
            media_container=sink_result.container_hint,
            stream_hint="mpegts" if sink_result.container_hint == "mpegts" else sink_result.container_hint,
            warnings=warnings,
        )

    def _load_media_playlist(self, options: AcquisitionOptions, cancel: CancellationToken) -> tuple[HLSPlaylist, str]:
        text, base_url = self._fetch_playlist_text_with_base(options.source, options, cancel)
        playlist = parse_hls_playlist(text, base_url=base_url or "")
        playlist_source = options.source
        if playlist.is_master:
            if not playlist.variants:
                raise HLSPlaylistError("Master playlist has no variants")
            best = max(playlist.variants, key=lambda v: v.bandwidth or 0)
            text2, base2 = self._fetch_playlist_text_with_base(best.resolved_uri, options, cancel)
            playlist = parse_hls_playlist(text2, base_url=base2 or best.resolved_uri)
            if playlist.is_master:
                raise HLSPlaylistError("Nested master playlists are not supported")
            playlist_source = best.resolved_uri
        return playlist, playlist_source

    def _fetch_playlist_text_with_base(
        self, source: str, options: AcquisitionOptions, cancel: CancellationToken
    ) -> tuple[str, str | None]:
        if source.lower().startswith(("http://", "https://")):
            validate_source(source, allow_local=options.allow_local)
            text = self._read_url_text(source, options, cancel)
            return text, source
        path = Path(_local_path_from_source(source))
        validate_source(str(path), allow_local=options.allow_local)
        text = path.read_text(encoding="utf-8", errors="replace")
        base = path.parent.as_uri() + "/"
        return text, base

    def _fetch_playlist_text(
        self, source: str, options: AcquisitionOptions, cancel: CancellationToken, is_url: bool
    ) -> HLSPlaylist:
        text, base = self._fetch_playlist_text_with_base(source, options, cancel)
        return parse_hls_playlist(text, base_url=base or "")

    @staticmethod
    def _read_url_text(source: str, options: AcquisitionOptions, cancel: CancellationToken) -> str:
        deadline = _deadline(options)
        headers = {"User-Agent": "StreamDiagnoser/0.1.0"}
        extra_headers = options.options.get("headers") if options.options else None
        if isinstance(extra_headers, dict):
            for k, v in extra_headers.items():
                if isinstance(k, str) and isinstance(v, str):
                    headers[k] = v
        request = urllib.request.Request(source, headers=headers)
        remaining = max(0.1, float(options.connect_timeout))
        if deadline is not None:
            remaining = max(0.1, min(remaining, deadline - time.monotonic()))
        try:
            with urllib.request.urlopen(request, timeout=remaining) as response:
                data = b""
                while len(data) < 5 * 1024 * 1024:
                    if cancel.cancelled:
                        raise _Cancelled()
                    if deadline is not None and time.monotonic() >= deadline:
                        raise _Timeout("playlist fetch exceeded deadline")
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    data += chunk
                return data.decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            raise HLSPlaylistError(f"Playlist HTTP error {exc.code} {exc.reason}") from exc
        except TimeoutError as exc:
            raise _Timeout("playlist fetch timed out") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise _Timeout("playlist fetch timed out") from exc
            raise OSError(redact_text(str(exc.reason))) from exc

    def _fetch_segment_bytes(
        self,
        resolved_uri: str,
        options: AcquisitionOptions,
        cancel: CancellationToken,
        deadline: float | None,
    ) -> tuple[bytes, dict]:
        if resolved_uri.lower().startswith(("http://", "https://")):
            validate_source(resolved_uri, allow_local=options.allow_local)
            headers = {"User-Agent": "StreamDiagnoser/0.1.0"}
            extra = options.options.get("headers") if options.options else None
            if isinstance(extra, dict):
                for k, v in extra.items():
                    if isinstance(k, str) and isinstance(v, str):
                        headers[k] = v
            request = urllib.request.Request(resolved_uri, headers=headers)
            timeout = max(0.1, float(options.read_timeout))
            if deadline is not None:
                timeout = max(0.1, min(timeout, deadline - time.monotonic()))
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    status = getattr(response, "status", None) or response.getcode()
                    chunks: list[bytes] = []
                    total = 0
                    while True:
                        if cancel.cancelled:
                            raise _Cancelled()
                        if deadline is not None and time.monotonic() >= deadline:
                            raise _Timeout("segment fetch exceeded deadline")
                        chunk = response.read(65536)
                        if not chunk:
                            break
                        total += len(chunk)
                        if options.max_capture_bytes is not None and total > options.max_capture_bytes:
                            chunks.append(chunk[: max(0, options.max_capture_bytes - (total - len(chunk)))])
                            break
                        chunks.append(chunk)
                    return b"".join(chunks), {"status": status}
            except urllib.error.HTTPError as exc:
                raise HLSPlaylistError(f"Segment HTTP error {exc.code}") from exc
            except TimeoutError as exc:
                raise _Timeout("segment fetch timed out") from exc
            except urllib.error.URLError as exc:
                if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                    raise _Timeout("segment fetch timed out") from exc
                raise OSError(redact_text(str(exc.reason))) from exc
        path = Path(_local_path_from_source(resolved_uri))
        validate_source(str(path), allow_local=options.allow_local)
        return path.read_bytes(), {"status": None}


class _Cancelled(Exception):
    pass


class _Timeout(Exception):
    pass


def _deadline(options: AcquisitionOptions) -> float | None:
    limits = [v for v in (options.total_timeout, options.run_seconds) if v is not None]
    if not limits:
        return None
    return time.monotonic() + min(limits)


def _local_path_from_source(source: str) -> str:
    parts = urlsplit(source)
    if parts.scheme == "file":
        from urllib.parse import unquote

        return unquote(parts.path)
    return source
