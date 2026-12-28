from __future__ import annotations

from core.analysis.scoring import (
    CATEGORY_AUDIO,
    CATEGORY_NETWORK,
    CATEGORY_TIMESTAMPS,
    CATEGORY_TRANSPORT,
    CATEGORY_VIDEO,
    HealthScorer,
    ScoringConfig,
    score_session,
)
from core.diagnostics.base import DiagnosticContext, DiagnosticModule, ModuleResult
from core.engine import EventBus, Orchestrator, SessionManager
from core.models import (
    CapturePoint,
    CaptureRole,
    DiagnosticCode,
    DiagnosticEvent,
    HealthBand,
    HealthReport,
    Severity,
)

FULL_CHECKS = [
    "network.acquisition",
    "network.throughput",
    "bitrate.window_changes",
    "transport.continuity[stream 1]",
    "transport.sync",
    "transport.psi",
    "timestamps.pts[stream 1]",
    "timestamps.pcr",
    "audio.frame_gaps[stream 1]",
    "audio.decoder_errors[stream 1]",
    "audio.silence[stream 1]",
    "video.frame_gaps[stream 0]",
    "video.decoder_errors[stream 0]",
    "video.frame_rate[stream 0]",
]


def _event(
    code: DiagnosticCode | str,
    *,
    track: str = "audio:1",
    start: float | None = 1.0,
    end: float | None = 2.0,
    severity: Severity = Severity.WARNING,
    category: str | None = None,
    description: str | None = None,
) -> DiagnosticEvent:
    return DiagnosticEvent.create(
        session_id="score-session",
        code=code,
        severity=severity,
        description=description or f"Observed {code}",
        detector="test.detector",
        detector_version="1.0",
        category=category,
        track=track,
        pid=257 if track.startswith("audio") else 256,
        start_time=start,
        end_time=end,
        evidence={"source": "test"},
    )


def test_clean_full_coverage_scores_100_healthy_and_not_provisional():
    report = score_session(
        "score-session", [], checks_completed=FULL_CHECKS, duration_seconds=30.0
    )
    assert report.overall_score == 100.0
    assert report.band == HealthBand.HEALTHY
    assert report.coverage == 1.0
    assert report.provisional is False
    assert report.deductions == []
    assert report.available_checks == list(dict.fromkeys(FULL_CHECKS))
    assert report.not_analyzed_checks == []
    assert report.analyzer_version == "1.0.0"
    assert set(report.category_scores) == {
        CATEGORY_NETWORK,
        CATEGORY_TRANSPORT,
        CATEGORY_TIMESTAMPS,
        CATEGORY_AUDIO,
        CATEGORY_VIDEO,
    }
    for category_score in report.category_scores.values():
        assert category_score.score == 100.0
        assert category_score.coverage == 1.0
    assert "product heuristics" in " ".join(report.notes)
    assert "Missing checks are reported as not analyzed, not as passed" in " ".join(report.notes)
    assert "weights were renormalized" in " ".join(report.notes)
    assert HealthReport.from_dict(report.to_dict()).overall_score == 100.0


def test_missing_checks_are_not_analyzed_not_passed_and_lower_coverage():
    report = score_session(
        "score-session",
        [],
        checks_completed=[
            "audio.frame_gaps[stream 1]",
            "audio.decoder_errors[stream 1]",
            "audio.silence[stream 1]",
        ],
        checks_not_analyzed={
            "video.analysis": "No video track was discovered",
            "transport.continuity": "No TS capture available",
        },
        duration_seconds=30.0,
    )
    assert report.overall_score == 100.0  # only analyzed category
    assert report.band == HealthBand.HEALTHY
    assert report.coverage == 0.2  # audio weight 0.20 of total 1.0
    assert report.provisional is True
    assert report.category_scores[CATEGORY_AUDIO].score == 100.0
    assert report.category_scores[CATEGORY_TRANSPORT].score is None
    assert report.category_scores[CATEGORY_VIDEO].score is None
    assert report.category_scores[CATEGORY_NETWORK].score is None
    assert report.category_scores[CATEGORY_TIMESTAMPS].score is None
    assert "transport.continuity" in report.category_scores[CATEGORY_TRANSPORT].not_analyzed_checks
    assert "video.analysis" in report.category_scores[CATEGORY_VIDEO].not_analyzed_checks
    assert "transport.continuity" in report.not_analyzed_checks
    notes = " ".join(report.notes)
    assert "Categories not analyzed (excluded from overall score)" in notes
    assert "provisional" in notes.lower()
    # Missing categories cannot deduct from or masquerade as part of the score.
    assert report.deductions == []


