from __future__ import annotations

from core.analysis import (
    RULES,
    RootCauseEngine,
    analyze_root_cause,
    correlate_events,
)
from core.comparison import DecoderOutcome
from core.diagnostics.base import DiagnosticContext, DiagnosticModule, ModuleResult
from core.engine import EventBus, Orchestrator, SessionManager
from core.models import (
    CapturePoint,
    CaptureRole,
    DiagnosticCode,
    DiagnosticEvent,
    FaultDomain,
    Finding,
    Severity,
)

BASE_CHECKS = [
    "transport.continuity",
    "timestamps.pts",
    "transport.video",
    "timestamps.video",
]


def _event(
    code: DiagnosticCode,
    *,
    track: str = "audio:1",
    pid: int | None = None,
    start: float | None = None,
    end: float | None = None,
    severity: Severity = Severity.WARNING,
    description: str | None = None,
) -> DiagnosticEvent:
    return DiagnosticEvent.create(
        session_id="session-root",
        code=code,
        severity=severity,
        description=description or f"Observed {code.value} on {track}",
        detector="test.rule",
        detector_version="1.0",
        track=track,
        pid=pid,
        start_time=start,
        end_time=end,
        evidence={"source": "test"},
    )


def _source(session_id: str = "session-root") -> CapturePoint:
    return CapturePoint(
        session_id=session_id,
        role=CaptureRole.SOURCE_REFERENCE,
        capture_id="src-capture",
        host_label="origin-encoder",
        capture_method="operator_supplied_file",
        source_identifier="local:source.ts",
    )


def test_rules_catalog_is_deterministic_and_metadata_is_complete():
    assert RULES
    assert [rule.rule_id for rule in RULES] == [
        "audio_transport_corruption",
        "video_transport_corruption",
        "multi_track_transport_corruption",
        "timestamp_discontinuity_not_loss",
        "decoder_or_player_compatibility",
        "decoder_error_unlocalized",
        "audio_silence_without_correlated_damage",
        "bitrate_change_competing_causes",
    ]
    assert all(rule.hypothesis_code.startswith("hypothesis.") for rule in RULES)
    assert all(rule.description and rule.version for rule in RULES)
    engine = RootCauseEngine()
    assert engine.rules == RULES
    assert engine.version == "1.0.0"


def test_correlation_groups_overlapping_transport_timestamp_and_decoder_events():
    transport = _event(DiagnosticCode.TS_CONTINUITY_GAP, pid=257, start=9.0, end=10.0)
    timestamp = _event(DiagnosticCode.TS_PTS_GAP, pid=257, start=9.4, end=10.4)
    decoder = _event(DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR, start=9.6, end=10.2, severity=Severity.ERROR)
    unrelated = _event(DiagnosticCode.TS_CONTINUITY_GAP, pid=256, track="video:0", start=50.0, end=51.0)

    groups = correlate_events([transport, timestamp, decoder, unrelated])
    assert len(groups) == 1
    group = groups[0]
    assert group.kind == "audio_transport_corruption"
    assert set(group.event_ids) == {transport.event_id, timestamp.event_id, decoder.event_id}
    assert set(group.families) == {"transport", "timestamp", "decoder"}
    assert group.pids == (257,)
    assert group.tracks == ("audio:1",)
    assert group.start_time == 9.0 and group.end_time == 10.4
    assert "correlation.audio_transport_corruption." in group.group_id
    assert group.to_dict()["event_ids"] == list(group.event_ids)
    assert unrelated.event_id not in group.event_ids

    assert correlate_events([transport, unrelated]) == []
    far_timestamp = _event(DiagnosticCode.TS_PTS_GAP, pid=257, start=20.0, end=21.0)
    assert correlate_events([transport, far_timestamp]) == []


def test_correlation_attaches_untimed_decoder_error_only_by_matching_track():
    transport = _event(DiagnosticCode.TS_CONTINUITY_GAP, pid=257, start=9.0, end=10.0)
    timestamp = _event(DiagnosticCode.TS_PTS_GAP, pid=257, start=9.4, end=10.4)
    untimed_audio = _event(DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR, severity=Severity.ERROR)
    untimed_video = _event(
        DiagnosticCode.MEDIA_VIDEO_DECODE_ERROR, track="video:0", severity=Severity.ERROR
    )
    groups = correlate_events([transport, timestamp, untimed_audio, untimed_video])
    assert len(groups) == 1
    assert untimed_audio.event_id in groups[0].event_ids
    assert untimed_video.event_id not in groups[0].event_ids
    assert groups[0].evidence["untimed_decoder_evidence"] is True


