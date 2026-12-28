from __future__ import annotations

import hashlib
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from core.analyzers.mpegts.continuity import ContinuityIssue, ContinuityTracker
from core.analyzers.mpegts.packet_parser import (
    TSFramer,
    TSPacket,
)
from core.analyzers.mpegts.pes import PESHeader, PESMalformed, PESParser
from core.analyzers.mpegts.psi import PATInfo, PMTInfo, PSIAnalyzer, PSIError
from core.analyzers.mpegts.timestamps import (
    TimestampAnalyzer,
    TimestampConfig,
    TimestampIssue,
    TimestampSample,
    classify_stream_type,
)


@dataclass
class PIDStats:
    pid: int
    packets: int = 0
    payload_packets: int = 0
    bytes: int = 0
    first_offset: int | None = None
    last_offset: int | None = None
    stream_type: int | None = None
    stream_kind: str = "unknown"
    pcr_packets: int = 0
    tei_packets: int = 0

    def to_dict(self) -> dict:
        return {
            "pid": self.pid,
            "packets": self.packets,
            "payload_packets": self.payload_packets,
            "bytes": self.bytes,
            "first_offset": self.first_offset,
            "last_offset": self.last_offset,
            "stream_type": self.stream_type,
            "stream_kind": self.stream_kind,
            "pcr_packets": self.pcr_packets,
            "tei_packets": self.tei_packets,
        }


@dataclass
class PacketFingerprint:
    offset: int
    packet_index: int
    pid: int
    pusi: bool
    continuity_counter: int
    payload_hash: str
    pts: int | None = None
    dts: int | None = None

    def to_dict(self) -> dict:
        return {
            "offset": self.offset,
            "packet_index": self.packet_index,
            "pid": self.pid,
            "pusi": self.pusi,
            "continuity_counter": self.continuity_counter,
            "payload_hash": self.payload_hash,
            "pts": self.pts,
            "dts": self.dts,
        }


@dataclass
class TSAnalysisResult:
    packets_total: int = 0
    bytes_total: int = 0
    null_packets: int = 0
    sync_losses: list = field(default_factory=list)
    truncated_packets: list = field(default_factory=list)
    parse_issues: list = field(default_factory=list)
    tei_packets: list[dict] = field(default_factory=list)
    tei_packet_count: int = 0
    discontinuity_indicator_count: int = 0
    continuity_issues: list[ContinuityIssue] = field(default_factory=list)
    continuity_summary: dict = field(default_factory=dict)
    discontinuity_resets: list[dict] = field(default_factory=list)
    psi_errors: list[PSIError] = field(default_factory=list)
    pat: PATInfo | None = None
    pmts: dict[int, PMTInfo] = field(default_factory=dict)
    psi_summary: dict = field(default_factory=dict)
    pes_malformed: list[PESMalformed] = field(default_factory=list)
    pes_summary: dict = field(default_factory=dict)
    pes_headers: list[PESHeader] = field(default_factory=list)
    timestamp_issues: list[TimestampIssue] = field(default_factory=list)
    timestamp_summary: dict = field(default_factory=dict)
    timestamp_samples: dict[int, list[TimestampSample]] = field(default_factory=dict)
    pcr_samples: dict[int, list[dict]] = field(default_factory=dict)
    pid_stats: dict[int, PIDStats] = field(default_factory=dict)
    packet_fingerprints: list[PacketFingerprint] = field(default_factory=list)
    stream_types_by_pid: dict[int, int] = field(default_factory=dict)
    framer_summary: dict = field(default_factory=dict)
    arrival_start: float | None = None
    arrival_end: float | None = None
    wall_duration_seconds: float | None = None
    media_duration_seconds: float | None = None
    issues_dropped: dict[str, int] = field(default_factory=dict)
    max_fingerprints: int = 5000

    @property
    def pids(self) -> list[int]:
        return sorted(self.pid_stats.keys())

    def active_media_pids(self) -> list[int]:
        return [
            pid
            for pid, stats in self.pid_stats.items()
            if stats.stream_kind in ("audio", "video") and stats.packets > 0
        ]

    def to_summary_dict(self) -> dict:
        return {
            "packets_total": self.packets_total,
            "bytes_total": self.bytes_total,
            "null_packets": self.null_packets,
            "sync_losses": len(self.sync_losses),
            "truncated_packets": len(self.truncated_packets),
            "parse_issue_count": len(self.parse_issues),
            "tei_packet_count": self.tei_packet_count,
            "discontinuity_indicator_count": self.discontinuity_indicator_count,
            "continuity_summary": self.continuity_summary,
            "psi_summary": self.psi_summary,
            "pat": self.pat.to_dict() if self.pat else None,
            "pmts": {str(k): v.to_dict() for k, v in self.pmts.items()},
            "pes_summary": self.pes_summary,
            "timestamp_summary": self.timestamp_summary,
            "pids": {str(k): v.to_dict() for k, v in self.pid_stats.items()},
            "stream_types_by_pid": {str(k): v for k, v in self.stream_types_by_pid.items()},
            "framer_summary": self.framer_summary,
            "wall_duration_seconds": self.wall_duration_seconds,
            "media_duration_seconds": self.media_duration_seconds,
            "issues_dropped": self.issues_dropped,
        }


