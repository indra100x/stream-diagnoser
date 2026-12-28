from __future__ import annotations

import pytest

from core.analyzers.mpegts import analyze_ts_bytes
from core.comparison import (
    AlignmentResult,
    CaptureObservation,
    DecoderOutcome,
    align_ts_results,
    build_capture_manifest,
    compare_captures,
    single_vantage_guidance,
)
from core.models import DiagnosticCode, DiagnosticEvent, Severity
from core.models.capture_point import CapturePoint, CaptureRole, ClockSource
from core.models.finding import AlignmentQuality, ConfidenceBand, FaultDomain
from tests.comparison.test_alignment import _ts_bytes

DEFAULT_CHECKS = [
    "transport.continuity",
    "timestamps.pts",
    "audio.decoder_errors",
    "video.frame_gaps",
    "bitrate.window_changes",
]


def _event(code: DiagnosticCode, *, severity: Severity = Severity.WARNING, start: float | None = None,
           end: float | None = None, track: str = "audio:1") -> DiagnosticEvent:
    return DiagnosticEvent.create(
        session_id="session-cmp",
        code=code,
        severity=severity,
        description=f"Observed {code.value}",
        detector="test.detector",
        detector_version="1.0",
        track=track,
        start_time=start,
        end_time=end,
        evidence={"source": "test"},
    )


def _obs(
    capture_id: str,
    role: CaptureRole | str,
    codes: list[DiagnosticCode] | tuple[DiagnosticCode, ...] = (),
    *,
    checks: list[str] | None = None,
    trusted: bool | None = None,
    sha: str | None = "a" * 64,
    drops: dict | None = None,
    clock: str = "unknown",
    clock_offset: float | None = None,
    window: tuple[float, float] | None = None,
) -> CaptureObservation:
    events = [_event(code) for code in codes]
    return CaptureObservation(
        capture_id=capture_id,
        role=role,
        events=events,
        checks_completed=checks if checks is not None else list(DEFAULT_CHECKS),
        trusted=trusted,
        artifact_available=True,
        artifact_sha256=sha,
        capture_drops=dict(drops or {}),
        clock_source=clock,
        clock_offset_estimate=clock_offset,
        window_start=window[0] if window else None,
        window_end=window[1] if window else None,
        host_label=f"host-{capture_id}",
    )


def _alignment(
    a: CaptureObservation,
    b: CaptureObservation,
    *,
    quality: AlignmentQuality = AlignmentQuality.PACKET_ALIGNED,
    offset: float | None = 0.0,
    confidence: float = 0.9,
) -> AlignmentResult:
    return AlignmentResult(
        capture_a_id=a.capture_id,
        capture_b_id=b.capture_id,
        method="test_alignment",
        quality=quality,
        time_offset_s=offset,
        packet_offset=0,
        matched_anchors=24,
        compared_anchors=24,
        confidence=confidence,
        max_residual_s=0.0,
        reasons=[] if quality != AlignmentQuality.INCONCLUSIVE else ["test alignment failed"],
    )


def test_clean_source_and_clean_receiver_is_no_defect_observed():
    source = _obs("src", CaptureRole.SOURCE_REFERENCE, sha="s" * 64)
    receiver = _obs("rx", CaptureRole.RECEIVER_PRIMARY)
    alignment = _alignment(source, receiver, offset=12.5)
    result = compare_captures([source, receiver], alignment)
    assert result.status == "no_defect_observed"
    assert result.fault_domain == FaultDomain.INCONCLUSIVE
    assert result.hypothesis_code == "comparison.no_defect_observed"
    assert result.capture_points_used == ["src", "rx"]
    assert result.alignment_quality == AlignmentQuality.PACKET_ALIGNED
    assert result.confidence > 0.5
    assert any("CMP_CLOCKS_UNSYNCHRONIZED" in warning for warning in result.warnings)
    assert any("+12.500s offset" in warning for warning in result.warnings)
    assert "does not prove" not in result.hypothesis or "No analyzed defect" in result.hypothesis
    finding = result.to_finding("session-cmp")
    assert finding.hypothesis_code == result.hypothesis_code
    assert finding.fault_domain == result.fault_domain
    assert finding.supporting_evidence
    assert finding.alignment_quality == AlignmentQuality.PACKET_ALIGNED
    assert finding.confidence_band == result.confidence_band
    assert finding.confidence_band in (ConfidenceBand.MEDIUM, ConfidenceBand.HIGH)


