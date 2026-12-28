from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from core.analyzers.mpegts.analyzer import TSAnalyzer, TSConfig
from core.analyzers.mpegts.timestamps import TimestampConfig
from core.diagnostics.base import DiagnosticContext, DiagnosticModule, ModuleResult
from core.diagnostics.media import section_config
from core.models.codes import DiagnosticCode
from core.models.diagnostic_event import DiagnosticEvent, Severity
from core.utils.subprocess import CancelledError
from core.utils.validation import redact_text

TRANSPORT_DETECTOR = "diagnostics.transport"
TRANSPORT_VERSION = "1.0.0"

_NON_TS_HINTS = {
    "mp4",
    "mov",
    "matroska",
    "webm",
    "mkv",
    "avi",
    "flv",
    "wav",
    "mp3",
    "aac",
    "ogg",
    "mpeg",
    "mpegts_unsupported",
}
_NON_TS_SUFFIXES = {
    ".mp4",
    ".mov",
    ".mkv",
    ".webm",
    ".avi",
    ".flv",
    ".wav",
    ".mp3",
    ".aac",
    ".ogg",
    ".m4a",
}


def _non_ts_reason(context: DiagnosticContext, artifact: Any) -> str | None:
    hint = (artifact.container_hint or "").strip().lower()
    if hint and any(token in hint for token in _NON_TS_HINTS):
        if "mpegts" not in hint:
            return f"Container hint '{hint}' is not MPEG-TS"
    if artifact.path.suffix.lower() in _NON_TS_SUFFIXES:
        return f"File suffix '{artifact.path.suffix}' is not MPEG-TS"
    return None


def _sample_timeline(result: Any, pid: int) -> list[tuple[int, float]]:
    points: list[tuple[int, float]] = []
    for sample_pid, samples in result.timestamp_samples.items():
        for sample in samples:
            if sample.pts_seconds is None:
                continue
            if sample_pid == pid or sample_pid in result.active_media_pids():
                points.append((sample.packet_index, sample.pts_seconds))
    for samples in result.pcr_samples.values():
        for sample in samples:
            value = sample.get("unwrapped_seconds")
            packet_index = sample.get("packet_index")
            if value is not None and packet_index is not None:
                points.append((int(packet_index), float(value)))
    points.sort(key=lambda item: item[0])
    return points


def _time_for_packet(result: Any, pid: int, packet_index: int | None) -> tuple[float | None, float | None, str | None]:
    if packet_index is None:
        return None, None, None
    points = _sample_timeline(result, pid)
    if not points:
        return None, None, None
    before = [(idx, t) for idx, t in points if idx <= packet_index]
    after = [(idx, t) for idx, t in points if idx >= packet_index]
    if before:
        idx, value = before[-1]
    elif after:
        idx, value = after[0]
    else:
        return None, None, None
    if abs(idx - packet_index) > 2000:
        return None, None, None
    return value, value, f"approximate media time from nearest PTS/PCR sample at packet {idx}"


