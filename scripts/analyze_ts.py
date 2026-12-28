#!/usr/bin/env python3
"""Offline MPEG-TS analysis harness (Phase 2)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.analyzers.mpegts import TSConfig, analyze_ts_file  # noqa: E402
from core.analyzers.mpegts.timestamps import TimestampConfig  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze an MPEG-TS capture without launching the GUI")
    parser.add_argument("capture", type=Path)
    parser.add_argument("--json", action="store_true", help="Print full JSON summary")
    parser.add_argument("--pts-gap", type=float, default=0.5)
    parser.add_argument("--pcr-gap", type=float, default=1.0)
    parser.add_argument("--av-offset", type=float, default=0.5)
    args = parser.parse_args()
    if not args.capture.exists():
        print(f"Capture not found: {args.capture}", file=sys.stderr)
        return 2
    config = TSConfig(
        timestamps=TimestampConfig(
            pts_gap_seconds=args.pts_gap,
            pcr_gap_seconds=args.pcr_gap,
            av_offset_tolerance_seconds=args.av_offset,
        )
    )
    result = analyze_ts_file(args.capture, config)
    summary = result.to_summary_dict()
    if args.json:
        print(json.dumps(summary, indent=2, default=str))
    else:
        print(f"Packets: {result.packets_total} ({result.bytes_total} bytes, null={result.null_packets})")
        print(f"Sync losses: {len(result.sync_losses)}  Truncated: {len(result.truncated_packets)}  TEI: {result.tei_packet_count}")
        print(f"Continuity issues: {len(result.continuity_issues)} {result.continuity_summary}")
        print(f"PSI errors: {len(result.psi_errors)}  PAT present: {result.pat is not None}  PMTs: {len(result.pmts)}")
        print(f"PES malformed: {len(result.pes_malformed)}  PES boundaries: {result.pes_summary.get('pes_packet_boundaries')}")
        print(f"Timestamp issues: {len(result.timestamp_issues)} {result.timestamp_summary}")
        print("PIDs:")
        for pid, stats in sorted(result.pid_stats.items()):
            print(f"  PID {pid:#06x}: packets={stats.packets} kind={stats.stream_kind} type={stats.stream_type}")
        if result.continuity_issues:
            print("First continuity issues:")
            for issue in result.continuity_issues[:10]:
                print(f"  PID {issue.pid:#06x} {issue.kind}: expected={issue.expected} actual={issue.actual} offset={issue.offset}")
        if result.timestamp_issues:
            print("First timestamp issues:")
            for issue in result.timestamp_issues[:10]:
                print(f"  PID {issue.pid:#06x} {issue.kind}: {issue.detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
