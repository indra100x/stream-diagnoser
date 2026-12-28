from __future__ import annotations

from typing import Any

from core.analyzers.media.frame_inspector import (
    PACKET_FIELDS,
    BitrateAggregator,
    find_bitrate_changes,
    scan_ffprobe_records,
)
from core.diagnostics.base import DiagnosticContext, DiagnosticModule, ModuleResult
from core.diagnostics.media import (
    artifact_source,
    ffprobe_path,
    get_probe_result,
    section_config,
)
from core.models.codes import DiagnosticCode
from core.models.diagnostic_event import DiagnosticEvent, Severity
from core.models.stream import StreamKind
from core.utils.subprocess import CancelledError

BITRATE_DETECTOR = "diagnostics.bitrate"
BITRATE_VERSION = "1.0.0"


class BitrateDiagnosticsModule(DiagnosticModule):
    """Monitor packet-size bitrate in fixed windows for all discovered streams."""

    name = "media.bitrate"
    version = BITRATE_VERSION

    def analyze(self, context: DiagnosticContext) -> ModuleResult:
        result = ModuleResult()
        artifact = artifact_source(context)
        if artifact is None:
            result.checks_not_analyzed["bitrate.windows"] = "No capture artifact is available"
            return result
        cfg = section_config(context, "bitrate")
        window_s = float(cfg.get("window_s", 1.0))
        min_relative_change = float(cfg.get("min_relative_change", 0.8))
        min_window_packets = int(cfg.get("min_window_packets", 2))
        max_events = max(1, int(cfg.get("max_events_per_stream", 5)))
        max_packets = int(cfg.get("max_packets", 50000))
        scan_timeout = float(cfg.get("scan_timeout_s", 60.0))
        try:
            probe = get_probe_result(context)
        except CancelledError:
            raise
        kind_by_index: dict[int, StreamKind] = {}
        codec_by_index: dict[int, str | None] = {}
        start_by_index: dict[int, float | None] = {}
        if probe is not None and probe.ok:
            for track in probe.tracks:
                kind_by_index[track.index] = track.kind
                codec_by_index[track.index] = track.codec
                start_by_index[track.index] = track.start_time
        aggregator = BitrateAggregator(window_duration_s=window_s)
        scan = scan_ffprobe_records(
            artifact.path,
            entry="packet",
            fields=PACKET_FIELDS,
            select_streams=None,
            ffprobe_path=ffprobe_path(context),
            cancel=context.cancel,
            timeout=scan_timeout,
            max_records=max_packets,
            collect_records=False,
            on_record=aggregator.add,
        )
        if scan.cancelled or context.cancel.cancelled:
            raise CancelledError("Bitrate packet scan cancelled")
        if scan.timed_out or scan.start_failed or scan.error:
            result.checks_not_analyzed["bitrate.windows"] = scan.error or "Packet scan failed"
            result.metrics = {
                "packet_scan": scan.to_dict(),
                "dropped_stream_limit": aggregator.dropped_stream_limit,
            }
            return result
        analyses = aggregator.finalize()
        if not analyses:
            result.checks_not_analyzed["bitrate.windows"] = "No packet size/timestamp records were observed"
            result.metrics = {"packet_scan": scan.to_dict(), "streams": []}
            return result
        changes = find_bitrate_changes(
            analyses,
            min_relative_change=min_relative_change,
            min_window_packets=min_window_packets,
            max_events_per_stream=max_events,
        )
        stream_metrics: list[dict[str, Any]] = []
        checks_streams: list[int] = []
        for stream_index in sorted(analyses):
            analysis = analyses[stream_index]
            kind = kind_by_index.get(stream_index)
            checks_streams.append(stream_index)
            stream_metrics.append(
                {
                    **analysis.to_dict(),
                    "kind": kind.value if kind is not None else "unknown",
                    "codec": codec_by_index.get(stream_index),
                }
            )
            result.checks_completed.append(f"bitrate.windows[stream {stream_index}]")
        result.checks_completed.append("bitrate.window_changes")
        for change in changes:
            stream_index = change["stream_index"]
            kind = kind_by_index.get(stream_index)
            is_audio = kind == StreamKind.AUDIO
            code = DiagnosticCode.MEDIA_AUDIO_BITRATE_CHANGE if is_audio else DiagnosticCode.MEDIA_BITRATE_CHANGE
            first_ts = analyses[stream_index].first_timestamp
            start_time = (first_ts + change["previous_start_offset_s"]) if first_ts is not None else None
            end_time = (first_ts + change["current_end_offset_s"]) if first_ts is not None else None
            direction = "increased" if change["current_bitrate_bps"] > change["previous_bitrate_bps"] else "decreased"
            event = DiagnosticEvent.create(
                session_id=context.session_id,
                code=code,
                severity=Severity.WARNING,
                description=(
                    f"Stream {stream_index} bitrate {direction} from "
                    f"{change['previous_bitrate_bps'] / 1000.0:.1f} kb/s to "
                    f"{change['current_bitrate_bps'] / 1000.0:.1f} kb/s between adjacent "
                    f"{window_s:.2f} s windows (relative change {change['relative_change'] * 100:.1f}%)"
                ),
                detector=BITRATE_DETECTOR,
                detector_version=BITRATE_VERSION,
                start_time=start_time,
                end_time=end_time,
                stream_index=stream_index,
                track=f"{kind.value if kind is not None else 'stream'}:{stream_index}",
                evidence={
                    **change,
                    "kind": kind.value if kind is not None else "unknown",
                    "codec": codec_by_index.get(stream_index),
                    "threshold_relative_change": min_relative_change,
                    "min_window_packets": min_window_packets,
                    "scan_truncated": scan.truncated,
                    "window_overflow": analyses[stream_index].window_overflow,
                    "caveat": "Window bitrate is computed from container packet sizes; variable-bitrate content and partial windows can change rates without a fault",
                    "method": "FFprobe packet sizes grouped into fixed time windows using packet timestamps",
                },
                confidence=0.75,
            )
            result.events.append(event)
        if scan.truncated:
            result.checks_not_analyzed["bitrate.full_coverage"] = (
                f"Packet scan stopped at max_packets={max_packets}; later packets were not analyzed"
            )
        if aggregator.dropped_stream_limit:
            result.checks_not_analyzed["bitrate.stream_limit"] = (
                f"{aggregator.dropped_stream_limit} packet record(s) were dropped because the "
                "maximum stream count for bitrate tracking was reached"
            )
        if aggregator.window_overflow:
            result.checks_not_analyzed["bitrate.window_limit"] = (
                "At least one stream exceeded the maximum tracked windows; bitrate history is partial"
            )
        result.metrics = {
            "streams": stream_metrics,
            "bitrate_change_count": len(changes),
            "window_s": window_s,
            "packet_scan": scan.to_dict(),
            "dropped_stream_limit": aggregator.dropped_stream_limit,
        }
        return result