def test_no_analysis_returns_unknown_band_and_provisional():
    report = score_session("score-session", [], duration_seconds=30.0)
    assert report.overall_score is None
    assert report.band == HealthBand.UNKNOWN
    assert report.coverage == 0.0
    assert report.provisional is True
    assert all(score.score is None for score in report.category_scores.values())
    assert "overall score is unknown" in " ".join(report.notes)


def test_deductions_are_transparent_weighted_and_keep_bands():
    events = [
        _event(DiagnosticCode.TS_CONTINUITY_GAP, start=1.0, end=2.0),
        _event(DiagnosticCode.TS_PTS_GAP, start=20.0, end=21.0),
    ]
    report = score_session(
        "score-session",
        events,
        checks_completed=FULL_CHECKS,
        duration_seconds=30.0,
    )
    assert len(report.deductions) == 2
    by_code = {d.code: d for d in report.deductions}
    assert by_code["TS_CONTINUITY_GAP"].points == 3.0
    assert by_code["TS_CONTINUITY_GAP"].category == CATEGORY_TRANSPORT
    assert by_code["TS_CONTINUITY_GAP"].event_ids == [events[0].event_id]
    assert by_code["TS_CONTINUITY_GAP"].correlated_group is None
    assert by_code["TS_PTS_GAP"].points == 5.0
    assert by_code["TS_PTS_GAP"].category == CATEGORY_TIMESTAMPS
    assert report.category_scores[CATEGORY_TRANSPORT].score == 97.0
    assert report.category_scores[CATEGORY_TIMESTAMPS].score == 95.0
    # Weighted deduction = 0.25*3 + 0.20*5 = 1.75 -> 98.25
    assert report.overall_score == 98.25
    assert report.band == HealthBand.HEALTHY
    assert report.coverage == 1.0
    assert report.provisional is False
    assert report.category_scores[CATEGORY_TRANSPORT].deductions == [
        by_code["TS_CONTINUITY_GAP"]
    ]


def test_custom_weights_and_deductions_are_configurable():
    config = ScoringConfig(
        category_weights={
            CATEGORY_NETWORK: 0.0,
            CATEGORY_TRANSPORT: 0.5,
            CATEGORY_TIMESTAMPS: 0.5,
            CATEGORY_AUDIO: 0.0,
            CATEGORY_VIDEO: 0.0,
        },
        deductions={DiagnosticCode.TS_CONTINUITY_GAP: 10.0},
        min_duration_s=1.0,
    )
    assert sum(config.category_weights.values()) == 1.0
    report = HealthScorer(config).score(
        "score-session",
        [_event(DiagnosticCode.TS_CONTINUITY_GAP)],
        checks_completed=[
            "transport.continuity",
            "transport.sync",
            "transport.psi",
            "timestamps.pts",
            "timestamps.pcr",
        ],
        duration_seconds=10.0,
    )
    assert report.category_scores[CATEGORY_TRANSPORT].score == 90.0
    assert report.category_scores[CATEGORY_TIMESTAMPS].score == 100.0
    assert report.overall_score == 95.0  # (90 + 100) / 2
    assert report.coverage == 1.0  # weighted only over positive-weight categories
    assert report.provisional is False
    assert report.deductions[0].points == 10.0


