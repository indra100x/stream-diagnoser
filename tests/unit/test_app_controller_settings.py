from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.application import ApplicationController
from app.bootstrap import build_orchestrator, classify_source
from core.engine import EventBus, SessionManager
from core.utils.validation import ValidationError
from storage import AppSettings, Database, DatabaseError, SettingsError, SettingsStore
from tests.fixtures.media_generator import ffmpeg_available, generate_media_fixtures
from tests.fixtures.ts_builder import build_basic_ts

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="ffmpeg/ffprobe not available")


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    return generate_media_fixtures(tmp_path_factory.mktemp("app_fixtures"))


def test_application_controller_runs_saves_and_exports(tmp_path, media):
    controller = ApplicationController(
        database_path=tmp_path / "history.sqlite3",
        settings_store=SettingsStore(tmp_path / "settings.json"),
    )
    session = controller.create_session(str(media["clean_ts"]), media_enabled=False)
    assert session.mode.value == "offline"
    assert session.stream.protocol == "file"
    assert len(session.capture_points) == 1
    assert session.capture_points[0].artifact_sha256

    analyzed = controller.run_session(session, media_enabled=False)
    assert analyzed.state.value == "completed"
    assert analyzed.health_report is not None
    history = controller.history()
    assert len(history) == 1
    assert history[0].session_id == analyzed.session_id
    report = controller.report(analyzed.session_id)
    assert report is not None and report["report_type"] == "stream_diagnoser.session"
    assert report["summary"]["state"] == "completed"
    assert "<!doctype html>" in (controller.report_html(analyzed.session_id) or "")
    assert controller.redacted_report_json(analyzed.session_id)

    json_path = tmp_path / "export" / "session.json"
    html_path = tmp_path / "export" / "session.html"
    outputs = controller.export_session(analyzed.session_id, json_path=json_path, html_path=html_path)
    assert set(outputs) == {"json", "html"}
    assert json.loads(json_path.read_text(encoding="utf-8"))["summary"]["session_id"] == analyzed.session_id
    assert controller.delete_history(analyzed.session_id) is True
    assert controller.report(analyzed.session_id) is None
    controller.close()


def test_application_controller_rejects_invalid_sources_and_honors_local_gate(tmp_path):
    controller = ApplicationController(
        database_path=tmp_path / "history.sqlite3",
        settings_store=SettingsStore(tmp_path / "settings.json"),
    )
    with pytest.raises(ValidationError):
        controller.create_session("")
    with pytest.raises(ValidationError):
        controller.create_session(str(tmp_path / "missing.ts"))
    with pytest.raises(ValidationError):
        controller.create_session("http://127.0.0.1/private.ts", allow_local=False)
    session = controller.create_session("http://127.0.0.1:8080/private.ts?token=secret", allow_local=True)
    assert "secret" not in session.stream.source
    assert session.stream.protocol == "http"
    assert session.config["acquisition"]["run_seconds"] == 10.0
    assert controller.cancel_session("missing") is False
    assert controller.request_stop("missing") == "not_running"
    controller.close()


def test_settings_round_trip_and_errors(tmp_path):
    store = SettingsStore(tmp_path / "nested" / "settings.json")
    default = store.load()
    assert isinstance(default, AppSettings)
    assert default.allow_local is False and default.media_enabled is True
    assert default.live_capture_seconds == 10
    custom = AppSettings(
        allow_local=True,
        media_enabled=False,
        retention_days=7,
        ffmpeg_path="/opt/ffmpeg",
        ffprobe_path="/opt/ffprobe",
        default_mode="offline",
        live_capture_seconds=7,
    )
    store.save(custom)
    assert store.load() == custom
    assert oct(store.path.stat().st_mode & 0o777) == "0o600"
    with pytest.raises(SettingsError):
        AppSettings(retention_days=-1)
    with pytest.raises(SettingsError):
        AppSettings(default_mode="bogus")
    with pytest.raises(SettingsError):
        AppSettings(ffmpeg_path="")
    with pytest.raises(SettingsError):
        AppSettings(live_capture_seconds=0)
    store.path.write_text("{not json", encoding="utf-8")
    with pytest.raises(SettingsError):
        store.load()


