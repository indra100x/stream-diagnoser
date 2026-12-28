#!/usr/bin/env python3
"""Environment audit script for Stream Diagnoser (Phase 0)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.utils.environment import collect_environment_report, report_to_markdown  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Stream Diagnoser runtime environment")
    parser.add_argument("--json", action="store_true", help="Print JSON report")
    parser.add_argument("--markdown", action="store_true", help="Print Markdown report")
    parser.add_argument("--output", type=Path, help="Write report to file")
    args = parser.parse_args()

    report = collect_environment_report()
    if args.markdown:
        text = report_to_markdown(report)
    else:
        text = json.dumps(report.to_dict(), indent=2)
    if args.output:
        args.output.write_text(text + ("\n" if not text.endswith("\n") else ""), encoding="utf-8")
    else:
        print(text)
    return 0 if report.python_ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
