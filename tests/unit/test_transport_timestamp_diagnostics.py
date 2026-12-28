from __future__ import annotations

from pathlib import Path

import pytest

from core.analyzers.mpegts.timestamps import PTS_MAX
from core.diagnostics.base import CaptureArtifact, DiagnosticContext
from core.diagnostics.timestamps import TimestampDiagnosticsModule
from core.diagnostics.transport import (
    TransportDiagnosticsModule,
    get_ts_analysis,
    transport_timing,
)
from core.models.codes import DiagnosticCode
from core.models.diagnostic_event import EventNature, Severity
from core.utils.subprocess import CancellationToken, CancelledError
from tests.fixtures.ts_builder import TSBuilder, build_pat_section


def _write_context(tmp_path: Path, data: bytes, *, name: str = "capture.ts", config=None, hint=None, preserving=True):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return DiagnosticContext(
        session_id="ts-diag-session",
        config=config or {},
        artifacts=[
            CaptureArtifact(
                capture_id="cap-1",
                role="receiver_primary",
                path=path,
                byte_count=len(data),
                is_packet_preserving=preserving,
                container_hint=hint,
            )
        ],
    )


def _av_streams(tmp_path: Path, video_pts: list[int], audio_pts: list[int] | None = None):
    builder = TSBuilder()
    builder.add_program_tables({1: 0x1000}, {1: (0x100, [(0x1B, 0x100), (0x0F, 0x101)])})
    for pts in video_pts:
        builder.add_pes(0x100, 0xE0, pts=pts)
    for pts in audio_pts or []:
        builder.add_pes(0x101, 0xC0, pts=pts)
    return _write_context(tmp_path, bytes(builder.out))


def _codes(events):
    return [event.code for event in events]


def test_transport_and_timestamp_modules_share_cached_analysis_and_complete_checks(tmp_path):
    context = _av_streams(tmp_path, [90000, 126000, 162000], [90000, 126000, 162000])
    context.config = {
        "transport": {
            "timestamps": {
                "pts_gap_seconds": 1.5,
                "av_offset_tolerance_seconds": 5.0,
            }
        }
    }
    transport_module = TransportDiagnosticsModule()
    timestamp_module = TimestampDiagnosticsModule()
    transport_result = transport_module.analyze(context)
    assert transport_module.name == "media.transport"
    assert "transport.sync" in transport_result.checks_completed
    assert "transport.framing" in transport_result.checks_completed
    assert "transport.continuity" in transport_result.checks_completed
    assert "transport.psi" in transport_result.checks_completed
    assert "transport.pes" in transport_result.checks_completed
    assert transport_result.metrics["packet_count"] == 14
    assert transport_result.metrics["transport"]["analyzed"] is True
    assert transport_result.metrics["transport"]["scan"]["bytes_read"] == context.artifacts[0].byte_count
    assert "_ts_analysis_result" in context.metadata
    cached = context.metadata["_ts_analysis_result"]

    timestamp_result = timestamp_module.analyze(context)
    assert timestamp_module.name == "media.timestamps"
    assert context.metadata["_ts_analysis_result"] is cached
    assert "timestamps.pts" in timestamp_result.checks_completed
    assert "timestamps.av_sync" in timestamp_result.checks_completed
    assert "timestamps.pcr" in timestamp_result.checks_not_analyzed
    assert "No PCR samples" in timestamp_result.checks_not_analyzed["timestamps.pcr"]
    assert not timestamp_result.events
    assert not transport_result.events
    result, reason, scan = get_ts_analysis(context)
    assert result is cached and reason is None and scan["timed_out"] is False


def test_transport_event_mapping_includes_offsets_counters_and_approximate_times(tmp_path):
    builder = TSBuilder()
    builder.add_program_tables({1: 0x1000}, {1: (0x100, [(0x1B, 0x100)])})
    builder.add_pes(0x100, 0xE0, pts=90000)
    builder.raw_packet(0x100, b"continuity-gap", pusi=False, cc=7)
    builder.raw_packet(0x100, b"tei-packet", pusi=False, tei=True)
    builder.raw_packet(0x100, b"malformed-pes", pusi=True)
    data = bytes(builder.out) + b"truncated-tail"
    context = _write_context(tmp_path, data)
    result = TransportDiagnosticsModule().analyze(context)
    codes = _codes(result.events)
    assert DiagnosticCode.TS_CONTINUITY_GAP in codes
    assert DiagnosticCode.TS_TEI in codes
    assert DiagnosticCode.TS_PES_MALFORMED in codes
    assert DiagnosticCode.TS_TRUNCATED_PACKET in codes
    for event in result.events:
        assert event.nature == EventNature.OBSERVATION
        assert event.detector == "diagnostics.transport"
        assert event.detector_version == "1.0.0"
        assert event.evidence["method"]
    gap = next(e for e in result.events if e.code == DiagnosticCode.TS_CONTINUITY_GAP)
    assert gap.evidence["pid"] == 256
    assert gap.evidence["missing_packets"] > 0
    assert gap.evidence["expected"] != gap.evidence["actual"]
    assert gap.start_time is not None and gap.end_time is not None
    assert gap.evidence.get("time_derivation")
    assert "approximate media time" in gap.evidence["time_derivation"]
    truncated = next(e for e in result.events if e.code == DiagnosticCode.TS_TRUNCATED_PACKET)
    assert truncated.evidence["remaining_bytes"] == 14
    tei = next(e for e in result.events if e.code == DiagnosticCode.TS_TEI)
    assert tei.pid == 256 and tei.severity == Severity.ERROR
    malformed = next(e for e in result.events if e.code == DiagnosticCode.TS_PES_MALFORMED)
    assert malformed.pid == 256 and "PES start code" in malformed.evidence["detail"]


