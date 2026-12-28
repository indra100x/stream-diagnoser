from __future__ import annotations

from pathlib import Path

import pytest

from core.diagnostics.audio import AudioDiagnosticsModule
from core.diagnostics.base import CaptureArtifact, DiagnosticContext
from core.diagnostics.bitrate import BitrateDiagnosticsModule
from core.diagnostics.media import MediaProbeModule
from core.diagnostics.video import VideoDiagnosticsModule
from core.engine import EventBus, Orchestrator, SessionManager
from core.models import CapturePoint, CaptureRole, DiagnosticCode, Severity
from core.utils.subprocess import CancellationToken, CancelledError
from tests.fixtures.media_generator import ffmpeg_available, generate_media_fixtures

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="ffmpeg/ffprobe not available")


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    return generate_media_fixtures(tmp_path_factory.mktemp("media_module_fixtures"))


def _context(path: Path, *, config: dict | None = None, metadata: dict | None = None) -> DiagnosticContext:
    return DiagnosticContext(
        session_id="session-media",
        config=config or {},
        metadata=metadata or {},
        artifacts=[
            CaptureArtifact(capture_id="cap-1", role="receiver_primary", path=path, byte_count=(path.stat().st_size if path.exists() else 0))
        ],
    )


def _run_modules(context: DiagnosticContext):
    results = []
    for module in (
        MediaProbeModule(),
        AudioDiagnosticsModule(),
        VideoDiagnosticsModule(),
        BitrateDiagnosticsModule(),
    ):
        results.append(module.analyze(context))
    events = [event for result in results for event in result.events]
    return results, events


def _codes(events) -> list[DiagnosticCode]:
    return [event.code for event in events]


def test_clean_capture_reports_metadata_and_no_fault_events(media):
    context = _context(media["clean_ts"], metadata={"source_identifier": "https://example.com/live?token=secret"})
    results, events = _run_modules(context)
    codes = _codes(events)
    assert DiagnosticCode.MEDIA_TRACK_DISCOVERY in codes
    assert DiagnosticCode.MEDIA_PROBE_ERROR not in codes
    assert DiagnosticCode.MEDIA_AUDIO_SILENCE not in codes
    assert DiagnosticCode.MEDIA_AUDIO_GAP not in codes
    assert DiagnosticCode.MEDIA_VIDEO_FRAME_GAP not in codes
    assert DiagnosticCode.MEDIA_VIDEO_FRAME_RATE_ANOMALY not in codes
    assert DiagnosticCode.MEDIA_VIDEO_RESOLUTION_CHANGE not in codes
    assert DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR not in codes
    assert DiagnosticCode.MEDIA_VIDEO_DECODE_ERROR not in codes
    assert DiagnosticCode.MEDIA_BITRATE_CHANGE not in codes
    assert DiagnosticCode.MEDIA_AUDIO_BITRATE_CHANGE not in codes
    assert all(event.severity == Severity.INFO for event in events)
    probe_event = next(e for e in events if e.code == DiagnosticCode.MEDIA_TRACK_DISCOVERY)
    assert probe_event.evidence["container_format"] == "mpegts"
    assert probe_event.evidence["track_counts"] == {"video": 1, "audio": 1}
    assert "secret" not in str(probe_event.evidence)
    assert context.stream_info is not None and context.stream_info.probed is True
    assert len(context.stream_info.tracks) == 2
    assert context.metadata["_media_probe_result"].ok is True

    probe_result, audio_result, video_result, bitrate_result = results
    assert "media.probe" in probe_result.checks_completed
    assert probe_result.metrics["track_count"] == 2
    assert "audio.decoder_errors[stream 1]" in audio_result.checks_completed
    assert "audio.silence[stream 1]" in audio_result.checks_completed
    assert "audio.frame_gaps[stream 1]" in audio_result.checks_completed
    assert "video.decoder_errors[stream 0]" in video_result.checks_completed
    assert "video.frame_gaps[stream 0]" in video_result.checks_completed
    assert "video.frame_rate[stream 0]" in video_result.checks_completed
    assert "video.resolution_changes[stream 0]" in video_result.checks_completed
    assert "bitrate.window_changes" in bitrate_result.checks_completed
    assert "bitrate.windows[stream 0]" in bitrate_result.checks_completed
    assert audio_result.metrics["audio_tracks"][0]["pcm_windows"] > 0
    assert video_result.metrics["video_tracks"][0]["observed_fps"] == pytest.approx(25.0, abs=1.0)
    assert bitrate_result.metrics["streams"][0]["total_packets"] > 10
    assert not audio_result.checks_not_analyzed and not video_result.checks_not_analyzed
    assert not bitrate_result.checks_not_analyzed


