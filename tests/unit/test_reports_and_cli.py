from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from core.engine import SessionManager
from core.models import CapturePoint, CaptureRole, DiagnosticCode, DiagnosticEvent, Severity
from core.utils.validation import Redactor
from reports.export import build_report, export_session_reports, render_report_html


def _session(tmp_path: Path):
    manager = SessionManager()
    session = manager.create_session(
        source="https://example.com/live.ts?token=secret-token",
        mode="offline",
        protocol="mpegts_http",
        scheme="https",
    )
    session.stream.source = "https://user:password@example.com/live.ts?token=secret-token&quality=high"
    session.metrics["note"] = "Authorization: Bearer super-secret"
    cp = CapturePoint(
        session_id=session.session_id,
        role=CaptureRole.RECEIVER_PRIMARY,
        host_label="lab",
        capture_method="test",
        source_identifier="https://user:password@example.com/live.ts?token=secret-token&quality=high",
    )
    manager.attach_capture_point(session.session_id, cp)
    event = DiagnosticEvent.create(
        session_id=session.session_id,
        code=DiagnosticCode.TS_CONTINUITY_GAP,
        severity=Severity.WARNING,
        description="Continuity gap on PID 256 near <script>alert(1)</script>",
        detector="test.detector",
        pid=256,
        evidence={"source": "https://example.com/live.ts?token=secret-token", "authorization": "Bearer abc"},
    )
    session.events.append(event)
    return session, event


def test_report_json_and_html_are_redacted_self_contained_and_safe(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    session, event = _session(tmp_path)
    report = build_report(session)
    serialized = json.dumps(report)
    assert "secret-token" not in serialized
    assert "super-secret" not in serialized
    assert "password" not in serialized
    assert "Bearer abc" not in serialized
    assert "REDACTED" in serialized
    assert report["summary"]["observation_count"] == 1
    assert report["observations"][0]["event_id"] == event.event_id
    html = render_report_html(report)
    assert html.startswith("<!doctype html>")
    assert "<link" not in html.lower() and "@import" not in html and "url(" not in html
    assert "<img" not in html.lower() and "<script src" not in html.lower()
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert '<script id="report-data" type="application/json">' in html
    assert "secret-token" not in html

    json_path = tmp_path / "report.json"
    html_path = tmp_path / "report.html"
    outputs = export_session_reports(session, json_path=json_path, html_path=html_path)
    assert set(outputs) == {"json", "html"}
    assert json_path.exists() and html_path.exists()
    loaded = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded["report_type"] == "stream_diagnoser.session"
    assert loaded["redaction_applied"] is True
    assert session.events[0].event_id == event.event_id


def test_html_embedded_json_cannot_break_out_of_script_tag():
    session = SessionManager().create_session(source="file:///tmp/x.ts", mode="offline", protocol="file")
    event = DiagnosticEvent.create(
        session_id=session.session_id,
        code=DiagnosticCode.TS_SYNC_LOSS,
        severity=Severity.WARNING,
        description="</script><script>window.pwned=1</script> & test",
        detector="test",
    )
    session.events.append(event)
    html = render_report_html(build_report(session, redactor=Redactor(extra_secrets=["pwned-secret"])))
    assert "</script><script>window.pwned=1</script>" not in html
    assert "\\u003c/script\\u003e" in html


def test_learning_cli_list_lesson_lab_explain_and_progress(tmp_path):
    script = Path(__file__).resolve().parents[2] / "scripts" / "learning_info.py"
    progress = tmp_path / "progress.json"

    listed = subprocess.run([sys.executable, str(script), "--list", "--json"], capture_output=True, text=True, timeout=30)
    assert listed.returncode == 0, listed.stderr
    data = json.loads(listed.stdout)
    assert data["lesson_count"] == 16 and data["module_count"] == 8 and data["lab_count"] == 7

    lab = subprocess.run([sys.executable, str(script), "--lab", "lab.continuity_counters", "--json"], capture_output=True, text=True, timeout=30)
    assert lab.returncode == 0, lab.stderr
    lab_data = json.loads(lab.stdout)
    assert lab_data["simulated"] is True and "SIMULATED" in lab_data["label"]

    explain = subprocess.run([sys.executable, str(script), "--explain", "TS_SYNC_LOSS", "--depth", "technical", "--json"], capture_output=True, text=True, timeout=30)
    assert explain.returncode == 0, explain.stderr
    exp = json.loads(explain.stdout)
    assert exp["event_ids"] == [] and exp["measured_values"] == {} and exp["concept_ids"]

    lesson = subprocess.run(
        [sys.executable, str(script), "--lesson", "lesson.foundations.streaming-media"],
        capture_output=True, text=True, timeout=30,
    )
    assert lesson.returncode == 0, lesson.stderr
    assert lesson.stdout.startswith("# What is a media stream?")
    assert "**Answer:**" not in lesson.stdout

    record = subprocess.run(
        [sys.executable, str(script), "--progress-path", str(progress), "--start", "lesson.foundations.streaming-media",
         "--record", "lesson.foundations.streaming-media:check.foundations.units:1", "--json"],
        capture_output=True, text=True, timeout=30,
    )
    assert record.returncode == 0, record.stderr
    record_data = json.loads(record.stdout)
    assert record_data["summary"]["attempts_correct"] == 1
    assert progress.exists()
    reset = subprocess.run(
        [sys.executable, str(script), "--progress-path", str(progress), "--reset-progress", "--json"],
        capture_output=True, text=True, timeout=30,
    )
    assert reset.returncode == 0, reset.stderr
    assert not progress.exists()

    bad = subprocess.run([sys.executable, str(script), "--lesson", "missing"], capture_output=True, text=True, timeout=30)
    assert bad.returncode == 1