def get_ts_analysis(
    context: DiagnosticContext,
) -> tuple[Any | None, str | None, dict[str, Any]]:
    cached = context.metadata.get("_ts_analysis_result")
    if cached is not None:
        return cached, context.metadata.get("_ts_analysis_error"), context.metadata.get("_ts_scan", {})
    artifact = context.primary_artifact()
    if artifact is None:
        reason = "No capture artifact is available"
        context.metadata["_ts_analysis_error"] = reason
        context.metadata["_ts_scan"] = {}
        return None, reason, {}
    if not artifact.is_packet_preserving:
        reason = (
            "Capture was not preserved as raw packets (adapter does not support raw bytes); "
            "MPEG-TS packet structure was not analyzed"
        )
        context.metadata["_ts_analysis_error"] = reason
        context.metadata["_ts_scan"] = {}
        return None, reason, {}
    non_ts = _non_ts_reason(context, artifact)
    if non_ts:
        context.metadata["_ts_analysis_error"] = non_ts
        context.metadata["_ts_scan"] = {}
        return None, non_ts, {}
    if not artifact.path.exists():
        reason = "Capture artifact file is missing"
        context.metadata["_ts_analysis_error"] = reason
        context.metadata["_ts_scan"] = {}
        return None, reason, {}
    cfg = section_config(context, "transport")
    timeout = float(cfg.get("scan_timeout_s", 120.0))
    max_bytes = cfg.get("max_bytes")
    max_bytes_int = int(max_bytes) if isinstance(max_bytes, (int, float)) and max_bytes > 0 else None
    chunk_size = max(188, int(cfg.get("chunk_bytes", 188 * 512)))
    timestamps_cfg = cfg.get("timestamps")
    ts_timestamp_cfg = TimestampConfig(**timestamps_cfg) if isinstance(timestamps_cfg, dict) else None
    analyzer = TSAnalyzer(
        TSConfig(
            timestamps=ts_timestamp_cfg,
            max_issues=int(cfg.get("max_issues", 2000)),
            max_fingerprints=int(cfg.get("max_fingerprints", 5000)),
            keep_pes_headers=int(cfg.get("keep_pes_headers", 500)),
        )
    )
    started = time.monotonic()
    bytes_read = 0
    timed_out = False
    byte_capped = False
    try:
        with Path(artifact.path).open("rb") as handle:
            while True:
                context.cancel.raise_if_cancelled()
                if time.monotonic() - started >= timeout:
                    timed_out = True
                    break
                remaining = chunk_size
                if max_bytes_int is not None:
                    remaining = min(remaining, max_bytes_int - bytes_read)
                    if remaining <= 0:
                        byte_capped = True
                        break
                chunk = handle.read(remaining)
                if not chunk:
                    break
                bytes_read += len(chunk)
                analyzer.feed(chunk)
        context.cancel.raise_if_cancelled()
    except CancelledError:
        raise
    except OSError as exc:
        reason = redact_text(f"Could not read capture artifact: {exc}")
        context.metadata["_ts_analysis_error"] = reason
        context.metadata["_ts_scan"] = {}
        return None, reason, {}
    result = analyzer.finalize()
    scan = {
        "bytes_read": bytes_read,
        "elapsed_seconds": time.monotonic() - started,
        "timed_out": timed_out,
        "byte_capped": byte_capped,
        "max_bytes": max_bytes_int,
        "max_scan_seconds": timeout,
    }
    context.metadata["_ts_analysis_result"] = result
    context.metadata["_ts_analysis_error"] = None
    context.metadata["_ts_scan"] = scan
    return result, None, scan


def transport_timing(
    result: Any, pid: int, packet_index: int | None
) -> tuple[float | None, float | None, str | None]:
    return _time_for_packet(result, pid, packet_index)


