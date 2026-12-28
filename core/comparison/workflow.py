from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.analyzers.mpegts import TSConfig, analyze_ts_file
from core.comparison.alignment import align_ts_results
from core.comparison.fault_isolation import CaptureObservation, compare_captures
from core.comparison.manifest import build_capture_manifest, single_vantage_guidance
from core.engine import EventBus, Orchestrator, SessionManager
from core.engine.defaults import default_modules
from core.models.capture_point import CapturePoint, CaptureRole
from core.utils.validation import Redactor


@dataclass(frozen=True)
class CaptureDiagnosis:
    capture_point: CapturePoint
    events: list[Any]
    checks_completed: list[str]
    checks_not_analyzed: dict[str, str]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def diagnose_capture_file(
    path: str | Path,
    role: CaptureRole = CaptureRole.RECEIVER_PRIMARY,
    *,
    media_enabled: bool = True,
) -> CaptureDiagnosis:
    capture_path = Path(path).expanduser()
    if not capture_path.exists() or not capture_path.is_file():
        raise ValueError(f"Capture not found or not a file: {capture_path.name}")
    capture_path = capture_path.resolve()
    manager = SessionManager()
    bus = EventBus()
    orchestrator = Orchestrator(manager, bus)
    for module in default_modules():
        if not media_enabled and module.name in ("media.probe", "media.audio", "media.video", "media.bitrate"):
            continue
        orchestrator.register_module(module)
    source = str(capture_path)
    session = manager.create_session(
        source=source,
        mode="offline",
        protocol="file",
        scheme="file",
        is_local=True,
        config={"acquisition": {"allow_local": True}, "media": {"probe_timeout_s": 30.0}},
    )
    capture_point = CapturePoint(
        session_id=session.session_id,
        role=role,
        host_label=role.value,
        capture_method="offline_file_analysis",
        source_identifier=source,
        artifact_path=source,
        artifact_sha256=_sha256(capture_path),
        byte_count=capture_path.stat().st_size,
        protocol="file",
    )
    manager.attach_capture_point(session.session_id, capture_point)
    result = orchestrator.run_session(session.session_id, acquire=False)
    if result.session.error:
        raise ValueError(f"Diagnosis failed for {capture_path.name}: {result.session.error}")
    return CaptureDiagnosis(
        capture_point=capture_point,
        events=list(result.session.events),
        checks_completed=list(result.session.checks_completed),
        checks_not_analyzed=dict(result.session.checks_not_analyzed),
    )


def compare_capture_files(
    source_path: str | Path,
    receiver_path: str | Path,
    *,
    session_id: str | None = None,
    media_enabled: bool = True,
) -> dict[str, Any]:
    """Diagnose two local captures, align them, and return a redacted comparison report."""
    session_id = session_id or f"compare-{uuid.uuid4()}"
    source_capture = Path(source_path).expanduser()
    receiver_capture = Path(receiver_path).expanduser()
    source_diag = diagnose_capture_file(source_capture, CaptureRole.SOURCE_REFERENCE, media_enabled=media_enabled)
    receiver_diag = diagnose_capture_file(receiver_capture, CaptureRole.RECEIVER_PRIMARY, media_enabled=media_enabled)
    ts_a = analyze_ts_file(source_capture.resolve(), TSConfig())
    ts_b = analyze_ts_file(receiver_capture.resolve(), TSConfig())

    source_cp = CapturePoint.from_dict(
        {**source_diag.capture_point.to_dict(), "session_id": session_id, "capture_id": f"{session_id}-source"}
    )
    receiver_cp = CapturePoint.from_dict(
        {**receiver_diag.capture_point.to_dict(), "session_id": session_id, "capture_id": f"{session_id}-receiver"}
    )
    alignment = align_ts_results(
        ts_a,
        ts_b,
        capture_a_id=source_cp.capture_id,
        capture_b_id=receiver_cp.capture_id,
    )
    source_obs = CaptureObservation.from_capture_point(
        source_cp,
        events=source_diag.events,
        checks_completed=source_diag.checks_completed,
        checks_not_analyzed=source_diag.checks_not_analyzed,
    )
    receiver_obs = CaptureObservation.from_capture_point(
        receiver_cp,
        events=receiver_diag.events,
        checks_completed=receiver_diag.checks_completed,
        checks_not_analyzed=receiver_diag.checks_not_analyzed,
    )
    comparison = compare_captures([source_obs, receiver_obs], alignment=alignment)
    manifest = build_capture_manifest([source_cp, receiver_cp], session_id=session_id)
    guidance = single_vantage_guidance([source_cp, receiver_cp])
    from reports.export import REPORT_SCHEMA_VERSION

    payload = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_type": "stream_diagnoser.comparison",
        "session_id": session_id,
        "redaction_applied": True,
        "comparison": comparison.to_dict(),
        "finding": comparison.to_finding(session_id).to_dict(),
        "alignment": alignment.to_dict(),
        "manifest": manifest,
        "single_vantage_guidance": guidance,
        "captures": {
            "source": {
                "capture_id": source_cp.capture_id,
                "checks_completed": source_diag.checks_completed,
                "checks_not_analyzed": source_diag.checks_not_analyzed,
                "event_count": len(source_diag.events),
            },
            "receiver": {
                "capture_id": receiver_cp.capture_id,
                "checks_completed": receiver_diag.checks_completed,
                "checks_not_analyzed": receiver_diag.checks_not_analyzed,
                "event_count": len(receiver_diag.events),
            },
        },
    }
    return Redactor().mapping(payload)
