from __future__ import annotations

from typing import Any

from core.analyzers.mpegts.timestamps import classify_stream_type
from core.diagnostics.base import DiagnosticContext, DiagnosticModule, ModuleResult
from core.diagnostics.media import section_config
from core.diagnostics.transport import get_ts_analysis
from core.models.codes import DiagnosticCode
from core.models.diagnostic_event import DiagnosticEvent, Severity

TIMESTAMP_DETECTOR = "diagnostics.timestamps"
TIMESTAMP_VERSION = "1.0.0"

_KIND_CODES: dict[str, tuple[DiagnosticCode, Severity, str]] = {
    "pts_gap": (
        DiagnosticCode.TS_PTS_GAP,
        Severity.WARNING,
        "PTS gap on PID {pid} at packet {packet_index}: presentation timestamps advanced by "
        "{delta:.3f} s (threshold {threshold:.3f} s)",
    ),
    "pts_backward": (
        DiagnosticCode.TS_PTS_BACKWARD,
        Severity.ERROR,
        "PTS moved backward on PID {pid} at packet {packet_index}: presentation timestamps "
        "decreased by {abs_delta:.3f} s without wraparound",
    ),
    "pts_wrap": (
        DiagnosticCode.TS_PTS_WRAP,
        Severity.INFO,
        "33-bit PTS wrapped around on PID {pid} at packet {packet_index}; wraparound is expected "
        "and is not itself packet loss",
    ),
    "dts_after_pts": (
        DiagnosticCode.TS_DTS_AFTER_PTS,
        Severity.WARNING,
        "DTS is {abs_delta:.3f} s after PTS on PID {pid} at packet {packet_index} "
        "(tolerance {threshold:.3f} s)",
    ),
    "pcr_gap": (
        DiagnosticCode.TS_PCR_GAP,
        Severity.WARNING,
        "PCR gap on PID {pid} at packet {packet_index}: Program Clock Reference advanced by "
        "{delta:.3f} s (threshold {threshold:.3f} s)",
    ),
    "pcr_backward": (
        DiagnosticCode.TS_PCR_BACKWARD,
        Severity.ERROR,
        "PCR moved backward on PID {pid} at packet {packet_index} by {abs_delta:.3f} s without "
        "wraparound or discontinuity",
    ),
    "av_offset": (
        DiagnosticCode.TS_AV_OFFSET,
        Severity.WARNING,
        "Audio PTS - video PTS = {delta:+.3f} s at the matched sample (tolerance +/-{threshold:.3f} s)",
    ),
}