class TransportDiagnosticsModule(DiagnosticModule):
    name = "media.transport"
    version = TRANSPORT_VERSION

    def analyze(self, context: DiagnosticContext) -> ModuleResult:
        result_out = ModuleResult()
        result, reason, scan = get_ts_analysis(context)
        if result is None:
            why = reason or "MPEG-TS analysis was not available"
            for key in (
                "transport.sync",
                "transport.framing",
                "transport.continuity",
                "transport.psi",
                "transport.pes",
            ):
                result_out.checks_not_analyzed[key] = why
            result_out.metrics = {"transport": {"analyzed": False, "reason": why}}
            return result_out
        cfg = section_config(context, "transport")
        max_per_code = max(1, int(cfg.get("max_events_per_code", 50)))
        emitted_counts: dict[str, int] = {}
        omitted_counts: dict[str, int] = {}

        def add_event(
            *,
            code: DiagnosticCode,
            severity: Severity,
            description: str,
            pid: int | None = None,
            start_time: float | None = None,
            end_time: float | None = None,
            evidence: dict[str, Any] | None = None,
            confidence: float = 0.95,
            packet_index: int | None = None,
        ) -> None:
            key = code.value
            count = emitted_counts.get(key, 0)
            if count >= max_per_code:
                omitted_counts[key] = omitted_counts.get(key, 0) + 1
                return
            emitted_counts[key] = count + 1
            payload = dict(evidence or {})
            payload.setdefault("method", "MPEG-TS packet/PSI/PES structure analysis")
            payload.setdefault("source", "raw capture packets")
            if start_time is None and packet_index is not None:
                start_time, end_time, timing_note = _time_for_packet(result, pid if pid is not None else -1, packet_index)
                if timing_note:
                    payload["time_derivation"] = timing_note
            result_out.events.append(
                DiagnosticEvent.create(
                    session_id=context.session_id,
                    code=code,
                    severity=severity,
                    description=description,
                    detector=TRANSPORT_DETECTOR,
                    detector_version=TRANSPORT_VERSION,
                    start_time=start_time,
                    end_time=end_time,
                    pid=pid,
                    evidence=payload,
                    confidence=confidence,
                )
            )

        for loss in result.sync_losses:
            add_event(
                code=DiagnosticCode.TS_SYNC_LOSS,
                severity=Severity.ERROR,
                description=(
                    f"MPEG-TS sync byte was missing at byte offset {loss.offset}; skipped "
                    f"{loss.skipped_bytes} byte(s) to resynchronize"
                ),
                packet_index=loss.packet_index,
                evidence={
                    "offset": loss.offset,
                    "skipped_bytes": loss.skipped_bytes,
                    "resync_offset": loss.resync_offset,
                    "packet_index": loss.packet_index,
                    "reason": loss.reason,
                },
                confidence=0.99,
            )
        for truncated in result.truncated_packets:
            add_event(
                code=DiagnosticCode.TS_TRUNCATED_PACKET,
                severity=Severity.WARNING,
                description=(
                    f"MPEG-TS capture ended with {truncated.remaining_bytes} trailing byte(s) "
                    f"at offset {truncated.offset}, forming an incomplete 188-byte packet"
                ),
                packet_index=truncated.packet_index,
                evidence={
                    "offset": truncated.offset,
                    "remaining_bytes": truncated.remaining_bytes,
                    "packet_index": truncated.packet_index,
                },
                confidence=0.99,
            )
        for tei in result.tei_packets:
            add_event(
                code=DiagnosticCode.TS_TEI,
                severity=Severity.ERROR,
                description=(
                    f"MPEG-TS packet at offset {tei['offset']} on PID {tei['pid']} has the "
                    "transport_error_indicator set"
                ),
                pid=tei["pid"],
                packet_index=tei.get("packet_index"),
                evidence=dict(tei),
                confidence=0.99,
            )
        if result.tei_packet_count > len(result.tei_packets):
            omitted_counts["TS_TEI"] = (
                omitted_counts.get("TS_TEI", 0)
                + (result.tei_packet_count - len(result.tei_packets))
            )
        for issue in result.continuity_issues:
            if issue.kind == "gap":
                code = DiagnosticCode.TS_CONTINUITY_GAP
                severity = Severity.WARNING
                description = (
                    f"Continuity counter gap on PID {issue.pid} at packet {issue.packet_index}: "
                    f"expected {issue.expected}, saw {issue.actual}; {issue.missing_packets} "
                    "payload packet(s) appear missing"
                )
            elif issue.kind == "duplicate":
                code = DiagnosticCode.TS_CONTINUITY_DUPLICATE
                severity = Severity.INFO if issue.duplicate_allowed else Severity.WARNING
                description = (
                    f"Duplicate continuity counter on PID {issue.pid} at packet {issue.packet_index}: "
                    f"{issue.detail}"
                )
            elif issue.kind == "repeat":
                code = DiagnosticCode.TS_CONTINUITY_REPEAT
                severity = Severity.WARNING
                description = (
                    f"Repeated continuity counter without an allowed duplicate on PID {issue.pid} "
                    f"at packet {issue.packet_index}: {issue.detail}"
                )
            else:
                code = DiagnosticCode.TS_DISCONTINUITY_INDICATOR
                severity = Severity.INFO
                description = (
                    f"Discontinuity indicator set on PID {issue.pid} at packet "
                    f"{issue.packet_index}; continuity tracking was reset and the jump is not "
                    "itself evidence of packet loss"
                )
            add_event(
                code=code,
                severity=severity,
                description=description,
                pid=issue.pid,
                packet_index=issue.packet_index,
                evidence={
                    "pid": issue.pid,
                    "kind": issue.kind,
                    "offset": issue.offset,
                    "packet_index": issue.packet_index,
                    "expected": issue.expected,
                    "actual": issue.actual,
                    "missing_packets": issue.missing_packets,
                    "duplicate_allowed": issue.duplicate_allowed,
                    "detail": issue.detail,
                    "previous_payload_hash": issue.previous_payload_hash,
                    "current_payload_hash": issue.current_payload_hash,
                },
                confidence=0.95,
            )
        for error in result.psi_errors:
            if error.kind == "crc_error":
                code = DiagnosticCode.TS_PSI_CRC_ERROR
                severity = Severity.WARNING
            elif error.kind == "pat_malformed" or (error.kind == "section_malformed" and error.pid == 0):
                code = DiagnosticCode.TS_PAT_MALFORMED
                severity = Severity.ERROR
            elif error.kind == "pmt_malformed" or error.kind == "section_malformed":
                code = DiagnosticCode.TS_PMT_MALFORMED
                severity = Severity.ERROR
            else:
                code = DiagnosticCode.TS_PSI_CRC_ERROR
                severity = Severity.WARNING
            add_event(
                code=code,
                severity=severity,
                description=(
                    f"PSI error on PID {error.pid} at packet {error.packet_index}: {error.detail}"
                ),
                pid=error.pid,
                packet_index=error.packet_index,
                evidence={
                    "kind": error.kind,
                    "pid": error.pid,
                    "offset": error.offset,
                    "packet_index": error.packet_index,
                    "table_id": error.table_id,
                    "detail": error.detail,
                },
                confidence=0.95,
            )
        if result.pat is None and result.packets_total > 0:
            add_event(
                code=DiagnosticCode.TS_PAT_MISSING,
                severity=Severity.WARNING,
                description=(
                    "No Program Association Table (PAT) was observed in the parsed MPEG-TS packets; "
                    "program/PMT mapping is unavailable"
                ),
                evidence={
                    "packets_total": result.packets_total,
                    "bytes_total": result.bytes_total,
                    "method": "PAT section search over parsed PID 0 packets",
                },
                confidence=0.8,
            )
        for malformed in result.pes_malformed:
            add_event(
                code=DiagnosticCode.TS_PES_MALFORMED,
                severity=Severity.WARNING,
                description=(
                    f"Malformed PES header on PID {malformed.pid} at packet "
                    f"{malformed.packet_index}: {malformed.detail}"
                ),
                pid=malformed.pid,
                packet_index=malformed.packet_index,
                evidence={
                    "pid": malformed.pid,
                    "offset": malformed.offset,
                    "packet_index": malformed.packet_index,
                    "detail": malformed.detail,
                },
                confidence=0.95,
            )
        if result.packets_total == 0:
            reason_empty = "No complete 188-byte MPEG-TS packets were parsed from the capture"
            for key in ("transport.sync", "transport.framing", "transport.continuity", "transport.psi", "transport.pes"):
                result_out.checks_not_analyzed[key] = reason_empty
        else:
            result_out.checks_completed.extend(
                [
                    "transport.sync",
                    "transport.framing",
                    "transport.continuity",
                    "transport.psi",
                    "transport.pes",
                ]
            )
        if scan.get("timed_out"):
            result_out.checks_not_analyzed["transport.full_coverage"] = (
                f"MPEG-TS scan stopped at {scan.get('max_scan_seconds')} s; later bytes were not analyzed"
            )
        if scan.get("byte_capped"):
            result_out.checks_not_analyzed["transport.full_coverage"] = (
                f"MPEG-TS scan stopped at max_bytes={scan.get('max_bytes')}; later bytes were not analyzed"
            )
        if result.issues_dropped:
            dropped_total = sum(int(v) for v in result.issues_dropped.values() if v)
            if dropped_total:
                result_out.checks_not_analyzed["transport.issue_list_complete"] = (
                    f"{dropped_total} raw issue(s) exceeded analyzer caps and were not retained; "
                    "summary counts remain available"
                )
        if omitted_counts:
            result_out.checks_not_analyzed["transport.event_list_truncated"] = (
                "Some raw observations were omitted from the event list per-code emission cap: "
                + ", ".join(f"{k}={v}" for k, v in sorted(omitted_counts.items()))
            )
        summary = result.to_summary_dict()
        summary["analyzed"] = True
        summary["scan"] = dict(scan)
        summary["emitted_events"] = dict(emitted_counts)
        summary["omitted_events"] = dict(omitted_counts)
        result_out.metrics = {
            "transport": summary,
            "packet_count": result.packets_total,
            "media_duration_seconds": result.media_duration_seconds,
            "duration_seconds": result.wall_duration_seconds or result.media_duration_seconds,
        }
        result_out.statistics = {
            "packets_total": result.packets_total,
            "sync_losses": len(result.sync_losses),
            "continuity_gaps": len([i for i in result.continuity_issues if i.kind == "gap"]),
            "continuity_missing_packets": sum(
                i.missing_packets for i in result.continuity_issues if i.kind == "gap"
            ),
        }
        return result_out