def test_audio_transport_corruption_rule_links_all_supporting_events_and_limitations():
    transport = _event(DiagnosticCode.TS_CONTINUITY_GAP, pid=257, start=9.0, end=10.0)
    pts_gap = _event(DiagnosticCode.TS_PTS_GAP, pid=257, start=9.4, end=10.4)
    decoder = _event(DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR, start=9.6, end=10.2, severity=Severity.ERROR)
    findings = analyze_root_cause(
        "session-root",
        [transport, pts_gap, decoder],
        checks_completed=BASE_CHECKS,
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.hypothesis_code == "hypothesis.audio_transport_corruption"
    assert finding.fault_domain == FaultDomain.INCONCLUSIVE
    assert set(finding.supporting_event_ids) == {
        transport.event_id,
        pts_gap.event_id,
        decoder.event_id,
    }
    assert finding.confidence >= 0.75
    assert finding.confidence_band.value == "high"
    assert "Audio transport corruption is a likely contributor" in finding.hypothesis
    assert "decoder interruption" in finding.hypothesis
    assert "Video PID transport/timestamp checks completed" in finding.hypothesis
    assert "No source-side reference capture is available" in finding.hypothesis
    evidence_text = " ".join(finding.supporting_evidence)
    assert "Matched interval: 9.000-10.400 s" in evidence_text
    assert "Decoder interruption evidence" in evidence_text
    assert "Source-side reference capture: not supplied" in evidence_text
    assert any("source-side reference capture" in item for item in finding.missing_evidence)
    assert finding.suggested_next_test and "latest" not in finding.suggested_next_test
    assert "diagnosis.correlation" in finding.related_concepts
    assert finding.detector == "analysis.root_cause"


def test_audio_transport_rule_without_decoder_or_video_coverage_lowers_confidence_and_lists_gaps():
    transport = _event(DiagnosticCode.TS_CONTINUITY_GAP, pid=257, start=9.0, end=10.0)
    pts_gap = _event(DiagnosticCode.TS_PTS_GAP, pid=257, start=9.4, end=10.4)
    findings = analyze_root_cause(
        "session-root",
        [transport, pts_gap],
        checks_completed=["transport.continuity[stream 1]", "timestamps.pts[stream 1]"],
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.hypothesis_code == "hypothesis.audio_transport_corruption"
    assert finding.confidence_band.value == "medium"
    assert "decoder confirmation was not available" in finding.hypothesis
    assert "Video PID continuity coverage was not confirmed" in finding.hypothesis
    assert any("independent decoder/player" in item for item in finding.missing_evidence)
    assert any("completed video PID transport/timestamp checks" in item for item in finding.missing_evidence)


def test_overlapping_video_defect_switches_to_multi_track_and_does_not_claim_video_continuous():
    audio_transport = _event(DiagnosticCode.TS_CONTINUITY_GAP, pid=257, start=9.0, end=10.0)
    audio_pts = _event(DiagnosticCode.TS_PTS_GAP, pid=257, start=9.4, end=10.4)
    video_gap = _event(
        DiagnosticCode.TS_CONTINUITY_GAP,
        track="video:0",
        pid=256,
        start=9.2,
        end=9.8,
    )
    findings = analyze_root_cause(
        "session-root",
        [audio_transport, audio_pts, video_gap],
        checks_completed=BASE_CHECKS,
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.hypothesis_code == "hypothesis.multi_track_transport_corruption"
    assert "do not claim that video/audio remained continuous" in " ".join(finding.supporting_evidence)
    assert video_gap.event_id in finding.supporting_event_ids
    assert "another track" in " ".join(finding.supporting_evidence)
    assert finding.fault_domain == FaultDomain.INCONCLUSIVE


def test_timestamp_discontinuity_indicator_is_not_treated_as_packet_loss():
    indicator = _event(
        DiagnosticCode.TS_DISCONTINUITY_INDICATOR,
        track="video:0",
        pid=256,
        start=20.0,
        end=21.0,
        severity=Severity.INFO,
    )
    jump = _event(
        DiagnosticCode.TS_PTS_GAP,
        track="video:0",
        pid=256,
        start=20.4,
        end=21.4,
        severity=Severity.WARNING,
    )
    findings = analyze_root_cause(
        "session-root", [indicator, jump], checks_completed=BASE_CHECKS
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.hypothesis_code == "hypothesis.timestamp_discontinuity_not_loss"
    assert set(finding.supporting_event_ids) == {indicator.event_id, jump.event_id}
    assert "discontinuity_indicator" in finding.hypothesis
    assert "not evidence of packet loss" in finding.hypothesis
    assert finding.fault_domain == FaultDomain.INCONCLUSIVE
    assert finding.confidence_band.value == "high"
    assert finding.contradicting_event_ids == []


def test_timestamp_discontinuity_with_coincident_transport_corruption_lists_contradiction():
    indicator = _event(
        DiagnosticCode.TS_DISCONTINUITY_INDICATOR,
        track="video:0",
        pid=256,
        start=20.0,
        end=21.0,
        severity=Severity.INFO,
    )
    jump = _event(
        DiagnosticCode.TS_PTS_GAP,
        track="video:0",
        pid=256,
        start=20.4,
        end=21.4,
    )
    continuity = _event(
        DiagnosticCode.TS_CONTINUITY_GAP,
        track="video:0",
        pid=256,
        start=20.5,
        end=21.0,
    )
    findings = analyze_root_cause(
        "session-root",
        [indicator, jump, continuity],
        checks_completed=BASE_CHECKS,
    )
    discontinuity_findings = [
        finding
        for finding in findings
        if finding.hypothesis_code == "hypothesis.timestamp_discontinuity_not_loss"
    ]
    assert len(discontinuity_findings) == 1
    finding = discontinuity_findings[0]
    assert continuity.event_id in finding.contradicting_event_ids
    assert "packet loss as a co-contributor cannot be excluded" in finding.hypothesis
    assert "Coincident transport corruption" in finding.contradicting_evidence[0]
    assert finding.confidence < 0.8
    # The transport rule reports the competing explanation independently.
    assert any(
        item.hypothesis_code == "hypothesis.video_transport_corruption" for item in findings
    )


def test_decoder_specific_compatibility_requires_clean_coverage_and_two_outcomes():
    decode_error = _event(
        DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR,
        start=None,
        end=None,
        severity=Severity.ERROR,
    )
    outcomes = [
        DecoderOutcome("ffmpeg", False, errors=["decode error"]),
        DecoderOutcome("player-b", True, errors=[]),
    ]
    findings = analyze_root_cause(
        "session-root",
        [decode_error],
        decoder_outcomes=outcomes,
        checks_completed=[
            "transport.continuity[stream 1]",
            "timestamps.pts[stream 1]",
            "audio.frame_gaps[stream 1]",
            "audio.decoder_errors[stream 1]",
        ],
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.hypothesis_code == "hypothesis.decoder_or_player_compatibility"
    assert finding.fault_domain == FaultDomain.DECODER_OR_PLAYER
    assert finding.confidence_band.value == "high"
    assert finding.supporting_event_ids == [decode_error.event_id]
    evidence = " ".join(finding.supporting_evidence)
    assert "Failed decoder/player: ffmpeg" in evidence
    assert "Succeeded decoder/player: player-b" in evidence
    assert "Transport and timestamp coverage checks completed" in evidence
    assert "not required for this decoder-local" in finding.hypothesis
    assert "exact player/decoder versions" in " ".join(finding.missing_evidence)


def test_decoder_compatibility_stays_inconclusive_without_clean_coverage_or_with_input_defects():
    outcomes = [
        DecoderOutcome("ffmpeg", False, errors=["decode error"]),
        DecoderOutcome("player-b", True, errors=[]),
    ]
    missing_baseline = analyze_root_cause(
        "session-root", [], decoder_outcomes=outcomes, checks_completed=[]
    )
    assert len(missing_baseline) == 1
    finding = missing_baseline[0]
    assert finding.hypothesis_code == "hypothesis.decoder_or_player_compatibility_unconfirmed_input"
    assert finding.fault_domain == FaultDomain.INCONCLUSIVE
    assert finding.confidence_band.value == "low"
    assert any("transport continuity checks" in item for item in finding.missing_evidence)
    assert any("timestamp checks" in item for item in finding.missing_evidence)

    continuity = _event(DiagnosticCode.TS_CONTINUITY_GAP, pid=257, start=1.0, end=2.0)
    with_defects = analyze_root_cause(
        "session-root",
        [continuity],
        decoder_outcomes=outcomes,
        checks_completed=BASE_CHECKS,
    )
    assert len(with_defects) == 1
    conflict = with_defects[0]
    assert conflict.hypothesis_code == "hypothesis.decoder_outcome_difference_with_input_defects"
    assert conflict.fault_domain == FaultDomain.INCONCLUSIVE
    assert continuity.event_id in conflict.supporting_event_ids
    assert "Input was not clean" in conflict.contradicting_evidence[0]


def test_all_decoder_failures_never_become_decoder_localized():
    outcomes = [DecoderOutcome("ffmpeg", False, errors=["decode error"])]
    all_failed = analyze_root_cause(
        "session-root",
        [],
        decoder_outcomes=outcomes,
        checks_completed=BASE_CHECKS,
    )
    assert len(all_failed) == 1
    assert all_failed[0].hypothesis_code == "hypothesis.all_decoders_failed_on_clean_input"
    assert all_failed[0].fault_domain == FaultDomain.INCONCLUSIVE
    assert all_failed[0].fault_domain != FaultDomain.DECODER_OR_PLAYER
    assert "a decoder/player that succeeds" in " ".join(all_failed[0].missing_evidence)


def test_unpaired_decoder_error_remains_unlocalized_with_next_tests():
    decode_error = _event(
        DiagnosticCode.MEDIA_VIDEO_DECODE_ERROR,
        track="video:0",
        severity=Severity.ERROR,
    )
    findings = analyze_root_cause("session-root", [decode_error])
    assert len(findings) == 1
    finding = findings[0]
    assert finding.hypothesis_code == "hypothesis.decoder_error_origin_unlocalized"
    assert finding.fault_domain == FaultDomain.INCONCLUSIVE
    assert finding.supporting_event_ids == [decode_error.event_id]
    assert "unresolved" in finding.hypothesis
    assert finding.confidence_band.value == "low"
    assert any("completed transport/timestamp checks" in item for item in finding.missing_evidence)
    assert "latest" not in finding.suggested_next_test
    assert "same saved capture" in finding.suggested_next_test


def test_audio_silence_without_correlated_damage_is_kept_distinct_from_loss():
    silence = _event(DiagnosticCode.MEDIA_AUDIO_SILENCE, start=2.0, end=4.0)
    findings = analyze_root_cause(
        "session-root",
        [silence],
        checks_completed=["audio.frame_gaps[stream 1]", "audio.decoder_errors[stream 1]"],
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.hypothesis_code == "hypothesis.audio_silence_without_correlated_damage"
    assert finding.fault_domain == FaultDomain.INCONCLUSIVE
    assert finding.supporting_event_ids == [silence.event_id]
    assert "near-silent" in finding.hypothesis
    assert "rather than missing audio" in finding.hypothesis
    assert "Audio frame-gap coverage checks completed" in " ".join(finding.supporting_evidence)
    assert "program/reference audio" in " ".join(finding.missing_evidence)
    assert finding.confidence_band.value == "medium"

    gap = _event(DiagnosticCode.MEDIA_AUDIO_GAP, start=2.2, end=3.2)
    correlated = analyze_root_cause(
        "session-root",
        [silence, gap],
        checks_completed=["audio.frame_gaps[stream 1]", "audio.decoder_errors[stream 1]"],
    )
    assert not any(
        item.hypothesis_code == "hypothesis.audio_silence_without_correlated_damage"
        for item in correlated
    )


def test_bitrate_change_without_correlated_damage_lists_competing_causes():
    change = _event(
        DiagnosticCode.MEDIA_BITRATE_CHANGE,
        track="video:0",
        pid=256,
        start=10.0,
        end=12.0,
    )
    findings = analyze_root_cause("session-root", [change], checks_completed=BASE_CHECKS)
    assert len(findings) == 1
    finding = findings[0]
    assert finding.hypothesis_code == "hypothesis.bitrate_change_competing_causes"
    assert finding.fault_domain == FaultDomain.INCONCLUSIVE
    assert finding.supporting_event_ids == [change.event_id]
    assert "variable-bitrate content" in finding.hypothesis
    assert "does not prove corruption" in finding.hypothesis
    assert "encoder rate-control settings" in " ".join(finding.missing_evidence)

    conflict = analyze_root_cause(
        "session-root",
        [
            change,
            _event(
                DiagnosticCode.TS_CONTINUITY_GAP,
                track="video:0",
                pid=256,
                start=10.5,
                end=11.0,
            ),
        ],
        checks_completed=BASE_CHECKS,
    )
    assert not any(
        item.hypothesis_code == "hypothesis.bitrate_change_competing_causes"
        for item in conflict
    )


def test_source_reference_presence_and_comparison_domain_are_propagated():
    transport = _event(DiagnosticCode.TS_CONTINUITY_GAP, pid=257, start=9.0, end=10.0)
    pts_gap = _event(DiagnosticCode.TS_PTS_GAP, pid=257, start=9.4, end=10.4)
    comparison_finding = Finding(
        session_id="session-root",
        hypothesis_code="comparison.between_capture_points_defect",
        hypothesis="Defect first appears downstream of the source reference",
        fault_domain=FaultDomain.BETWEEN_CAPTURE_POINTS,
        supporting_evidence=["Source clean; receiver affected in aligned interval"],
        confidence=0.8,
        capture_points_used=["src-capture", "rx-capture"],
    )
    findings = analyze_root_cause(
        "session-root",
        [transport, pts_gap],
        capture_points=[_source()],
        comparison_findings=[comparison_finding],
        checks_completed=BASE_CHECKS,
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.fault_domain == FaultDomain.BETWEEN_CAPTURE_POINTS
    assert finding.capture_points_used == ["src-capture", "rx-capture"]
    assert "source-side reference capture is available" in finding.hypothesis.lower()
    assert "origin-encoder" in " ".join(finding.supporting_evidence)
    assert any(
        "comparison.between_capture_points_defect" in item
        for item in finding.supporting_evidence
    )
    assert finding.confidence >= 0.8


class _AudioCorruptionModule(DiagnosticModule):
    name = "test.audio_corruption"
    version = "1.0"

    def analyze(self, context: DiagnosticContext) -> ModuleResult:
        result = ModuleResult(metrics={"test": True})
        result.events.extend(
            [
                _event(DiagnosticCode.TS_CONTINUITY_GAP, pid=257, start=1.0, end=2.0),
                _event(DiagnosticCode.TS_PTS_GAP, pid=257, start=1.2, end=2.2),
                _event(
                    DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR,
                    start=1.4,
                    end=2.1,
                    severity=Severity.ERROR,
                ),
            ]
        )
        result.checks_completed.extend(BASE_CHECKS)
        return result


def test_orchestrator_runs_root_cause_analysis_after_modules():
    manager = SessionManager()
    bus = EventBus()
    session = manager.create_session(
        source="https://example.com/live.ts",
        mode="offline",
        protocol="mpegts_http",
        scheme="https",
        config={},
    )
    manager.attach_capture_point(
        session.session_id,
        CapturePoint(
            session_id=session.session_id,
            role=CaptureRole.RECEIVER_PRIMARY,
            capture_id="rx-1",
            host_label="edge",
            capture_method="http_capture",
            source_identifier="https://example.com/live.ts",
        ),
    )
    orchestrator = Orchestrator(manager, bus)
    orchestrator.register_module(_AudioCorruptionModule())
    result = orchestrator.run_session(session.session_id, acquire=False)
    assert result.session.state.value == "completed"
    assert len(result.root_cause_findings) == 1
    assert result.root_cause_findings[0].hypothesis_code == "hypothesis.audio_transport_corruption"
    assert result.session.findings == result.root_cause_findings
    assert result.correlation_groups
    assert result.correlation_groups[0].kind == "audio_transport_corruption"
    assert result.session.metrics["root_cause"]["engine_version"] == "1.0.0"
    assert (
        result.session.metrics["root_cause"]["finding_codes"][0]
        == "hypothesis.audio_transport_corruption"
    )
    assert len(result.session.findings[0].supporting_event_ids) == 3


def test_root_engine_returns_no_findings_for_empty_or_clean_observation_set():
    engine = RootCauseEngine()
    assert engine.analyze(session_id="s", events=[]) == []
    assert engine.analyze(session_id="s", events=[], checks_completed=BASE_CHECKS) == []