def test_silence_only_audio_capture_emits_silence_and_marks_absent_video_checks(media):
    results, events = _run_modules(_context(media["silence_aac"]))
    probe_result, audio_result, video_result, bitrate_result = results
    codes = _codes(events)
    assert codes.count(DiagnosticCode.MEDIA_AUDIO_SILENCE) == 1
    assert DiagnosticCode.MEDIA_PROBE_ERROR not in codes
    assert DiagnosticCode.MEDIA_AUDIO_GAP not in codes
    assert "video.analysis" in video_result.checks_not_analyzed
    assert "No video track" in video_result.checks_not_analyzed["video.analysis"]
    event = next(e for e in events if e.code == DiagnosticCode.MEDIA_AUDIO_SILENCE)
    assert event.severity == Severity.WARNING
    assert event.evidence["threshold_dbfs"] == -50.0
    assert event.evidence["duration_s"] > 1.5
    assert event.evidence["mean_rms_dbfs"] <= -170.0
    assert event.evidence["timeline_offset_added_s"] == pytest.approx(0.0)
    assert "distinct" in event.evidence["caveat"].lower() or "decoded PCM" in event.evidence["caveat"]
    assert "pcm" in event.evidence["method"].lower() and "rms" in event.evidence["method"].lower()
    assert audio_result.metrics["audio_tracks"][0]["pcm_silence_interval_count"] == 1
    assert bitrate_result.metrics["streams"]  # packet bitrate still measurable
    assert "bitrate.window_changes" in bitrate_result.checks_completed
    assert "bitrate.windows[stream 0]" in bitrate_result.checks_completed


def test_truncated_capture_emits_audio_and_video_decode_errors(media):
    _results, events = _run_modules(_context(media["truncated_ts"]))
    codes = _codes(events)
    assert DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR in codes
    assert DiagnosticCode.MEDIA_VIDEO_DECODE_ERROR in codes
    audio_event = next(e for e in events if e.code == DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR)
    video_event = next(e for e in events if e.code == DiagnosticCode.MEDIA_VIDEO_DECODE_ERROR)
    for event in (audio_event, video_event):
        assert event.severity == Severity.ERROR
        assert event.evidence["errors"]
        assert event.evidence["error_count"] >= 1
        assert event.evidence["returncode"] == 0
        assert event.evidence["command"][0] == "ffmpeg"
        assert isinstance(event.evidence["command"], list)
        assert "caveat" in event.evidence
    # Partial damage should not be misreported as packet bitrate changes after
    # the incomplete tail window was excluded from change detection.
    assert DiagnosticCode.MEDIA_BITRATE_CHANGE not in codes
    assert DiagnosticCode.MEDIA_AUDIO_BITRATE_CHANGE not in codes


def test_packet_timestamp_video_gap_and_audio_gap_are_reported_separately(media):
    video_context = _context(media["video_gap_ts"])
    _, video_events = _run_modules(video_context)
    video_codes = _codes(video_events)
    assert DiagnosticCode.MEDIA_VIDEO_FRAME_GAP in video_codes
    assert DiagnosticCode.MEDIA_VIDEO_FRAME_RATE_ANOMALY in video_codes
    assert DiagnosticCode.MEDIA_AUDIO_GAP not in video_codes
    gap_event = next(e for e in video_events if e.code == DiagnosticCode.MEDIA_VIDEO_FRAME_GAP)
    assert gap_event.evidence["delta_s"] == pytest.approx(0.88, abs=0.05)
    assert gap_event.evidence["threshold_s"] == 0.5
    assert "frame timestamp gaps" in gap_event.evidence["method"]
    assert "not proof of packet loss" in gap_event.evidence["method"] or "dropped frames" in gap_event.evidence["method"]
    assert gap_event.track == "video:0"

    audio_context = _context(media["audio_gap_ts"])
    results, audio_events = _run_modules(audio_context)
    audio_codes = _codes(audio_events)
    assert DiagnosticCode.MEDIA_AUDIO_GAP in audio_codes
    assert DiagnosticCode.MEDIA_AUDIO_SILENCE not in audio_codes
    assert DiagnosticCode.MEDIA_VIDEO_FRAME_GAP not in audio_codes
    agap = next(e for e in audio_events if e.code == DiagnosticCode.MEDIA_AUDIO_GAP)
    assert agap.evidence["delta_s"] == pytest.approx(0.976, abs=0.05)
    assert agap.evidence["threshold_s"] == 0.25
    assert agap.track == "audio:0"
    assert "not proof of packet loss" in agap.evidence["method"]
    audio_result = results[1]
    assert audio_result.metrics["audio_tracks"][0]["frame_count"] > 80


