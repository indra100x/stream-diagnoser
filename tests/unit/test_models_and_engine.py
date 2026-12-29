from __future__ import annotations

import threading
import time

import pytest

from core.diagnostics.base import DiagnosticContext, DiagnosticModule, ModuleResult
from core.engine import EventBus, Orchestrator, SessionManager
from core.models import (
    AlignmentQuality,
    CapturePoint,
    CaptureRole,
    ConfidenceBand,
    DiagnosticCode,
    DiagnosticEvent,
    EventNature,
    FaultDomain,
    Finding,
    HealthReport,
    Severity,
    Stream,
    StreamInfo,
    TrackInfo,
    band_from_score,
)
from core.models.session import SessionState
from core.utils.subprocess import CancellationToken, CancelledError


def test_diagnostic_event_validation_and_serialization():
    event = DiagnosticEvent.create(
        session_id="s1",
        code=DiagnosticCode.TS_CONTINUITY_GAP,
        severity=Severity.WARNING,
        description="PID 257 skipped continuity counters",
        detector="mpegts.continuity",
        detector_version="1.2.0",
        start_time=100.0,
        end_time=101.0,
        pid=257,
        evidence={"expected": 3, "actual": 7},
    )
    assert event.nature == EventNature.OBSERVATION
    assert event.category == "transport"
    restored = DiagnosticEvent.from_dict(event.to_dict())
    assert restored == event
    assert restored.to_dict()["severity"] == "warning"

    with pytest.raises(ValueError):
        DiagnosticEvent.create(session_id="s", code="X", severity="info", description="", detector="d")
    with pytest.raises(ValueError):
        DiagnosticEvent.create(
            session_id="s", code="X", severity="info", description="d", detector="d",
            start_time=5.0, end_time=2.0,
        )
    with pytest.raises(ValueError):
        DiagnosticEvent.create(
            session_id="s", code="X", severity="info", description="d", detector="d", confidence=1.5
        )
    with pytest.raises(ValueError):
        DiagnosticEvent.create(
            session_id="s", code="X", severity="info", description="d", detector="d", pid=99999
        )


def test_finding_requires_evidence_and_serializes():
    finding = Finding(
        session_id="s1",
        hypothesis_code="HYP_DECODER_ONLY",
        hypothesis="Decoder/player-specific issue is likely.",
        fault_domain=FaultDomain.DECODER_OR_PLAYER,
        supporting_event_ids=["e1"],
        supporting_evidence=["decoder A failed; decoder B succeeded"],
        contradicting_evidence=["none observed"],
        confidence=0.7,
        missing_evidence=["no source capture"],
        suggested_next_test="Test same capture with a second decoder",
        alignment_quality=AlignmentQuality.INCONCLUSIVE,
        related_concepts=["diagnosis.comparison"],
    )
    assert finding.confidence_band == ConfidenceBand.MEDIUM
    restored = Finding.from_dict(finding.to_dict())
    assert restored.finding_id == finding.finding_id
    assert restored.fault_domain == FaultDomain.DECODER_OR_PLAYER
    assert restored.to_dict()["nature"] == "hypothesis"

    with pytest.raises(ValueError):
        Finding(session_id="s", hypothesis_code="H", hypothesis="text")


def test_capture_point_redacts_source_and_reports_timing_warnings():
    cp = CapturePoint(
        session_id="s1",
        role=CaptureRole.RECEIVER_PRIMARY,
        source_identifier="http://user:pw@example.com/live?token=abc",
        start_time=10.0,
        end_time=20.0,
    )
    assert "pw" not in cp.source_identifier
    assert "abc" not in cp.source_identifier
    warnings = cp.timing_warnings()
    assert any("clock source is unknown" in w for w in warnings)
    assert CapturePoint.from_dict(cp.to_dict()).capture_id == cp.capture_id


