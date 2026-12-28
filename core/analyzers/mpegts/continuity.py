from __future__ import annotations

import hashlib
from dataclasses import dataclass

from core.analyzers.mpegts.packet_parser import PID_NULL, TSPacket


@dataclass
class ContinuityIssue:
    pid: int
    kind: str  # gap | duplicate | repeat | discontinuity
    offset: int
    packet_index: int
    expected: int | None
    actual: int
    missing_packets: int = 0
    duplicate_allowed: bool = True
    detail: str = ""
    previous_payload_hash: str | None = None
    current_payload_hash: str | None = None


class ContinuityTracker:
    """Continuity counter analysis following MPEG-TS rules.

    Rules implemented:
    - Counters advance by 1 (mod 16) only for packets that carry payload.
    - Adaptation-only packets do not advance the expected counter.
    - A single repeated counter with identical payload is a legitimate duplicate
      (recorded, not counted as loss).
    - A repeated counter with different or missing payload is suspicious.
    - Gaps are recorded with the exact missing count and packet offset.
    - transport_error_indicator and discontinuity_indicator reset tracking
      instead of producing false packet-loss claims.
    - Null PID (0x1FFF) is ignored.
    """

    def __init__(self, max_issues: int = 2000) -> None:
        self._last_cc: dict[int, int] = {}
        self._last_payload_hash: dict[int, bytes] = {}
        self._duplicate_streak: dict[int, int] = {}
        self._bad_tei_pids: set[int] = set()
        self._max_issues = max_issues
        self.issues: list[ContinuityIssue] = []
        self.discontinuity_resets: list[dict] = []
        self.tei_counts: dict[int, int] = {}
        self.issues_dropped = 0

    @staticmethod
    def _payload_hash(packet: TSPacket) -> str:
        digest = hashlib.blake2b(packet.payload, digest_size=8).digest()
        return digest.hex()

    def _record(self, issue: ContinuityIssue) -> None:
        if len(self.issues) < self._max_issues:
            self.issues.append(issue)
        else:
            self.issues_dropped += 1

    def reset_pid(self, pid: int) -> None:
        self._last_cc.pop(pid, None)
        self._last_payload_hash.pop(pid, None)
        self._duplicate_streak.pop(pid, None)

    def feed(self, packet: TSPacket) -> None:
        pid = packet.pid
        if pid == PID_NULL:
            return
        if packet.transport_error_indicator:
            self.tei_counts[pid] = self.tei_counts.get(pid, 0) + 1
            self.reset_pid(pid)
            self._bad_tei_pids.add(pid)
            return
        self._bad_tei_pids.discard(pid)

        if packet.adaptation is not None and packet.adaptation.discontinuity_indicator:
            self.reset_pid(pid)
            self.discontinuity_resets.append(
                {
                    "pid": pid,
                    "offset": packet.offset,
                    "packet_index": packet.packet_index,
                    "continuity_counter": packet.continuity_counter,
                }
            )
            self._record(
                ContinuityIssue(
                    pid=pid,
                    kind="discontinuity",
                    offset=packet.offset,
                    packet_index=packet.packet_index,
                    expected=None,
                    actual=packet.continuity_counter,
                    detail="adaptation_field discontinuity_indicator set",
                )
            )
            if not packet.has_payload:
                return

        if not packet.has_payload:
            # Adaptation-only (or reserved) packets do not advance continuity.
            return

        cc = packet.continuity_counter
        payload_hash_bytes = hashlib.blake2b(packet.payload, digest_size=8).digest()
        payload_hash_hex = payload_hash_bytes.hex()

        if pid not in self._last_cc:
            self._last_cc[pid] = cc
            self._last_payload_hash[pid] = payload_hash_bytes
            self._duplicate_streak[pid] = 0
            return

        last_cc = self._last_cc[pid]
        expected = (last_cc + 1) & 0x0F
        if cc == expected:
            self._last_cc[pid] = cc
            self._last_payload_hash[pid] = payload_hash_bytes
            self._duplicate_streak[pid] = 0
            return
        if cc == last_cc:
            streak = self._duplicate_streak.get(pid, 0) + 1
            self._duplicate_streak[pid] = streak
            identical = self._last_payload_hash.get(pid) == payload_hash_bytes
            if identical and streak == 1:
                self._record(
                    ContinuityIssue(
                        pid=pid,
                        kind="duplicate",
                        offset=packet.offset,
                        packet_index=packet.packet_index,
                        expected=expected,
                        actual=cc,
                        duplicate_allowed=True,
                        detail="same continuity counter with identical payload (allowed duplicate packet)",
                        previous_payload_hash=self._last_payload_hash[pid].hex(),
                        current_payload_hash=payload_hash_hex,
                    )
                )
            else:
                detail = (
                    "repeated continuity counter more than once"
                    if identical
                    else "repeated continuity counter with different payload"
                )
                self._record(
                    ContinuityIssue(
                        pid=pid,
                        kind="repeat",
                        offset=packet.offset,
                        packet_index=packet.packet_index,
                        expected=expected,
                        actual=cc,
                        duplicate_allowed=False,
                        detail=detail,
                        previous_payload_hash=self._last_payload_hash[pid].hex(),
                        current_payload_hash=payload_hash_hex,
                    )
                )
                self._last_payload_hash[pid] = payload_hash_bytes
            # Expected counter remains last_cc (does not advance for duplicate).
            return

        delta = (cc - last_cc) & 0x0F
        missing = delta - 1
        self._record(
            ContinuityIssue(
                pid=pid,
                kind="gap",
                offset=packet.offset,
                packet_index=packet.packet_index,
                expected=expected,
                actual=cc,
                missing_packets=missing,
                duplicate_allowed=False,
                detail=f"continuity counter jumped from {last_cc} to {cc}; {missing} payload packet(s) missing",
                previous_payload_hash=self._last_payload_hash[pid].hex(),
                current_payload_hash=payload_hash_hex,
            )
        )
        self._last_cc[pid] = cc
        self._last_payload_hash[pid] = payload_hash_bytes
        self._duplicate_streak[pid] = 0

    def summary(self) -> dict:
        gaps = [i for i in self.issues if i.kind == "gap"]
        duplicates = [i for i in self.issues if i.kind == "duplicate"]
        repeats = [i for i in self.issues if i.kind == "repeat"]
        discontinuities = [i for i in self.issues if i.kind == "discontinuity"]
        return {
            "continuity_gap_events": len(gaps),
            "continuity_missing_packets": sum(i.missing_packets for i in gaps),
            "continuity_duplicate_events": len(duplicates),
            "continuity_repeat_events": len(repeats),
            "discontinuity_indicator_events": len(discontinuities),
            "tei_counts": dict(self.tei_counts),
            "issues_dropped": self.issues_dropped,
        }