def test_custom_deduction_missing_code_falls_back_to_severity_not_silently_skipped():
    unknown = _event("USER_EXTENSION_ERROR", severity=Severity.ERROR, category="transport")
    report = score_session(
        "score-session",
        [unknown],
        checks_completed=[
            "transport.continuity",
            "transport.sync",
            "transport.psi",
            "timestamps.pts",
            "timestamps.pcr",
            "network.acquisition",
            "network.throughput",
            "bitrate.window_changes",
            "audio.frame_gaps",
            "audio.decoder_errors",
            "audio.silence",
            "video.frame_gaps",
            "video.decoder_errors",
            "video.frame_rate",
        ],
        duration_seconds=30.0,
    )
    assert len(report.deductions) == 1
    assert report.deductions[0].code == "USER_EXTENSION_ERROR"
    assert report.deductions[0].points == 5.0  # error fallback
    assert report.deductions[0].category == CATEGORY_TRANSPORT
    assert report.deductions[0].reason == "Observed USER_EXTENSION_ERROR"


def test_correlated_events_are_deducted_once_using_largest_member_deduction():
    continuity = _event(DiagnosticCode.TS_CONTINUITY_GAP, start=9.0, end=10.0)
    pts_gap = _event(DiagnosticCode.TS_PTS_GAP, start=9.4, end=10.4)
    decode_error = _event(
        DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR,
        start=9.6,
        end=10.2,
        severity=Severity.ERROR,
    )
    report = score_session(
        "score-session",
        [continuity, pts_gap, decode_error],
        checks_completed=FULL_CHECKS,
        duration_seconds=30.0,
    )
    assert len(report.deductions) == 1
    deduction = report.deductions[0]
    assert deduction.points == 8.0  # max(3, 5, 8), not 16
    assert deduction.code == "MEDIA_AUDIO_DECODE_ERROR"
    assert deduction.category == CATEGORY_AUDIO
    assert deduction.correlated_group
    assert "correlation." in deduction.correlated_group
    assert set(deduction.event_ids) == {
        continuity.event_id,
        pts_gap.event_id,
        decode_error.event_id,
    }
    assert set(deduction.reason.split("(")[1].split(")")[0].split(", ")) == {
        "TS_CONTINUITY_GAP",
        "TS_PTS_GAP",
        "MEDIA_AUDIO_DECODE_ERROR",
    }
    assert report.category_scores[CATEGORY_AUDIO].score == 92.0
    assert report.category_scores[CATEGORY_TRANSPORT].score == 100.0
    assert report.category_scores[CATEGORY_TIMESTAMPS].score == 100.0
    # Only the audio category is deducted: 0.20 * 8 = 1.6 -> 98.4
    assert report.overall_score == 98.4


def test_conflicting_correlation_groups_sharing_event_are_one_scored_incident():
    indicator = _event(
        DiagnosticCode.TS_DISCONTINUITY_INDICATOR,
        track="video:0",
        start=20.0,
        end=21.0,
        severity=Severity.INFO,
    )
    jump = _event(
        DiagnosticCode.TS_PTS_GAP, track="video:0", start=20.4, end=21.4
    )
    continuity = _event(
        DiagnosticCode.TS_CONTINUITY_GAP, track="video:0", start=20.5, end=21.0
    )
    report = score_session(
        "score-session",
        [indicator, continuity, jump],
        checks_completed=FULL_CHECKS,
        duration_seconds=30.0,
    )
    assert len(report.deductions) == 1
    deduction = report.deductions[0]
    assert deduction.points == 5.0  # TS_PTS_GAP max; INFO indicator contributes nothing
    assert deduction.category == CATEGORY_TIMESTAMPS
    assert set(deduction.event_ids) == {
        indicator.event_id,
        continuity.event_id,
        jump.event_id,
    }
    assert "|" in (deduction.correlated_group or "")


