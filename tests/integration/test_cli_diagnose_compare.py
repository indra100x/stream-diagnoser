from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.fixtures.media_generator import ffmpeg_available, generate_media_fixtures

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="ffmpeg/ffprobe not available")

ROOT = Path(__file__).resolve().parents[2]
DIAGNOSE = ROOT / "scripts" / "diagnose.py"
COMPARE = ROOT / "scripts" / "compare.py"


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    return generate_media_fixtures(tmp_path_factory.mktemp("cli_fixtures"))


def test_diagnose_cli_exports_redacted_json_and_html_for_local_capture(media, tmp_path):
    json_path = tmp_path / "reports" / "diagnose.json"
    html_path = tmp_path / "reports" / "diagnose.html"
    proc = subprocess.run(
        [
            sys.executable, str(DIAGNOSE), str(media["clean_ts"]),
            "--output", str(json_path), "--html", str(html_path),
            "--session-id", "cli-diagnose", "--no-media", "--quiet",
        ],
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == ""
    assert json_path.exists() and html_path.exists()
    report = json.loads(json_path.read_text(encoding="utf-8"))
    assert report["report_type"] == "stream_diagnoser.session"
    assert report["schema_version"] == "1.0"
    assert report["summary"]["session_id"] == "cli-diagnose"
    assert report["summary"]["state"] == "completed"
    assert report["summary"]["observation_count"] >= 1
    assert report["redaction_applied"] is True
    codes = {event["code"] for event in report["observations"]}
    assert "MEDIA_TRACK_DISCOVERY" not in codes  # --no-media
    assert "TS_AV_OFFSET" in codes or "TS_PTS_GAP" in codes or "TS_SYNC_LOSS" in codes or "TS_CONTINUITY_GAP" in codes
    assert "transport.sync" in report["session"]["checks_completed"]
    assert "timestamps.pts" in report["session"]["checks_completed"]
    html = html_path.read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>")
    assert '<script id="report-data" type="application/json">' in html
    assert "<link" not in html.lower() and "https://" not in html  # self-contained

    full_json = tmp_path / "full.json"
    full = subprocess.run(
        [
            sys.executable, str(DIAGNOSE), str(media["clean_ts"]),
            "--output", str(full_json), "--session-id", "cli-full", "--quiet",
        ],
        capture_output=True, text=True, timeout=90,
    )
    assert full.returncode == 0, full.stderr
    full_report = json.loads(full_json.read_text(encoding="utf-8"))
    assert any(check.startswith("media.probe") for check in full_report["session"]["checks_completed"])
    assert any(check.startswith("audio.") for check in full_report["session"]["checks_completed"])
    assert any(check.startswith("video.") for check in full_report["session"]["checks_completed"])
    assert full_report["session"]["health_report"] is not None


def test_diagnose_cli_error_exit_codes_and_local_source_gate(tmp_path):
    missing = subprocess.run(
        [sys.executable, str(DIAGNOSE), str(tmp_path / "missing.ts"), "--quiet"],
        capture_output=True, text=True, timeout=30,
    )
    assert missing.returncode == 2
    assert "not found" in missing.stderr.lower()

    rejected = subprocess.run(
        [sys.executable, str(DIAGNOSE), "http://127.0.0.1/secret.ts?token=abc", "--quiet"],
        capture_output=True, text=True, timeout=30,
    )
    assert rejected.returncode == 3
    assert "abc" not in rejected.stderr
    assert "local/private network sources are disabled by default" in rejected.stderr.lower()


def test_compare_cli_outputs_alignment_and_fault_isolation(media, tmp_path):
    output = tmp_path / "compare.json"
    proc = subprocess.run(
        [
            sys.executable, str(COMPARE), str(media["clean_ts"]), str(media["clean_ts"]),
            "--session-id", "cli-compare", "--output", str(output), "--no-media", "--quiet",
        ],
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["report_type"] == "stream_diagnoser.comparison"
    assert data["session_id"] == "cli-compare"
    assert data["alignment"]["quality"] in {
        "packet_aligned", "timestamp_aligned", "approximate", "inconclusive"
    }
    assert "source" in data["captures"] and "receiver" in data["captures"]
    assert data["captures"]["source"]["event_count"] >= 0
    assert data["comparison"]["fault_domain"] in {
        "source_or_upstream", "between_capture_points", "decoder_or_player", "inconclusive"
    }
    assert data["comparison"]["hypothesis_code"]
    assert data["finding"]["hypothesis_code"] == data["comparison"]["hypothesis_code"]
    assert "warnings" in data["comparison"]
    assert data["single_vantage_guidance"]["limitation"]
    assert data["single_vantage_guidance"]["options"]
    assert "captures" in data["manifest"]
    assert data["manifest"]["comparison_limitations"]
    # Identical packets should be aligned; this fixture may still contain a source timing observation.
    assert data["alignment"]["compared_anchors"] > 0
    assert data["alignment"]["quality"] == "packet_aligned"
