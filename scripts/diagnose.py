#!/usr/bin/env python3
"""Offline/live full stream diagnosis from the command line."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.engine import EventBus, Orchestrator, SessionManager  # noqa: E402
from core.engine.defaults import default_modules  # noqa: E402
from core.models.capture_point import CapturePoint, CaptureRole  # noqa: E402
from core.protocols.registry import create_default_registry  # noqa: E402
from core.utils.validation import ValidationError, redact_text, validate_source  # noqa: E402
from reports.export import build_report, export_session_reports, report_to_json  # noqa: E402


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _merge_dicts(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_dicts(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_config(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("--config JSON must be an object")
    return data


def _select_modules(orchestrator: Orchestrator, *, no_media: bool) -> None:
    for module in default_modules():
        if no_media and module.name in ("media.probe", "media.audio", "media.video", "media.bitrate"):
            continue
        orchestrator.register_module(module)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run full stream diagnosis and export reports")
    parser.add_argument("source", help="Local capture path or stream URL")
    parser.add_argument("--session-id", default=None)
    parser.add_argument("--output", type=Path, default=None, help="Write redacted JSON report")
    parser.add_argument("--html", type=Path, default=None, help="Write self-contained HTML report")
    parser.add_argument("--config", type=Path, default=None, help="Optional JSON config override")
    parser.add_argument("--allow-local", action="store_true", help="Explicitly allow local/private network targets")
    parser.add_argument("--no-media", action="store_true", help="Skip media probe/decode/audio/video/bitrate checks")
    parser.add_argument("--quiet", action="store_true", help="Do not print a human summary")
    args = parser.parse_args(argv)

    raw = args.source.strip()
    parts = urlsplit(raw)
    scheme = parts.scheme.lower()
    is_file_uri = scheme == "file"
    is_url = bool(scheme) and not is_file_uri and len(scheme) > 1
    local_file = not is_url
    if is_file_uri:
        from urllib.parse import unquote

        path = Path(unquote(parts.path)).expanduser()
    else:
        path = Path(raw).expanduser()
    if local_file and not path.exists():
        print(f"Capture not found: {path}", file=sys.stderr)
        return 2
    if local_file and not path.is_file():
        print(f"Capture is not a regular file: {path}", file=sys.stderr)
        return 2
    allow_local = args.allow_local or local_file
    try:
        if local_file:
            source = str(path.resolve())
            validate_source(source, allow_local=True)
        else:
            source = validate_source(raw, allow_local=allow_local)
    except ValidationError as exc:
        print(f"Source rejected: {redact_text(str(exc))}", file=sys.stderr)
        return 3
    try:
        user_config = _load_config(args.config)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Could not load config: {redact_text(str(exc))}", file=sys.stderr)
        return 2

    protocol = "file" if local_file else (parts.scheme.lower() or "unknown")
    config = _merge_dicts(
        {"acquisition": {"allow_local": allow_local}, "media": {"probe_timeout_s": 30.0}},
        user_config,
    )
    manager = SessionManager()
    bus = EventBus()
    orchestrator = Orchestrator(manager, bus)
    registry = create_default_registry()
    for adapter in registry.adapters:
        orchestrator.register_adapter(adapter)
    _select_modules(orchestrator, no_media=args.no_media)

    capture_points: list[CapturePoint] = []
    session = manager.create_session(
        source=source,
        mode="offline" if local_file else "live",
        protocol=protocol,
        scheme=parts.scheme.lower() if is_url else "file",
        is_local=local_file,
        session_id=args.session_id,
        config=config,
    )
    if local_file:
        capture_points.append(
            CapturePoint(
                session_id=session.session_id,
                role=CaptureRole.RECEIVER_PRIMARY,
                host_label="local",
                capture_method="offline_file_analysis",
                source_identifier=source,
                artifact_path=str(path.resolve()),
                artifact_sha256=_sha256(path),
                byte_count=path.stat().st_size,
                protocol="file",
                stream_metadata={"container_hint": "mpegts" if path.suffix.lower() in (".ts", ".m2ts", ".mts") else None},
            )
        )
    else:
        capture_points.append(
            CapturePoint(
                session_id=session.session_id,
                role=CaptureRole.RECEIVER_PRIMARY,
                host_label="local",
                capture_method="cli_acquisition",
                source_identifier=source,
                protocol=protocol,
            )
        )
    for cp in capture_points:
        manager.attach_capture_point(session.session_id, cp)

    result = orchestrator.run_session(session.session_id)
    report_data = export_session_reports(
        result.session,
        json_path=args.output,
        html_path=args.html,
    )
    status = result.session.state.value
    if not args.quiet:
        if "json" in report_data:
            report = json.loads(report_data["json"])
        else:
            report = json.loads(report_to_json(build_report(result.session)))
        summary = report.get("summary", {})
        score = summary.get("health_score")
        score_text = "unknown" if score is None else f"{score:.1f}/100 ({summary.get('health_band')})"
        print(f"Session: {result.session.session_id}  State: {status}")
        print(f"Observations: {summary.get('observation_count')}  Findings: {summary.get('finding_count')}  Health: {score_text}")
        for finding in report.get("findings", []):
            print(f"  Hypothesis [{finding.get('confidence_band')}]: {finding.get('hypothesis_code')}")
        if result.session.error:
            print(f"Error: {redact_text(result.session.error)}", file=sys.stderr)
        if args.output:
            print(f"JSON report: {args.output}")
        if args.html:
            print(f"HTML report: {args.html}")
    if result.session.state.value == "completed":
        return 0
    if result.session.error:
        print(f"Diagnosis failed: {redact_text(result.session.error)}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