def test_resolution_change_is_detected_on_concatenated_segments(media):
    results, events = _run_modules(_context(media["resolution_change_ts"]))
    codes = _codes(events)
    assert DiagnosticCode.MEDIA_VIDEO_RESOLUTION_CHANGE in codes
    assert DiagnosticCode.MEDIA_AUDIO_SILENCE not in codes
    events_res = [e for e in events if e.code == DiagnosticCode.MEDIA_VIDEO_RESOLUTION_CHANGE]
    assert len(events_res) == 1
    event = events_res[0]
    assert event.evidence["previous_width"] == 320 and event.evidence["previous_height"] == 240
    assert event.evidence["new_width"] == 640 and event.evidence["new_height"] == 480
    assert event.evidence["frame_index"] > 20
    assert event.stream_index == 0
    video_result = results[2]
    assert "video.resolution_changes[stream 0]" in video_result.checks_completed
    assert "video.analysis" not in video_result.checks_not_analyzed


def test_probe_failure_and_missing_artifact_report_unavailable_without_crash(tmp_path):
    context = _context(tmp_path / "missing.ts", config={"media": {"ffprobe_path": str(tmp_path / "no-ffprobe")}})
    results, events = _run_modules(context)
    probe_result, audio_result, video_result, bitrate_result = results
    assert DiagnosticCode.MEDIA_PROBE_ERROR in _codes(events)
    probe_event = next(e for e in events if e.code == DiagnosticCode.MEDIA_PROBE_ERROR)
    assert probe_event.severity == Severity.ERROR
    assert "media.probe" in probe_result.checks_not_analyzed
    assert "audio.analysis" in audio_result.checks_not_analyzed
    assert "video.analysis" in video_result.checks_not_analyzed
    assert "bitrate.windows" in bitrate_result.checks_not_analyzed

    empty = DiagnosticContext(session_id="empty")
    for module in (MediaProbeModule(), AudioDiagnosticsModule(), VideoDiagnosticsModule(), BitrateDiagnosticsModule()):
        result = module.analyze(empty)
        assert result.events == [] and len(result.checks_not_analyzed) == 1

    token = CancellationToken()
    token.cancel()
    cancelled = DiagnosticContext(
        session_id="cancelled", cancel=token,
        artifacts=[CaptureArtifact(capture_id="c", role="receiver_primary", path=tmp_path / "x.ts")],
    )
    for module in (MediaProbeModule(), AudioDiagnosticsModule(), VideoDiagnosticsModule(), BitrateDiagnosticsModule()):
        with pytest.raises(CancelledError):
            module.analyze(cancelled)


def test_orchestrator_runs_registered_media_modules_on_existing_capture(media):
    manager = SessionManager()
    bus = EventBus()
    received = []
    bus.subscribe(lambda event: received.append(event.code))
    session = manager.create_session(
        source=str(media["clean_ts"]), mode="offline", protocol="mpegts_http",
        scheme="https", is_local=True, config={"media": {}},
    )
    cp = CapturePoint(
        session_id=session.session_id,
        role=CaptureRole.RECEIVER_PRIMARY,
        capture_method="offline_file",
        source_identifier=session.stream.source,
        artifact_path=str(media["clean_ts"]),
        protocol="mpegts_http",
    )
    manager.attach_capture_point(session.session_id, cp)
    orch = Orchestrator(manager, bus)
    for module in (MediaProbeModule(), AudioDiagnosticsModule(), VideoDiagnosticsModule(), BitrateDiagnosticsModule()):
        orch.register_module(module)
    result = orch.run_session(session.session_id, acquire=False)
    assert result.session.state.value == "completed"
    accepted_codes = list(received)
    assert accepted_codes
    assert "MEDIA_TRACK_DISCOVERY" in accepted_codes
    assert "MEDIA_PROBE_ERROR" not in accepted_codes
    assert "media.probe" in result.session.checks_completed
    assert "audio.decoder_errors[stream 1]" in result.session.checks_completed
    assert "video.frame_gaps[stream 0]" in result.session.checks_completed
    assert result.session.metrics["track_count"] == 2
    assert result.session.metrics["audio_tracks"][0]["stream_index"] == 1
    assert result.session.metrics["video_tracks"][0]["stream_index"] == 0
    assert all(event.session_id == session.session_id for event in result.session.events)