def test_health_report_bands_and_serialization():
    assert band_from_score(95).value == "healthy"
    assert band_from_score(80).value == "good"
    assert band_from_score(60).value == "degraded"
    assert band_from_score(30).value == "poor"
    assert band_from_score(10).value == "critical"
    report = HealthReport(
        session_id="s",
        overall_score=82.0,
        band=band_from_score(82.0),
        coverage=0.6,
        provisional=True,
        not_analyzed_checks=["video.decode"],
    )
    restored = HealthReport.from_dict(report.to_dict())
    assert restored.overall_score == 82.0
    assert restored.provisional is True
    with pytest.raises(ValueError):
        HealthReport(session_id="s", overall_score=120, band="healthy", coverage=1.0)
    with pytest.raises(ValueError):
        HealthReport(session_id="s", overall_score=50, band="degraded", coverage=1.5)


def test_stream_redacts_source_and_track_helpers():
    stream = Stream(source="rtsp://admin:secret@cam/stream?auth=xyz")
    assert "secret" not in stream.source
    info = StreamInfo(
        source_identifier=stream.source,
        tracks=[
            TrackInfo(index=0, kind="video", codec="h264", width=1920, height=1080),
            TrackInfo(index=1, kind="audio", codec="aac", sample_rate=48000, channels=2),
        ],
    )
    assert len(info.video_tracks()) == 1
    assert info.track_by_index(1).codec == "aac"
    assert StreamInfo.from_dict(info.to_dict()).tracks[1].kind.value == "audio"


def test_session_lifecycle_transitions():
    manager = SessionManager()
    session = manager.create_session(source="rtsp://example.com/x", mode="live")
    assert session.state == SessionState.CREATED
    manager.start(session.session_id)
    assert session.state == SessionState.RUNNING and session.started_at is not None
    manager.complete(session.session_id)
    assert session.state == SessionState.COMPLETED and session.ended_at is not None
    with pytest.raises(ValueError):
        session.start()
    cancelled = manager.create_session(source="rtsp://example.com/y")
    manager.cancel(cancelled.session_id, "test")
    assert cancelled.state == SessionState.CANCELLED


class _FakeModule(DiagnosticModule):
    name = "fake"
    version = "1.0"

    def __init__(self, delay: float = 0.0, cancel_token: CancellationToken | None = None):
        self.delay = delay
        self.token = cancel_token
        self.started = threading.Event()

    def analyze(self, context: DiagnosticContext) -> ModuleResult:
        self.started.set()
        if self.delay:
            time.sleep(self.delay)
        if self.token is not None and self.token.cancelled:
            raise CancelledError("cancelled")
        return ModuleResult(
            events=[
                DiagnosticEvent.create(
                    session_id=context.session_id,
                    code=DiagnosticCode.TS_CONTINUITY_GAP,
                    severity="warning",
                    description="gap",
                    detector=self.name,
                    detector_version=self.version,
                    evidence={"count": 1},
                )
            ],
            metrics={"packets": 188},
            checks_completed=["transport.continuity"],
        )


def test_orchestrator_publishes_events_and_collects_metrics():
    manager = SessionManager()
    bus = EventBus()
    received: list[str] = []
    bus.subscribe(lambda e: received.append(e.code))
    session = manager.create_session(source="file:///tmp/x.ts", mode="offline")
    orch = Orchestrator(manager, bus)
    orch.register_module(_FakeModule())
    result = orch.run_session(session.session_id, acquire=False)
    assert result.session.state == SessionState.COMPLETED
    assert received == ["TS_CONTINUITY_GAP"]
    assert result.session.events[0].evidence == {"count": 1}
    assert result.session.metrics["packets"] == 188
    assert "transport.continuity" in result.session.checks_completed


def test_orchestrator_cancellation_results_in_cancelled_state():
    manager = SessionManager()
    bus = EventBus()
    token = CancellationToken()
    session = manager.create_session(source="file:///tmp/x.ts", mode="offline")
    orch = Orchestrator(manager, bus)
    orch.register_module(_FakeModule(delay=0.2, cancel_token=token))
    threading.Timer(0.05, token.cancel).start()
    result = orch.run_session(session.session_id, cancel=token, acquire=False)
    assert result.session.state == SessionState.CANCELLED
    assert result.session.cancel_reason == "cancelled by user"
    assert bus.history(session.session_id) == []


