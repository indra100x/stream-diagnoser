from __future__ import annotations

import json

import pytest

from app.application import ApplicationController
from app.bootstrap import build_orchestrator, classify_source
from core.engine import EventBus, SessionManager
from core.utils.validation import ValidationError
from storage import AppSettings, Database, DatabaseError, SettingsError, SettingsStore
from tests.fixtures.media_generator import ffmpeg_available, generate_media_fixtures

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
    assert controller.cancel_session("missing") is False
    controller.close()


def test_settings_round_trip_and_errors(tmp_path):
    store = SettingsStore(tmp_path / "nested" / "settings.json")
    default = store.load()
    assert isinstance(default, AppSettings)
    assert default.allow_local is False and default.media_enabled is True
    custom = AppSettings(
        allow_local=True,
        media_enabled=False,
        retention_days=7,
        ffmpeg_path="/opt/ffmpeg",
        ffprobe_path="/opt/ffprobe",
        default_mode="offline",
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