def test_duration_and_low_coverage_mark_report_provisional_with_notes():
    short = score_session(
        "score-session",
        [],
        checks_completed=FULL_CHECKS,
        duration_seconds=2.0,
    )
    assert short.overall_score == 100.0
    assert short.band == HealthBand.HEALTHY
    assert short.provisional is True
    assert "shorter than 5.000 s" in " ".join(short.notes)

    unknown_duration = score_session(
        "score-session", [], checks_completed=FULL_CHECKS, duration_seconds=None
    )
    assert unknown_duration.provisional is True
    assert "duration was not supplied" in " ".join(unknown_duration.notes)

    low_coverage = score_session(
        "score-session",
        [],
        checks_completed=["audio.frame_gaps", "audio.decoder_errors", "audio.silence"],
        duration_seconds=30.0,
    )
    assert low_coverage.provisional is True
    assert low_coverage.coverage == 0.2
    assert "weighted check coverage 0.20 is below 0.70" in " ".join(low_coverage.notes)


def test_partial_analysis_overall_renormalizes_available_categories():
    report = score_session(
        "score-session",
        [_event(DiagnosticCode.TS_CONTINUITY_GAP)],
        checks_completed=[
            "transport.continuity",
            "transport.sync",
            "transport.psi",
        ],
        duration_seconds=30.0,
    )
    assert report.category_scores[CATEGORY_TRANSPORT].score == 97.0
    assert report.overall_score == 97.0  # not diluted by unscored categories
    assert report.band == HealthBand.HEALTHY
    assert report.coverage == 0.25  # transport weight 0.25 / 1.0
    assert report.provisional is True
    notes = " ".join(report.notes)
    assert "weights were renormalized" in notes
    assert "timestamp_consistency" in notes


def test_comparison_events_do_not_deduct_and_are_explained_in_notes():
    comparison_event = _event(
        DiagnosticCode.CMP_CLOCKS_UNSYNCHRONIZED,
        category="comparison",
        track="container",
        description="Capture clocks unsynchronized",
    )
    report = score_session(
        "score-session",
        [comparison_event],
        checks_completed=FULL_CHECKS,
        duration_seconds=30.0,
    )
    assert report.deductions == []
    assert report.overall_score == 100.0
    assert report.provisional is False
    assert "comparison" not in report.category_scores


class _ScoringModule(DiagnosticModule):
    name = "test.scoring_module"
    version = "1.0"

    def analyze(self, context: DiagnosticContext) -> ModuleResult:
        result = ModuleResult(metrics={"duration_seconds": 30.0})
        result.events.extend(
            [
                _event(DiagnosticCode.TS_CONTINUITY_GAP, start=1.0, end=2.0),
                _event(DiagnosticCode.TS_PTS_GAP, start=1.2, end=2.2),
                _event(
                    DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR,
                    start=1.4,
                    end=2.1,
                    severity=Severity.ERROR,
                ),
            ]
        )
        result.checks_completed.extend(FULL_CHECKS)
        return result


def test_orchestrator_attaches_health_report_after_correlation_and_root_cause():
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
    orchestrator.register_module(_ScoringModule())
    result = orchestrator.run_session(session.session_id, acquire=False)
    assert result.session.state.value == "completed"
    report = result.health_report
    assert report is not None
    assert result.session.health_report is report
    assert report.session_id == session.session_id
    assert len(report.deductions) == 1
    assert report.deductions[0].points == 8.0
    assert report.deductions[0].correlated_group
    assert report.overall_score == 98.4
    assert report.coverage == 1.0
    assert report.provisional is False  # duration came from module metrics
    assert result.root_cause_findings
    assert result.session.metrics["root_cause"]["finding_codes"]
    assert session.to_dict()["health_report"]["overall_score"] == 98.4