def test_transport_psi_errors_missing_pat_and_sync_loss_are_separate_events(tmp_path):
    builder = TSBuilder()
    builder.add_section(0, build_pat_section({1: 0x1000})[:-1] + b"\x00")
    context = _write_context(tmp_path, bytes(builder.out))
    result = TransportDiagnosticsModule().analyze(context)
    codes = _codes(result.events)
    assert DiagnosticCode.TS_PSI_CRC_ERROR in codes
    assert DiagnosticCode.TS_PAT_MISSING in codes
    crc = next(e for e in result.events if e.code == DiagnosticCode.TS_PSI_CRC_ERROR)
    assert crc.pid == 0 and crc.evidence["kind"] == "crc_error"
    missing = next(e for e in result.events if e.code == DiagnosticCode.TS_PAT_MISSING)
    assert missing.evidence["packets_total"] >= 1

    builder2 = TSBuilder()
    builder2.add_program_tables({1: 0x1000}, {1: (0x100, [(0x1B, 0x100)])})
    builder2.raw_packet(0x100, b"good-a", pusi=False)
    builder2.raw_packet(0x100, b"bad-sync", pusi=False, sync=0x00)
    builder2.raw_packet(0x100, b"good-b", pusi=False)
    result2 = TransportDiagnosticsModule().analyze(
        _write_context(tmp_path, bytes(builder2.out), name="sync.ts")
    )
    sync_events = [e for e in result2.events if e.code == DiagnosticCode.TS_SYNC_LOSS]
    assert len(sync_events) == 1
    assert sync_events[0].evidence["skipped_bytes"] == 188
    assert sync_events[0].severity == Severity.ERROR


def test_unavailable_or_non_ts_sources_are_not_claimed_as_passed(tmp_path):
    for context, expected_fragment in (
        (DiagnosticContext(session_id="empty"), "No capture artifact"),
        (
            _write_context(tmp_path, b"x" * 188, preserving=False),
            "not preserved as raw packets",
        ),
        (
            _write_context(tmp_path, b"x" * 188, name="not-ts.mp4"),
            "not MPEG-TS",
        ),
        (
            _write_context(tmp_path, b"x" * 188, name="missing.ts"),
            "file is missing",
        ),
    ):
        if context.artifacts and "missing.ts" in context.artifacts[0].path.name:
            context.artifacts[0].path.unlink()
        transport_result = TransportDiagnosticsModule().analyze(context)
        timestamp_result = TimestampDiagnosticsModule().analyze(context)
        assert transport_result.events == [] and timestamp_result.events == []
        assert "transport.sync" in transport_result.checks_not_analyzed
        assert "timestamps.pts" in timestamp_result.checks_not_analyzed
        assert expected_fragment in transport_result.checks_not_analyzed["transport.sync"]
        assert transport_result.metrics["transport"]["analyzed"] is False
        assert timestamp_result.metrics["timestamps"]["analyzed"] is False


def test_byte_cap_marks_partial_coverage_and_event_cap_truncates_list(tmp_path):
    builder = TSBuilder()
    builder.add_program_tables({1: 0x1000}, {1: (0x100, [(0x1B, 0x100)])})
    for index in range(6):
        builder.raw_packet(0x100, f"gap-{index}".encode(), pusi=False, cc=(index * 2) & 0x0F)
    context = _write_context(
        tmp_path,
        bytes(builder.out),
        config={"transport": {"max_events_per_code": 1, "max_bytes": 188 * 5}},
    )
    transport_result = TransportDiagnosticsModule().analyze(context)
    assert "transport.full_coverage" in transport_result.checks_not_analyzed
    assert "max_bytes" in transport_result.checks_not_analyzed["transport.full_coverage"]
    gap_events = [
        e for e in transport_result.events if e.code == DiagnosticCode.TS_CONTINUITY_GAP
    ]
    assert len(gap_events) == 1
    assert transport_result.metrics["transport"]["omitted_events"].get("TS_CONTINUITY_GAP", 0) >= 1
    assert "transport.event_list_truncated" in transport_result.checks_not_analyzed
    timestamp_result = TimestampDiagnosticsModule().analyze(context)
    assert "timestamps.full_coverage" in timestamp_result.checks_not_analyzed