class TSConfig:
    def __init__(
        self,
        *,
        timestamps: TimestampConfig | None = None,
        max_issues: int = 2000,
        max_fingerprints: int = 5000,
        keep_pes_headers: int = 500,
    ) -> None:
        self.timestamps = timestamps or TimestampConfig(max_issues=max_issues)
        self.max_issues = max_issues
        self.max_fingerprints = max_fingerprints
        self.keep_pes_headers = keep_pes_headers


_PSI_RESERVED_PIDS = {
    0x0000,
    0x0001,
    0x0002,
    0x0010,
    0x0011,
    0x0012,
    0x0013,
    0x0014,
    0x0015,
    0x0016,
    0x0017,
}


class TSAnalyzer:
    """Incremental MPEG-TS analyzer. Keeps raw offsets and bounded evidence."""

    def __init__(self, config: TSConfig | TimestampConfig | None = None) -> None:
        if isinstance(config, TimestampConfig):
            config = TSConfig(timestamps=config)
        self.config = config or TSConfig()
        self.framer = TSFramer()
        self.continuity = ContinuityTracker(max_issues=self.config.max_issues)
        self.psi = PSIAnalyzer(max_errors=self.config.max_issues)
        self.pes = PESParser(max_issues=self.config.max_issues)
        self.timestamps = TimestampAnalyzer(self.config.timestamps)
        self._pid_stats_map: dict[int, PIDStats] = {}
        self._tei_packets: list[dict] = []
        self._tei_count = 0
        self._fingerprints: deque[PacketFingerprint] = deque(maxlen=self.config.max_fingerprints)
        self._pes_headers_kept: list[PESHeader] = []
        self._packets_total = 0
        self._bytes_total = 0
        self._null_packets = 0
        self._arrival_start: float | None = None
        self._arrival_end: float | None = None
        self._last_psi_pmt_count = 0

    def feed(self, data: bytes, arrival_time: float | None = None) -> None:
        if not data:
            return
        if arrival_time is not None:
            if self._arrival_start is None:
                self._arrival_start = arrival_time
            self._arrival_end = arrival_time
        self._bytes_total += len(data)
        packets = self.framer.feed(data)
        for packet in packets:
            self._process_packet(packet)

    def _stats_for_pid(self, pid: int) -> PIDStats:
        stats = self._pid_stats_map.get(pid)
        if stats is None:
            stats = PIDStats(pid=pid)
            self._pid_stats_map[pid] = stats
        return stats

    def _process_packet(self, packet: TSPacket) -> None:
        self._packets_total += 1
        stats = self._stats_for_pid(packet.pid)
        stats.packets += 1
        stats.bytes += 188
        if stats.first_offset is None:
            stats.first_offset = packet.offset
        stats.last_offset = packet.offset
        if packet.has_payload:
            stats.payload_packets += 1

        if packet.is_null:
            self._null_packets += 1
            return

        if packet.transport_error_indicator:
            self._tei_count += 1
            stats.tei_packets += 1
            if len(self._tei_packets) < self.config.max_issues:
                self._tei_packets.append(
                    {
                        "pid": packet.pid,
                        "offset": packet.offset,
                        "packet_index": packet.packet_index,
                    }
                )

        if packet.adaptation is not None:
            if packet.adaptation.discontinuity_indicator:
                self.timestamps.reset_pid(packet.pid)
                self.pes.reset_pid(packet.pid)
            if packet.adaptation.has_pcr:
                stats.pcr_packets += 1
                assert packet.adaptation.pcr is not None
                self.timestamps.feed_pcr(
                    packet.pid,
                    packet.adaptation.pcr,
                    offset=packet.offset,
                    packet_index=packet.packet_index,
                )

        self.psi.feed(packet)
        stream_types = self.psi.stream_types_by_pid()
        if stream_types:
            self.timestamps.set_stream_types(stream_types)
            for pid, stype in stream_types.items():
                ps = self._stats_for_pid(pid)
                ps.stream_type = stype
                ps.stream_kind = classify_stream_type(stype)
        self.continuity.feed(packet)

        header: PESHeader | None = None
        is_psi_pid = packet.pid in _PSI_RESERVED_PIDS or self.psi.is_pmt_pid(packet.pid)
        if packet.has_payload and not is_psi_pid:
            header = self.pes.feed(packet)
            if header is not None:
                self.timestamps.feed_pes(header)
                if len(self._pes_headers_kept) < self.config.keep_pes_headers:
                    self._pes_headers_kept.append(header)

        if packet.has_payload:
            digest = hashlib.blake2b(packet.payload, digest_size=16).hexdigest()
            fp = PacketFingerprint(
                offset=packet.offset,
                packet_index=packet.packet_index,
                pid=packet.pid,
                pusi=packet.payload_unit_start_indicator,
                continuity_counter=packet.continuity_counter,
                payload_hash=digest,
                pts=header.pts if header is not None and header.packet_index == packet.packet_index else None,
                dts=header.dts if header is not None and header.packet_index == packet.packet_index else None,
            )
            self._fingerprints.append(fp)

    def finalize(self) -> TSAnalysisResult:
        self.framer.finalize()
        self.pes.finalize()
        self.psi.pat = self.psi.pat
        result = TSAnalysisResult(
            packets_total=self._packets_total,
            bytes_total=self._bytes_total,
            null_packets=self._null_packets,
            sync_losses=list(self.framer.sync_losses),
            truncated_packets=list(self.framer.truncated_packets),
            parse_issues=list(self.framer.packet_parse_issues),
            tei_packets=list(self._tei_packets),
            tei_packet_count=self._tei_count,
            discontinuity_indicator_count=len(self.continuity.discontinuity_resets),
            continuity_issues=list(self.continuity.issues),
            continuity_summary=self.continuity.summary(),
            discontinuity_resets=list(self.continuity.discontinuity_resets),
            psi_errors=list(self.psi.errors),
            pat=self.psi.pat,
            pmts=dict(self.psi.pmts),
            psi_summary=self.psi.summary(),
            pes_malformed=list(self.pes.issues),
            pes_summary=self.pes.summary(),
            pes_headers=list(self._pes_headers_kept),
            timestamp_issues=list(self.timestamps.issues),
            timestamp_summary=self.timestamps.summary(),
            timestamp_samples={pid: list(samples) for pid, samples in self.timestamps.samples.items()},
            pcr_samples={pid: list(samples) for pid, samples in self.timestamps.pcr_samples.items()},
            pid_stats=dict(self._pid_stats_map),
            packet_fingerprints=list(self._fingerprints),
            stream_types_by_pid=self.psi.stream_types_by_pid(),
            framer_summary=self.framer.stats(),
            arrival_start=self._arrival_start,
            arrival_end=self._arrival_end,
            max_fingerprints=self.config.max_fingerprints,
        )
        if self._arrival_start is not None and self._arrival_end is not None:
            result.wall_duration_seconds = max(0.0, self._arrival_end - self._arrival_start)
        result.media_duration_seconds = _media_duration(result)
        result.issues_dropped = {
            "continuity": self.continuity.issues_dropped,
            "psi": self.psi.errors_dropped,
            "pes": self.pes.issues_dropped,
            "timestamps": self.timestamps.issues_dropped,
        }
        return result


def _media_duration(result: TSAnalysisResult) -> float | None:
    best: float | None = None
    for samples in result.timestamp_samples.values():
        values = [s.pts_seconds for s in samples if s.pts_seconds is not None]
        if len(values) >= 2:
            span = max(values) - min(values)
            best = span if best is None else max(best, span)
    for pcr_list in result.pcr_samples.values():
        values = [s["unwrapped_seconds"] for s in pcr_list if s.get("unwrapped_seconds") is not None]
        if len(values) >= 2:
            span = max(values) - min(values)
            best = span if best is None else max(best, span)
    return best


def analyze_ts_file(path: str | Path, config: TSConfig | None = None, chunk_size: int = 188 * 512) -> TSAnalysisResult:
    analyzer = TSAnalyzer(config)
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            analyzer.feed(chunk)
    return analyzer.finalize()


def analyze_ts_bytes(data: bytes, config: TSConfig | None = None) -> TSAnalysisResult:
    analyzer = TSAnalyzer(config)
    # Feed in irregular chunks to exercise incremental framing.
    step = 4096
    for i in range(0, len(data), step):
        analyzer.feed(data[i : i + step])
    return analyzer.finalize()