def test_defect_present_at_source_and_receiver_localizes_source_or_upstream():
    source = _obs("src", CaptureRole.SOURCE_REFERENCE, [DiagnosticCode.TS_CONTINUITY_GAP])
    receiver = _obs("rx", CaptureRole.RECEIVER_PRIMARY, [DiagnosticCode.TS_CONTINUITY_GAP])
    alignment = _alignment(source, receiver)
    result = compare_captures([source, receiver], alignment)
    assert result.status == "localized"
    assert result.fault_domain == FaultDomain.SOURCE_OR_UPSTREAM
    assert result.hypothesis_code == "comparison.source_or_upstream_defect"
    assert result.capture_points_used == ["src", "rx"]
    assert len(result.supporting_event_ids) == 2
    assert set(result.supporting_event_ids) == {
        source.events[0].event_id, receiver.events[0].event_id
    }
    assert any("Shared defect family" in item and "transport" in item for item in result.supporting_evidence)
    assert any("source" in item.lower() for item in result.supporting_evidence)
    assert result.alignment_quality == AlignmentQuality.PACKET_ALIGNED
    assert result.confidence >= 0.6
    assert result.to_dict()["fault_domain"] == "source_or_upstream"


def test_defect_first_appearing_at_receiver_localizes_between_capture_points():
    source = _obs("src", CaptureRole.SOURCE_REFERENCE, sha="s" * 64)
    receiver = _obs(
        "rx", CaptureRole.RECEIVER_PRIMARY,
        [DiagnosticCode.MEDIA_AUDIO_GAP, DiagnosticCode.TS_PTS_GAP],
        clock="ntp_synchronized",
    )
    alignment = _alignment(source, receiver)
    result = compare_captures([source, receiver], alignment)
    assert result.status == "localized"
    assert result.fault_domain == FaultDomain.BETWEEN_CAPTURE_POINTS
    assert "between_capture_points_defect" in result.hypothesis_code
    assert result.supporting_event_ids == [e.event_id for e in receiver.events]
    assert any("audio" in item and "timestamps" in item for item in result.supporting_evidence)
    assert any("was clean for" in item for item in result.supporting_evidence)
    assert result.missing_evidence
    assert result.suggested_next_test and "second receiver" in result.suggested_next_test.lower()
    assert result.confidence >= 0.55


def test_receiver_defect_without_matching_source_check_is_not_called_path_fault():
    source = _obs("src", CaptureRole.SOURCE_REFERENCE, checks=["timestamps.pts"])
    receiver = _obs("rx", CaptureRole.RECEIVER_PRIMARY, [DiagnosticCode.TS_CONTINUITY_GAP])
    result = compare_captures([source, receiver], _alignment(source, receiver))
    assert result.inconclusive is True
    assert result.fault_domain == FaultDomain.INCONCLUSIVE
    assert result.hypothesis_code == "comparison.source_check_missing"
    assert any("transport" in item for item in result.missing_evidence)
    assert "Missing checks" not in " ".join(result.supporting_evidence) or result.missing_evidence


def test_source_defect_not_observed_at_receiver_is_contradictory_and_inconclusive():
    source = _obs("src", CaptureRole.SOURCE_REFERENCE, [DiagnosticCode.TS_CONTINUITY_GAP])
    receiver = _obs("rx", CaptureRole.RECEIVER_PRIMARY)
    result = compare_captures([source, receiver], _alignment(source, receiver))
    assert result.inconclusive is True
    assert result.hypothesis_code == "comparison.source_defect_not_observed_downstream"
    assert result.contradicting_evidence
    assert result.supporting_event_ids == [source.events[0].event_id]


def test_shared_defect_from_untrusted_source_does_not_localize_source():
    source = _obs(
        "src", CaptureRole.SOURCE_REFERENCE, [DiagnosticCode.TS_CONTINUITY_GAP],
        sha=None, trusted=False,
    )
    receiver = _obs("rx", CaptureRole.RECEIVER_PRIMARY, [DiagnosticCode.TS_CONTINUITY_GAP])
    result = compare_captures([source, receiver], _alignment(source, receiver))
    assert result.inconclusive is True
    assert result.hypothesis_code == "comparison.untrusted_source_capture"
    assert any("trust" in item.lower() for item in result.supporting_evidence)
    # Capture drops make a source capture untrustworthy even if no explicit trust flag is given.
    dropped = _obs(
        "src", CaptureRole.SOURCE_REFERENCE, [DiagnosticCode.TS_CONTINUITY_GAP],
        drops={"packets_dropped": 4},
    )
    result2 = compare_captures([dropped, receiver], _alignment(dropped, receiver))
    assert result2.inconclusive is True
    assert result2.hypothesis_code == "comparison.untrusted_source_capture"
    assert any("drop" in item.lower() for item in result2.supporting_evidence)


