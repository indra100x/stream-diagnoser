#!/usr/bin/env python3
"""Compare source and receiver captures with alignment and fault isolation."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.comparison.workflow import compare_capture_files  # noqa: E402
from core.utils.validation import redact_text  # noqa: E402
from reports.export import _json_default  # noqa: E402


def _check_file(raw: str) -> Path | None:
    path = Path(raw).expanduser()
    if not path.exists() or not path.is_file():
        print(f"Capture not found or not a file: {path}", file=sys.stderr)
        return None
    return path.resolve()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare two captures and isolate fault domain")
    parser.add_argument("source", help="Source-side reference capture path")
    parser.add_argument("receiver", help="Receiver-side capture path")
    parser.add_argument("--session-id", default=None)
    parser.add_argument("--output", type=Path, default=None, help="Write redacted JSON comparison report")
    parser.add_argument("--no-media", action="store_true", help="Skip media probe/decode/audio/video/bitrate checks")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    source_path = _check_file(args.source)
    receiver_path = _check_file(args.receiver)
    if source_path is None or receiver_path is None:
        return 2
    try:
        payload = compare_capture_files(
            source_path,
            receiver_path,
            session_id=args.session_id,
            media_enabled=not args.no_media,
        )
    except Exception as exc:  # noqa: BLE001 - CLI must report sanitized failure
        print(f"Comparison failed: {redact_text(str(exc))}", file=sys.stderr)
        return 1
    comparison = payload["comparison"]
    alignment = payload["alignment"]
    session_id = payload["session_id"]
    text = json.dumps(payload, indent=2, default=_json_default)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.output.with_name(args.output.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(args.output)
    if not args.quiet:
        print(f"Session: {session_id}")
        print(f"Comparison status: {comparison['status']}")
        print(f"Fault domain: {comparison['fault_domain']}")
        band = comparison.get("confidence_band") or "inconclusive"
        print(f"Hypothesis: {comparison['hypothesis_code']} [{band}]")
        print(f"Alignment: {alignment['quality']} (confidence {alignment['confidence']:.2f})")
        if args.output:
            print(f"JSON report: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