def test_classify_source_and_orchestrator_media_selection(tmp_path, media):
    redacted, info = classify_source(f"file://{media['clean_ts']}")
    assert info["is_local"] is True and info["mode"] == "offline"
    assert redacted == str(media["clean_ts"].resolve())
    url, info = classify_source("https://user:pw@example.com/live.ts?token=secret", allow_local=False)
    assert "secret" not in url and "pw" not in url
    assert info["mode"] == "live" and info["protocol"] == "https"

    live = ApplicationController(
        database_path=tmp_path / "live.sqlite3",
        settings_store=SettingsStore(tmp_path / "live-settings.json"),
    )
    default_live = live.create_session("https://example.com/live.ts", media_enabled=False)
    assert default_live.config["acquisition"]["run_seconds"] == 10.0
    short_live = live.create_session(
        "https://example.com/live.ts", media_enabled=False, live_capture_seconds=4.5
    )
    assert short_live.config["acquisition"]["run_seconds"] == 4.5
    offline = live.create_session(str(media["clean_ts"]), media_enabled=False)
    assert "run_seconds" not in offline.config["acquisition"]
    with pytest.raises(ValidationError):
        live.create_session("https://example.com/live.ts", live_capture_seconds=0)
    live.close()

    manager = SessionManager()
    bus = EventBus()
    full = build_orchestrator(manager, bus, media_enabled=True)
    plain = build_orchestrator(manager, bus, media_enabled=False)
    assert any(module.name == "media.probe" for module in full.modules)
    plain_names = {module.name for module in plain.modules}
    assert not plain_names & {"media.probe", "media.audio", "media.video", "media.bitrate"}
    assert {"media.transport", "media.timestamps"} <= plain_names


def test_settings_error_surfaces_schema_mismatch(tmp_path):
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    with database.connect() as conn:
        conn.execute("UPDATE schema_meta SET value = '999' WHERE key = 'schema_version'")
    with pytest.raises(DatabaseError):
        database.initialize()


def test_history_retention_prunes_old_sessions(tmp_path, media):
    from core.utils.time import utc_now

    controller = ApplicationController(
        database_path=tmp_path / "history.sqlite3",
        settings_store=SettingsStore(tmp_path / "settings.json"),
    )
    session = controller.create_session(str(media["clean_ts"]), media_enabled=False)
    session.created_at = utc_now() - 40 * 86400
    controller.sessions.save_session(session)
    assert len(controller.history()) == 1
    controller.update_settings(AppSettings(retention_days=10))
    assert controller.history() == []
    controller.close()

def test_application_controller_reports_progress_including_save_step(tmp_path, media):
    controller = ApplicationController(
        database_path=tmp_path / "history.sqlite3",
        settings_store=SettingsStore(tmp_path / "settings.json"),
    )
    session = controller.create_session(str(media["clean_ts"]), media_enabled=False)
    events: list[dict] = []
    analyzed = controller.run_session(
        session,
        media_enabled=False,
        progress_callback=events.append,
    )
    assert analyzed.state.value == "completed"
    assert events[0]["type"] == "plan"
    assert events[0]["steps"][-1] == "save"
    assert "save" in events[0]["steps"]
    assert events[-1] == {"type": "finished", "state": "completed"}
    latest: dict[str, str] = {}
    for event in events:
        if event.get("type") == "step":
            latest[event["step"]] = event["state"]
    assert latest["prepare"] == "completed"
    assert latest["save"] == "completed"
    assert all(latest[step] in {"completed", "skipped"} for step in events[0]["steps"])
    save_states = [
        event["state"]
        for event in events
        if event.get("type") == "step" and event.get("step") == "save"
    ]
    assert save_states == ["running", "completed"]

    def broken_sink(payload):
        raise RuntimeError("progress sink unavailable")

    second = controller.create_session(str(media["clean_ts"]), media_enabled=False)
    analyzed_second = controller.run_session(
        second,
        media_enabled=False,
        progress_callback=broken_sink,
    )
    assert analyzed_second.state.value == "completed"
    controller.close()