def test_receiver_capture_drops_prevent_blaming_delivery_path():
    source = _obs("src", CaptureRole.SOURCE_REFERENCE, sha="s" * 64)
    receiver = _obs(
        "rx", CaptureRole.RECEIVER_PRIMARY, [DiagnosticCode.TS_CONTINUITY_GAP],
        drops={"capture_dropped_packets": 2},
    )
    result = compare_captures([source, receiver], _alignment(source, receiver))
    assert result.inconclusive is True
    assert result.hypothesis_code == "comparison.receiver_capture_drops"
    assert any("drop" in item.lower() for item in result.supporting_evidence)
    # Artifact-hash keys in drop metadata are not capture drops.
    source_with_hash_drop = _obs(
        "src", CaptureRole.SOURCE_REFERENCE, sha="s" * 64,
        drops={"artifact_hash_mismatches": 1},
    )
    clean_receiver = _obs("rx", CaptureRole.RECEIVER_PRIMARY)
    clean = compare_captures([source_with_hash_drop, clean_receiver], _alignment(source_with_hash_drop, clean_receiver))
    assert clean.status == "no_defect_observed"


def test_one_receiver_path_failing_is_path_specific_without_source():
    failing = _obs("rx1", CaptureRole.RECEIVER_PRIMARY, [DiagnosticCode.MEDIA_AUDIO_GAP])
    clean = _obs("rx2", CaptureRole.RECEIVER_SECONDARY)
    alignment = _alignment(failing, clean)
    result = compare_captures([failing, clean], alignment)
    assert result.status == "localized"
    assert result.fault_domain == FaultDomain.BETWEEN_CAPTURE_POINTS
    assert result.hypothesis_code == "comparison.path_specific_defect"
    assert result.capture_points_used == ["rx1", "rx2"]
    assert result.supporting_event_ids == [failing.events[0].event_id]
    assert any("rx2 was clean" in item for item in result.supporting_evidence)
    assert result.missing_evidence and "source-side" in result.missing_evidence[0].lower()


def test_both_receivers_same_defect_stays_inconclusive_without_source():
    rx1 = _obs("rx1", CaptureRole.RECEIVER_PRIMARY, [DiagnosticCode.TS_CONTINUITY_GAP])
    rx2 = _obs("rx2", CaptureRole.RECEIVER_SECONDARY, [DiagnosticCode.TS_CONTINUITY_GAP])
    result = compare_captures([rx1, rx2], _alignment(rx1, rx2))
    assert result.inconclusive is True
    assert result.hypothesis_code == "comparison.two_receivers_inconclusive"
    assert "shared path" in result.hypothesis or "source" in result.hypothesis.lower()
    assert result.missing_evidence and any("source" in item for item in result.missing_evidence)


def test_decoder_specific_failure_on_clean_input_localizes_decoder_or_player():
    input_obs = _obs("file", CaptureRole.LOCAL_FILE_REFERENCE, sha="f" * 64)
    outcomes = [
        DecoderOutcome("ffmpeg", True, version="8.0"),
        DecoderOutcome("independent-pyav", False, errors=["unsupported profile 4:4:4"]),
    ]
    result = compare_captures([input_obs], decoder_outcomes=outcomes)
    assert result.status == "localized"
    assert result.fault_domain == FaultDomain.DECODER_OR_PLAYER
    assert result.hypothesis_code == "comparison.decoder_or_player_compatibility"
    assert result.capture_points_used == ["file"]
    assert any("independent-pyav failed" in item for item in result.supporting_evidence)
    assert any("ffmpeg succeeded" in item for item in result.supporting_evidence)
    assert result.confidence >= 0.75
    assert result.missing_evidence


def test_decoder_comparison_requires_clean_baseline_and_a_success():
    input_obs = _obs("file", CaptureRole.LOCAL_FILE_REFERENCE)
    both_fail = [
        DecoderOutcome("ffmpeg", False, errors=["decode error"]),
        DecoderOutcome("pyav", False, errors=["decode error"]),
    ]
    result = compare_captures([input_obs], decoder_outcomes=both_fail)
    assert result.inconclusive is True
    assert result.hypothesis_code == "comparison.decoder_all_failed"
    assert result.missing_evidence
    no_checks = _obs("file", CaptureRole.LOCAL_FILE_REFERENCE, checks=[])
    mismatch = [DecoderOutcome("ffmpeg", True), DecoderOutcome("pyav", False, errors=["fail"])]
    missing = compare_captures([no_checks], decoder_outcomes=mismatch)
    assert missing.inconclusive is True
    assert missing.hypothesis_code == "comparison.decoder_comparison_missing_baseline"
    assert missing.missing_evidence