def test_timestamp_event_mapping_gap_backward_wrap_dts_pcr_av_offset(tmp_path):
    gap = TimestampDiagnosticsModule().analyze(_av_streams(tmp_path, [90000, 270000]))
    gap_event = next(e for e in gap.events if e.code == DiagnosticCode.TS_PTS_GAP)
    assert gap_event.nature == EventNature.OBSERVATION
    assert gap_event.detector == "diagnostics.timestamps"
    assert gap_event.evidence["kind"] == "pts_gap"
    assert gap_event.evidence["delta_seconds"] == pytest.approx(2.0)
    assert gap_event.start_time == pytest.approx(1.0)
    assert gap_event.end_time == pytest.approx(3.0)
    assert gap_event.evidence["thresholds"]["pts_gap_seconds"] == 0.5
    assert "caveat" in gap_event.evidence

    backward = TimestampDiagnosticsModule().analyze(
        _av_streams(tmp_path / "b", [90000, 45000])
    )
    back_event = next(e for e in backward.events if e.code == DiagnosticCode.TS_PTS_BACKWARD)
    assert back_event.severity == Severity.ERROR
    assert back_event.evidence["delta_seconds"] < 0

    wrap = TimestampDiagnosticsModule().analyze(
        _av_streams(tmp_path / "w", [PTS_MAX - 45000, 45000])
    )
    wrap_event = next(e for e in wrap.events if e.code == DiagnosticCode.TS_PTS_WRAP)
    assert wrap_event.severity == Severity.INFO
    assert "not itself packet loss" in wrap_event.description

    av = TimestampDiagnosticsModule().analyze(
        _av_streams(tmp_path / "av", [90000], [270000])
    )
    av_event = next(e for e in av.events if e.code == DiagnosticCode.TS_AV_OFFSET)
    assert av_event.confidence == 0.9
    assert av_event.evidence["delta_seconds"] == pytest.approx(2.0)
    assert "Audio PTS - video PTS" in av_event.description

    # DTS after PTS on a video PID.
    builder = TSBuilder()
    builder.add_program_tables({1: 0x1000}, {1: (0x100, [(0x1B, 0x100)])})
    builder.add_pes(0x100, 0xE0, pts=90000, dts=90000 + 90_000)
    dts = TimestampDiagnosticsModule().analyze(
        _write_context(tmp_path, bytes(builder.out), name="dts.ts")
    )
    dts_event = next(e for e in dts.events if e.code == DiagnosticCode.TS_DTS_AFTER_PTS)
    assert dts_event.evidence["kind"] == "dts_after_pts"

    # PCR gap without media PTS samples.
    pcr_builder = TSBuilder()
    pcr_builder.add_program_tables({1: 0x1000}, {1: (0x200, [])})
    pcr_builder.raw_packet(0x200, adaptation_only=True, pcr_raw=27_000_000)
    pcr_builder.raw_packet(0x200, adaptation_only=True, pcr_raw=108_000_000)
    pcr = TimestampDiagnosticsModule().analyze(
        _write_context(tmp_path, bytes(pcr_builder.out), name="pcr.ts")
    )
    pcr_event = next(e for e in pcr.events if e.code == DiagnosticCode.TS_PCR_GAP)
    assert pcr_event.evidence["pcr_delta_seconds"] == pytest.approx(3.0)
    assert "timestamps.pcr" in pcr.checks_completed


def test_transport_timing_helper_and_cancellation(tmp_path):
    context = _av_streams(tmp_path, [90000, 126000])
    result, reason, scan = get_ts_analysis(context)
    assert result is not None and reason is None and scan["bytes_read"] > 0
    start, end, note = transport_timing(result, 0x100, 0)
    assert start is not None and end is not None and note
    assert start == pytest.approx(1.0)
    assert transport_timing(result, 0x100, None) == (None, None, None)
    assert transport_timing(result, 0x100, 999999) == (None, None, None)

    cancel_context = _av_streams(tmp_path / "cancel", [90000])
    token = CancellationToken()
    token.cancel()
    cancel_context.cancel = token
    with pytest.raises(CancelledError):
        TransportDiagnosticsModule().analyze(cancel_context)