class _LiveStreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):  # noqa: A002
        pass

    def do_GET(self):  # noqa: N802
        server = self.server
        data = server.data  # type: ignore[attr-defined]
        self.send_response(200)
        self.send_header("Content-Type", "video/mp2t")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            while not server.stop_event.is_set():  # type: ignore[attr-defined]
                self.wfile.write(f"{len(data):X}\r\n".encode() + data + b"\r\n")
                self.wfile.flush()
                server.sent.set()  # type: ignore[attr-defined]
                time.sleep(0.02)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass


def _start_live_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _LiveStreamHandler)
    server.daemon_threads = True
    server.data = build_basic_ts()  # type: ignore[attr-defined]
    server.stop_event = threading.Event()  # type: ignore[attr-defined]
    server.sent = threading.Event()  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/live", thread


def _stop_live_server(server, thread) -> None:
    server.stop_event.set()  # type: ignore[attr-defined]
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def test_live_http_capture_is_bounded_and_analyzed(tmp_path):
    server, url, thread = _start_live_server()
    controller = ApplicationController(
        database_path=tmp_path / "history.sqlite3",
        settings_store=SettingsStore(tmp_path / "settings.json"),
    )
    try:
        session = controller.create_session(
            url,
            allow_local=True,
            media_enabled=False,
            live_capture_seconds=0.35,
        )
        assert session.config["acquisition"]["run_seconds"] == 0.35
        analyzed = controller.run_session(session, media_enabled=False)
        assert analyzed.state.value == "completed"
        assert analyzed.health_report is not None
        capture = analyzed.capture_points[0]
        assert capture.byte_count > 0
        acquisition = capture.stream_metadata["acquisition"]
        assert acquisition["truncated"] is True
        assert acquisition["transport_stats"]["stopped_at_run_seconds"] == 0.35
    finally:
        controller.close()
        _stop_live_server(server, thread)


def test_live_http_stop_finishes_capture_and_analyzes(tmp_path):
    server, url, thread = _start_live_server()
    controller = ApplicationController(
        database_path=tmp_path / "history.sqlite3",
        settings_store=SettingsStore(tmp_path / "settings.json"),
    )
    session = controller.create_session(
        url,
        allow_local=True,
        media_enabled=False,
        live_capture_seconds=30,
    )
    outcome: dict = {}
    errors: list[BaseException] = []
    acquire_started = threading.Event()

    def progress(payload):
        if (
            payload.get("type") == "step"
            and payload.get("step") == "acquire"
            and payload.get("state") == "running"
        ):
            acquire_started.set()

    def run():
        try:
            outcome["session"] = controller.run_session(
                session, media_enabled=False, progress_callback=progress
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    try:
        assert acquire_started.wait(2.0)
        assert server.sent.wait(2.0)  # type: ignore[attr-defined]
        assert controller.request_stop(session.session_id) == "stopping_capture"
        worker.join(timeout=5.0)
        assert not worker.is_alive()
        assert not errors
        analyzed = outcome["session"]
        assert analyzed.state.value == "completed"
        assert analyzed.health_report is not None
        acquisition = analyzed.capture_points[0].stream_metadata["acquisition"]
        assert acquisition["truncated"] is True
        assert acquisition["transport_stats"]["stopped_by_user"] is True
        assert acquisition["bytes_received"] > 0
    finally:
        controller.close()
        _stop_live_server(server, thread)