def test_single_receiver_defect_is_inconclusive_and_offers_next_tests():
    receiver = _obs("rx", CaptureRole.RECEIVER_PRIMARY, [DiagnosticCode.TS_CONTINUITY_GAP])
    result = compare_captures([receiver])
    assert result.status == "comparison_inconclusive"
    assert result.fault_domain == FaultDomain.INCONCLUSIVE
    assert result.hypothesis_code == "comparison.single_vantage_inconclusive"
    assert "without a source-side capture" in result.hypothesis
    joined = " ".join(result.missing_evidence)
    assert "source-side" in joined and "second" in joined and "decoder" in joined
    assert "manifest" in (result.suggested_next_test or "")
    assert result.capture_points_used == ["rx"]


def test_single_trusted_source_defect_localizes_source_with_missing_downstream():
    source = _obs("src", CaptureRole.SOURCE_REFERENCE, [DiagnosticCode.TS_CONTINUITY_GAP], sha="s" * 64)
    result = compare_captures([source])
    assert result.fault_domain == FaultDomain.SOURCE_OR_UPSTREAM
    assert result.hypothesis_code == "comparison.source_side_defect"
    assert result.confidence < 0.75
    assert result.missing_evidence and "downstream" in result.missing_evidence[0]
    assert result.supporting_event_ids == [source.events[0].event_id]


def test_clock_offset_compensation_and_interval_overlap():
    # Source PTS 1..3.2; receiver PTS 101..103.2; capture windows match media clocks.
    source_ts = analyze_ts_bytes(_ts_bytes(pts_start_s=1.0, payload_seed=1))
    receiver_ts = analyze_ts_bytes(_ts_bytes(pts_start_s=101.0, payload_seed=2, video_pid=0x180, audio_pid=0x181))
    alignment = align_ts_results(source_ts, receiver_ts, capture_a_id="src", capture_b_id="rx")
    assert alignment.conclusive is True
    assert alignment.time_offset_s == pytest.approx(100.0, abs=1e-3)
    source = _obs(
        "src", CaptureRole.SOURCE_REFERENCE, [DiagnosticCode.TS_CONTINUITY_GAP],
        window=(1.0, 3.4), clock="unknown", clock_offset=0.0,
    )
    receiver = _obs(
        "rx", CaptureRole.RECEIVER_PRIMARY, [DiagnosticCode.TS_CONTINUITY_GAP],
        window=(101.0, 103.4), clock="ntp_synchronized",
    )
    result = compare_captures([source, receiver], alignment)
    assert result.status == "localized"
    assert result.fault_domain == FaultDomain.SOURCE_OR_UPSTREAM
    assert any("CMP_CLOCKS_UNSYNCHRONIZED" in warning for warning in result.warnings)
    assert any("+100.000s offset" in warning for warning in result.warnings)

    non_overlap = _obs("rx", CaptureRole.RECEIVER_PRIMARY, [DiagnosticCode.TS_CONTINUITY_GAP], window=(500.0, 503.0))
    blocked = compare_captures([source, non_overlap], alignment)
    assert blocked.inconclusive is True
    assert blocked.code == DiagnosticCode.CMP_INTERVALS_NOT_OVERLAPPING
    assert blocked.hypothesis_code == "comparison.intervals_not_overlapping"