def test_orchestrator_failure_is_recorded():
    manager = SessionManager()
    bus = EventBus()

    class _Boom(DiagnosticModule):
        name = "boom"

        def analyze(self, context: DiagnosticContext) -> ModuleResult:
            raise RuntimeError("exploded")

    session = manager.create_session(source="file:///tmp/x.ts")
    orch = Orchestrator(manager, bus)
    orch.register_module(_Boom())
    result = orch.run_session(session.session_id, acquire=False)
    assert result.session.state == SessionState.FAILED
    assert result.session.error == "exploded"


def test_event_bus_bounded_history_and_unsubscribe():
    bus = EventBus(max_history=2)
    calls: list[str] = []
    unsub = bus.subscribe(lambda e: calls.append(e.event_id))
    for i in range(3):
        bus.publish(
            DiagnosticEvent.create(
                session_id="s", code="NET_READ_STALL", severity="warning",
                description=f"stall {i}", detector="t", event_id=f"e{i}",
            )
        )
    assert len(bus.history()) == 2
    unsub()
    bus.publish(
        DiagnosticEvent.create(
            session_id="s", code="NET_READ_STALL", severity="warning",
            description="after", detector="t", event_id="after",
        )
    )
    assert "after" not in calls

def test_orchestrator_progress_reports_plan_steps_and_finish():
    manager = SessionManager()
    bus = EventBus()
    session = manager.create_session(source="file:///tmp/x.ts", mode="offline")
    orch = Orchestrator(manager, bus)
    orch.register_module(_FakeModule())
    events: list[dict] = []
    result = orch.run_session(session.session_id, acquire=True, progress_callback=events.append)
    assert result.session.state == SessionState.COMPLETED
    assert events[0] == {
        "type": "plan",
        "steps": ["prepare", "acquire", "fake", "root_cause", "correlate", "health"],
    }
    assert events[-1] == {"type": "finished", "state": "completed"}
    step_events = [event for event in events if event.get("type") == "step"]
    latest = {event["step"]: event["state"] for event in step_events}
    assert latest == {
        "prepare": "completed",
        "acquire": "skipped",
        "fake": "completed",
        "root_cause": "completed",
        "correlate": "completed",
        "health": "completed",
    }
    fake_events = [event for event in step_events if event["step"] == "fake"]
    assert [event["state"] for event in fake_events] == ["running", "completed"]
    assert "1 event" in fake_events[-1]["detail"]
    assert "1 check completed" in fake_events[-1]["detail"]


def test_orchestrator_progress_survives_sink_errors_and_reports_failures_and_cancel():
    manager = SessionManager()
    bus = EventBus()
    session = manager.create_session(source="file:///tmp/x.ts")
    orch = Orchestrator(manager, bus)
    orch.register_module(_FakeModule())

    def broken_sink(payload):
        raise RuntimeError("progress sink unavailable")

    result = orch.run_session(session.session_id, acquire=False, progress_callback=broken_sink)
    assert result.session.state == SessionState.COMPLETED

    fail_session = manager.create_session(source="file:///tmp/x.ts")

    class _Boom(DiagnosticModule):
        name = "boom"

        def analyze(self, context: DiagnosticContext) -> ModuleResult:
            raise RuntimeError("exploded")

    fail_orch = Orchestrator(manager, bus)
    fail_orch.register_module(_Boom())
    fail_events: list[dict] = []
    failed = fail_orch.run_session(
        fail_session.session_id, acquire=False, progress_callback=fail_events.append
    )
    assert failed.session.state == SessionState.FAILED
    assert fail_events[-1] == {"type": "finished", "state": "failed"}
    assert any(
        event.get("step") == "boom" and event.get("state") == "failed"
        for event in fail_events
    )

    token = CancellationToken()
    token.cancel()
    cancel_session = manager.create_session(source="file:///tmp/x.ts")
    cancel_events: list[dict] = []
    cancelled = orch.run_session(
        cancel_session.session_id,
        cancel=token,
        acquire=False,
        progress_callback=cancel_events.append,
    )
    assert cancelled.session.state == SessionState.CANCELLED
    assert cancel_events[-1] == {"type": "finished", "state": "cancelled"}
    assert any(
        event.get("step") == "prepare" and event.get("state") == "cancelled"
        for event in cancel_events
    )