class TimestampDiagnosticsModule(DiagnosticModule):
    name = "media.timestamps"
    version = TIMESTAMP_VERSION

    def analyze(self, context: DiagnosticContext) -> ModuleResult:
        result_out = ModuleResult()
        result, reason, scan = get_ts_analysis(context)
        if result is None:
            why = reason or "MPEG-TS analysis was not available"
            for key in ("timestamps.pts", "timestamps.pcr", "timestamps.av_sync"):
                result_out.checks_not_analyzed[key] = why
            result_out.metrics = {"timestamps": {"analyzed": False, "reason": why}}
            return result_out
        cfg = section_config(context, "transport")
        timestamp_cfg = cfg.get("timestamps") if isinstance(cfg.get("timestamps"), dict) else {}
        defaults = {
            "pts_gap_seconds": 0.5,
            "pcr_gap_seconds": 1.0,
            "av_offset_tolerance_seconds": 0.5,
            "dts_after_pts_tolerance_seconds": 0.1,
        }
        thresholds = {
            key: float(timestamp_cfg.get(key, value)) for key, value in defaults.items()
        }
        max_per_code = max(1, int(cfg.get("max_timestamp_events_per_code", 50)))
        emitted_counts: dict[str, int] = {}
        omitted_counts: dict[str, int] = {}

        def add_event(
            *,
            issue: Any,
            code: DiagnosticCode,
            severity: Severity,
            description: str,
            confidence: float = 0.95,
        ) -> None:
            key = code.value
            if emitted_counts.get(key, 0) >= max_per_code:
                omitted_counts[key] = omitted_counts.get(key, 0) + 1
                return
            emitted_counts[key] = emitted_counts.get(key, 0) + 1
            prev_t = issue.previous_seconds
            cur_t = issue.current_seconds
            if prev_t is not None and cur_t is not None:
                start_time = min(prev_t, cur_t)
                end_time = max(prev_t, cur_t)
            elif prev_t is not None:
                start_time = end_time = prev_t
            elif cur_t is not None:
                start_time = end_time = cur_t
            else:
                start_time = end_time = None
            evidence: dict[str, Any] = {
                "pid": issue.pid,
                "kind": issue.kind,
                "offset": issue.offset,
                "packet_index": issue.packet_index,
                "previous_raw": issue.previous_raw,
                "current_raw": issue.current_raw,
                "previous_seconds": issue.previous_seconds,
                "current_seconds": issue.current_seconds,
                "delta_seconds": issue.delta_seconds,
                "stream_kind": issue.stream_kind,
                "detail": issue.detail,
                "thresholds": dict(thresholds),
                "method": "PTS/DTS/PCR progression and A/V timeline comparison",
                "caveat": (
                    "Timestamp tolerances are configurable heuristics, not a broadcast-standard "
                    "conformance verdict"
                ),
            }
            evidence.update(dict(issue.extra or {}))
            if issue.kind in ("pcr_gap", "pcr_backward") and issue.delta_seconds is not None:
                evidence["pcr_delta_seconds"] = issue.delta_seconds
            result_out.events.append(
                DiagnosticEvent.create(
                    session_id=context.session_id,
                    code=code,
                    severity=severity,
                    description=description,
                    detector=TIMESTAMP_DETECTOR,
                    detector_version=TIMESTAMP_VERSION,
                    start_time=start_time,
                    end_time=end_time,
                    pid=issue.pid,
                    evidence=evidence,
                    confidence=confidence,
                )
            )

        for issue in result.timestamp_issues:
            mapping = _KIND_CODES.get(issue.kind)
            if mapping is None:
                continue
            code, severity, template = mapping
            if issue.kind in ("pts_gap", "pcr_gap"):
                threshold = (
                    thresholds["pts_gap_seconds"]
                    if issue.kind == "pts_gap"
                    else thresholds["pcr_gap_seconds"]
                )
            elif issue.kind == "av_offset":
                threshold = thresholds["av_offset_tolerance_seconds"]
            elif issue.kind == "dts_after_pts":
                threshold = thresholds["dts_after_pts_tolerance_seconds"]
            else:
                threshold = 0.0
            delta = issue.delta_seconds if issue.delta_seconds is not None else 0.0
            description = template.format(
                pid=issue.pid,
                packet_index=issue.packet_index,
                delta=delta,
                abs_delta=abs(delta),
                threshold=threshold,
            )
            add_event(
                issue=issue,
                code=code,
                severity=severity,
                description=description,
                confidence=0.9 if issue.kind == "av_offset" else 0.95,
            )

        stream_types = result.stream_types_by_pid
        kinds_with_samples: set[str] = set()
        for pid in result.timestamp_samples:
            kind = classify_stream_type(stream_types.get(pid))
            if kind in ("audio", "video"):
                kinds_with_samples.add(kind)
        has_pts = bool(result.timestamp_samples)
        has_pcr = bool(result.pcr_samples)
        if result.packets_total == 0:
            empty_reason = "No complete 188-byte MPEG-TS packets were parsed from the capture"
            for key in ("timestamps.pts", "timestamps.pcr", "timestamps.av_sync"):
                result_out.checks_not_analyzed[key] = empty_reason
        else:
            if has_pts:
                result_out.checks_completed.append("timestamps.pts")
            else:
                result_out.checks_not_analyzed["timestamps.pts"] = (
                    "No PTS samples were observed in the parsed MPEG-TS packets"
                )
            if has_pcr:
                result_out.checks_completed.append("timestamps.pcr")
            else:
                result_out.checks_not_analyzed["timestamps.pcr"] = (
                    "No PCR samples were observed in adaptation fields"
                )
            if {"audio", "video"} <= kinds_with_samples:
                result_out.checks_completed.append("timestamps.av_sync")
            else:
                observed = ", ".join(sorted(kinds_with_samples)) or "none"
                result_out.checks_not_analyzed["timestamps.av_sync"] = (
                    "Audio/video PTS offset requires both audio and video streams with PTS samples; "
                    f"observed media kinds with PTS: {observed}"
                )
        if scan.get("timed_out") or scan.get("byte_capped"):
            result_out.checks_not_analyzed["timestamps.full_coverage"] = (
                "MPEG-TS scan was partial; timestamp checks cover only the bytes that were read"
            )
        dropped_timestamps = int((result.issues_dropped or {}).get("timestamps", 0) or 0)
        if dropped_timestamps:
            result_out.checks_not_analyzed["timestamps.issue_list_complete"] = (
                f"{dropped_timestamps} timestamp issue(s) exceeded analyzer caps and were not retained; "
                "summary counts remain available"
            )
        if omitted_counts:
            result_out.checks_not_analyzed["timestamps.event_list_truncated"] = (
                "Some timestamp observations were omitted from the event list per-code emission cap: "
                + ", ".join(f"{k}={v}" for k, v in sorted(omitted_counts.items()))
            )
        summary = dict(result.timestamp_summary)
        summary.update(
            {
                "analyzed": True,
                "emitted_events": dict(emitted_counts),
                "omitted_events": dict(omitted_counts),
                "kinds_with_pts_samples": sorted(kinds_with_samples),
                "thresholds": dict(thresholds),
            }
        )
        result_out.metrics = {"timestamps": summary}
        result_out.statistics = {
            "timestamp_issue_count": len(result.timestamp_issues),
            "emitted_events": dict(emitted_counts),
        }
        return result_out