def test_inconclusive_alignment_prevents_definitive_comparison():
    source = _obs("src", CaptureRole.SOURCE_REFERENCE, [DiagnosticCode.TS_CONTINUITY_GAP], sha="s" * 64)
    receiver = _obs("rx", CaptureRole.RECEIVER_PRIMARY, [DiagnosticCode.TS_CONTINUITY_GAP])
    bad = _alignment(source, receiver, quality=AlignmentQuality.INCONCLUSIVE, offset=None, confidence=0.0)
    result = compare_captures([source, receiver], bad)
    assert result.inconclusive is True
    assert result.code == DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE
    assert result.hypothesis_code == "comparison.alignment_inconclusive"
    assert "remuxing" in result.hypothesis.lower()
    assert result.confidence == 0.0
    missing = compare_captures([source, receiver], None)
    assert missing.inconclusive is True and missing.code == DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE
    assert "No conclusive alignment" in missing.supporting_evidence[0]

    # Real remuxed/transcoded captures with incompatible payloads and timestamps.
    a = analyze_ts_bytes(_ts_bytes(pts_start_s=1.0, payload_seed=1))
    b = analyze_ts_bytes(_ts_bytes(pts_start_s=20.0, payload_seed=9, step_s=0.37, video_pid=0x180, audio_pid=0x181))
    remux_alignment = align_ts_results(a, b, capture_a_id="src", capture_b_id="rx")
    assert remux_alignment.quality == AlignmentQuality.INCONCLUSIVE
    real = compare_captures([source, receiver], remux_alignment)
    assert real.inconclusive is True
    assert real.code == DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE
    assert any("payload" in reason.lower() or "timestamp" in reason.lower() for reason in remux_alignment.reasons)


def test_capture_manifest_redacts_metadata_and_requests_source_reference(tmp_path):
    path = tmp_path / "receiver.ts"
    path.write_bytes(b"x" * 10)
    receiver = CapturePoint(
        session_id="manifest-session",
        role=CaptureRole.RECEIVER_PRIMARY,
        capture_method="http",
        source_identifier="https://user:secret@example.com/live/master.m3u8?token=abc123",
        artifact_path=str(path),
        artifact_sha256="a" * 64,
        byte_count=10,
        packet_count=1,
        protocol="hls",
        stream_metadata={"upstream_url": "rtsp://admin:pw@10.0.0.5/stream?secret=xyz"},
        notes="operator token=abc123",
        start_time=10.0,
        end_time=20.0,
        clock_source=ClockSource.SYSTEM_WALL,
        host_label="receiver-host",
    )
    manifest = build_capture_manifest([receiver], session_id="manifest-session")
    assert manifest["schema_version"] == "1.0"
    assert manifest["session_id"] == "manifest-session"
    capture = manifest["captures"][0]
    assert capture["role"] == "receiver_primary"
    assert capture["artifact_filename"] == "receiver.ts"
    assert "artifact_path" not in capture
    assert capture["artifact_sha256"] == "a" * 64
    text = str(manifest)
    for secret in ("abc123", "admin:pw", "user:secret", "?secret=xyz", "token=abc123"):
        assert secret not in text
    assert "REDACTED" in capture["source_identifier"]
    assert manifest["timing_warnings"]
    assert any("system wall" in warning for warning in manifest["timing_warnings"])
    request = manifest["source_reference_request"]
    assert request is not None
    assert request["requested_role"] == "source_reference"
    assert request["requested_time_window"] == {"start_time": 10.0, "end_time": 20.0}
    assert "cannot automatically capture" in " ".join(request["limitations"]).lower()

    guidance = single_vantage_guidance([receiver])
    assert "source-vs-network certainty is not possible" in guidance["limitation"]
    actions = [option["action"] for option in guidance["options"]]
    assert actions == [
        "second_receiver_or_path_comparison",
        "independent_decoder_comparison",
        "request_source_reference_capture",
    ]
    assert guidance["manifest"]["source_reference_request"] is not None


def test_manifest_with_source_does_not_request_source_and_warns_on_non_overlap():
    source = CapturePoint(
        session_id="s", role=CaptureRole.SOURCE_REFERENCE, artifact_path="/origin/capture.ts",
        artifact_sha256="b" * 64, byte_count=10, start_time=0.0, end_time=5.0,
        clock_source=ClockSource.NTP_SYNCHRONIZED,
    )
    receiver = CapturePoint(
        session_id="s", role=CaptureRole.RECEIVER_PRIMARY, artifact_path="/rx/capture.ts",
        artifact_sha256="c" * 64, byte_count=10, start_time=50.0, end_time=55.0,
        clock_source=ClockSource.SYSTEM_WALL,
    )
    manifest = build_capture_manifest([source, receiver])
    assert manifest["source_reference_request"] is None
    assert any("do not overlap" in warning for warning in manifest["timing_warnings"])
    assert any("clocks differ" in warning for warning in manifest["timing_warnings"])
    assert manifest["captures"][0]["artifact_filename"] == "capture.ts"
    assert "artifact_path" not in manifest["captures"][0]
    assert single_vantage_guidance([source])["options"][-1]["action"] != "request_source_reference_capture"
    with pytest.raises(ValueError):
        build_capture_manifest([])
