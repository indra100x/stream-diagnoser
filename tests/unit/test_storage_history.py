from __future__ import annotations

import json

import pytest

from core.engine import SessionManager
from core.models import CapturePoint, CaptureRole, DiagnosticCode, DiagnosticEvent, Severity
from storage import (
    Database,
    DatabaseError,
    EventRepository,
    FindingRepository,
    SessionRepository,
    SessionSummary,
)


def _session():
    manager = SessionManager()
    session = manager.create_session(
        source="https://example.com/live.ts?token=top-secret&quality=high",
        mode="offline",
        protocol="mpegts_http",
        scheme="https",
    )
    session.stream.source = "https://user:hunter2@example.com/live.ts?token=top-secret&quality=high"
    cp = CapturePoint(
        session_id=session.session_id,
        role=CaptureRole.RECEIVER_PRIMARY,
        host_label="lab",
        capture_method="test",
        source_identifier="rtsp://admin:pw123@example.com/stream?token=top-secret",
    )
    manager.attach_capture_point(session.session_id, cp)
    event = DiagnosticEvent.create(
        session_id=session.session_id,
        code=DiagnosticCode.TS_CONTINUITY_GAP,
        severity=Severity.WARNING,
        description="Continuity gap on PID 256 for rtsp://example.com/live?token=top-secret",
        detector="test.detector",
        pid=256,
        evidence={"authorization": "Bearer super-secret"},
    )
    session.events.append(event)
    return session, event


def test_session_history_round_trip_and_redaction(tmp_path):
    db_path = tmp_path / "nested" / "history.sqlite3"
    database = Database(db_path)
    database.initialize()
    assert database.schema_version() == 1
    repository = SessionRepository(database)
    session, event = _session()

    saved = repository.save_session(session)
    assert saved["summary"]["observation_count"] == 1
    report = repository.get_report(session.session_id)
    assert report is not None
    assert report["summary"]["session_id"] == session.session_id
    loaded = repository.get_session(session.session_id)
    assert loaded is not None
    assert loaded.session_id == session.session_id
    assert loaded.events[0].event_id == event.event_id
    assert loaded.events[0].code == event.code

    raw = db_path.read_bytes()
    for secret in (b"top-secret", b"hunter2", b"pw123", b"super-secret"):
        assert secret not in raw
    assert b"REDACTED" in raw

    summaries = repository.list_sessions()
    assert len(summaries) == 1
    summary = summaries[0]
    assert isinstance(summary, SessionSummary)
    assert summary.session_id == session.session_id
    assert summary.protocol == "mpegts_http"
    assert summary.observation_count == 1
    assert "top-secret" not in summary.source_redacted
    assert repository.list_sessions(query="mpegts") == summaries
    assert repository.list_sessions(query="no-such-session") == []
    assert repository.list_sessions(limit=0) == []

    events = EventRepository(database).list_events(session.session_id, code=DiagnosticCode.TS_CONTINUITY_GAP.value)
    assert len(events) == 1
    assert events[0]["event_id"] == event.event_id
    assert EventRepository(database).list_events(session.session_id, severity="critical") == []
    assert isinstance(FindingRepository(database).list_findings(session.session_id), list)

    assert repository.delete(session.session_id) is True
    assert repository.delete(session.session_id) is False
    assert repository.get_report(session.session_id) is None
    assert repository.get_session(session.session_id) is None
    database.close()


def test_sessions_upsert_and_memory_database():
    database = Database(":memory:")
    database.initialize()
    repository = SessionRepository(database)
    session, _ = _session()
    repository.save_session(session)
    repository.save_session(session)
    assert len(repository.list_sessions()) == 1
    assert repository.list_sessions()[0].session_id == session.session_id
    assert database.schema_version() == 1
    database.close()


def test_storage_errors_are_explicit(tmp_path):
    database = Database(tmp_path / "db.sqlite3")
    with pytest.raises(DatabaseError):
        database.schema_version()

    with pytest.raises(DatabaseError):
        database.initialize()
        # A newer schema version must be rejected rather than silently misread.
        with database.connect() as conn:
            conn.execute("UPDATE schema_meta SET value = '999' WHERE key = 'schema_version'")
        database.initialize()


def test_saved_report_is_valid_json(tmp_path):
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    repository = SessionRepository(database)
    session, _ = _session()
    repository.save_session(session)
    with database.connect() as conn:
        row = conn.execute("SELECT report_json FROM sessions").fetchone()
    report = json.loads(row["report_json"])
    assert report["report_type"] == "stream_diagnoser.session"
