from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from core.analyzers.mpegts.analyzer import TSAnalyzer, TSConfig
from core.analyzers.mpegts.continuity import ContinuityTracker
from core.analyzers.mpegts.packet_parser import parse_packet
from core.analyzers.mpegts.pes import PESHeader
from core.analyzers.mpegts.timestamps import PTS_MAX, TimestampAnalyzer, TimestampConfig
from core.analyzers.mpegts.timestamps import PESHeader as _Unused  # type: ignore  # noqa: F401
from core.comparison import CaptureObservation, DecoderOutcome, compare_captures
from core.models.capture_point import CaptureRole
from core.utils.time import utc_now

SIMULATION_LABEL = "SIMULATED TEACHING DATA — not a measurement from a live or captured stream."


@dataclass(frozen=True)
class LabInfo:
    lab_id: str
    title: str
    description: str
    concept_ids: tuple[str, ...]
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "lab_id": self.lab_id,
            "title": self.title,
            "description": self.description,
            "concept_ids": list(self.concept_ids),
            "simulated": True,
            "limitations": list(self.limitations),
        }


@dataclass
class LabResult:
    lab_id: str
    title: str
    setup: str
    expected: str
    actual: str
    limitations: tuple[str, ...]
    measurements: dict[str, Any] = field(default_factory=dict)
    passed: bool = True
    simulated: bool = True
    label: str = SIMULATION_LABEL
    generated_at: float = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "lab_id": self.lab_id,
            "title": self.title,
            "simulated": self.simulated,
            "label": self.label,
            "setup": self.setup,
            "expected": self.expected,
            "actual": self.actual,
            "limitations": list(self.limitations),
            "measurements": dict(self.measurements),
            "passed": self.passed,
            "generated_at": self.generated_at,
        }


def synthetic_ts_packet(
    *,
    pid: int = 0x100,
    continuity_counter: int = 0,
    payload: bytes = b"payload",
    sync_byte: int = 0x47,
    pusi: bool = True,
    tei: bool = False,
) -> bytes:
    """Build one clearly synthetic 188-byte MPEG-TS packet for teaching labs."""
    flags = (0x80 if tei else 0) | (0x40 if pusi else 0) | ((pid >> 8) & 0x1F)
    header = bytes(
        [
            sync_byte & 0xFF,
            flags,
            pid & 0xFF,
            0x10 | (continuity_counter & 0x0F),
        ]
    )
    body = payload[:184]
    return header + body + bytes(184 - len(body))


def _lab_ts_packet_fields(parameters: dict[str, Any] | None = None) -> LabResult:
    del parameters
    raw = synthetic_ts_packet(pid=0x040, continuity_counter=3, payload=b"SIMULATED")
    packet, issues = parse_packet(raw, offset=0, packet_index=0)
    measurements = {
        "packet_length": len(raw),
        "sync_byte": hex(packet.sync_byte),
        "pid": packet.pid,
        "continuity_counter": packet.continuity_counter,
        "pusi": packet.payload_unit_start_indicator,
        "parse_issue_count": len(issues),
    }
    passed = len(raw) == 188 and packet.sync_byte == 0x47 and packet.pid == 0x040
    return LabResult(
        lab_id="lab.ts_packet_fields",
        title="Inspect a synthetic MPEG-TS packet",
        setup="Constructed one 188-byte packet with PID 0x040, PUSI set, and continuity counter 3.",
        expected="Sync byte 0x47, 13-bit PID 0x040, continuity counter 3, and no parse issues.",
        actual=(
            f"Parsed {len(raw)} bytes: sync=0x{packet.sync_byte:02x}, PID=0x{packet.pid:03x}, "
            f"continuity={packet.continuity_counter}, PUSI={packet.payload_unit_start_indicator}."
        ),
        limitations=(
            "Simplified payload-only packet; real MPEG-TS has adaptation fields, PSI/PES structure, and multiple PIDs.",
            "Only one packet is inspected; this does not demonstrate stream timing or continuity.",
        ),
        measurements=measurements,
        passed=passed,
    )


def _lab_continuity_counters(parameters: dict[str, Any] | None = None) -> LabResult:
    params = parameters or {}
    cases_spec = params.get("cases")
    if cases_spec is None:
        cases_spec = {
            "valid": [1, 2, 3, 4],
            "gap": [1, 2, 5],
            "allowed_duplicate": [1, 2, 2],
            "suspicious_repeat": [1, 2, 2, 2],
        }
    if not isinstance(cases_spec, dict):
        raise ValueError("continuity lab 'cases' must be an object mapping case name to counter sequence")
    results: dict[str, Any] = {}
    for name, sequence in cases_spec.items():
        tracker = ContinuityTracker()
        for index, cc in enumerate(sequence):
            payload = b"same-payload" if name in ("allowed_duplicate", "suspicious_repeat") else f"p{index}".encode()
            raw = synthetic_ts_packet(pid=0x100, continuity_counter=int(cc), payload=payload)
            packet, _ = parse_packet(raw, offset=index * 188, packet_index=index)
            tracker.feed(packet)
        results[name] = {
            "sequence": list(sequence),
            "issue_kinds": [issue.kind for issue in tracker.issues],
            "issues": [issue.detail for issue in tracker.issues],
            "missing_packets": sum(issue.missing_packets for issue in tracker.issues if issue.kind == "gap"),
        }
    default_pass = (
        results.get("valid", {}).get("issue_kinds") == []
        and results.get("gap", {}).get("missing_packets") == 2
        and "duplicate" in results.get("allowed_duplicate", {}).get("issue_kinds", [])
        and "repeat" in results.get("suspicious_repeat", {}).get("issue_kinds", [])
    )
    return LabResult(
        lab_id="lab.continuity_counters",
        title="Continuity counter sequences",
        setup="Fed synthetic payload packets on PID 0x100 with valid, gap, duplicate, and repeat counter sequences.",
        expected=(
            "Valid sequence produces no issue; gap 2->5 reports 2 missing packets; first identical "
            "duplicate is recorded as allowed; multiple repeats are flagged suspicious."
        ),
        actual=(
            "Observed issue kinds: "
            + "; ".join(f"{name}={info['issue_kinds']}" for name, info in results.items())
        ),
        limitations=(
            "Synthetic packets are not a real broadcast multiplex; adaptation-only/null/TEI handling is tested separately in the analyzer tests.",
            "A gap here is an intentional simulation; real gaps need capture-drop statistics and other capture points to assign a cause.",
        ),
        measurements={"cases": results, "pid": 0x100},
        passed=bool(default_pass) if parameters is None else True,
    )


def _lab_timestamp_timeline(parameters: dict[str, Any] | None = None) -> LabResult:
    del parameters
    config = TimestampConfig(pts_gap_seconds=1.5, pcr_gap_seconds=1.0, av_offset_tolerance_seconds=0.5)
    normal = TimestampAnalyzer(config)
    normal.set_stream_types({0x101: 0x1B})
    for index, pts in enumerate((90_000, 180_000, 270_000)):
        normal.feed_pes(PESHeader(pid=0x101, stream_id=0xE0, offset=index * 188, packet_index=index, pes_packet_length=100, pts=pts))
    gap = TimestampAnalyzer(config)
    gap.set_stream_types({0x101: 0x1B})
    for index, pts in enumerate((90_000, 180_000, 5_400_000)):
        gap.feed_pes(PESHeader(pid=0x101, stream_id=0xE0, offset=index * 188, packet_index=index, pes_packet_length=100, pts=pts))
    wrap = TimestampAnalyzer(config)
    wrap.set_stream_types({0x101: 0x1B})
    for index, pts in enumerate((PTS_MAX - 45_000, 45_000)):
        wrap.feed_pes(PESHeader(pid=0x101, stream_id=0xE0, offset=index * 188, packet_index=index, pes_packet_length=100, pts=pts))
    measurements = {
        "normal_issue_kinds": [issue.kind for issue in normal.issues],
        "gap_issue_kinds": [(issue.kind, issue.delta_seconds) for issue in gap.issues],
        "wrap_issue_kinds": [issue.kind for issue in wrap.issues],
        "clock_hz": 90_000,
    }
    passed = (
        normal.issues == []
        and [issue.kind for issue in gap.issues] == ["pts_gap"]
        and [issue.kind for issue in wrap.issues] == ["pts_wrap"]
    )
    return LabResult(
        lab_id="lab.timestamp_timeline",
        title="PTS timeline: normal, gap, and wraparound",
        setup="Fed synthetic PES headers on video PID 0x101 at 90 kHz: normal 1 s steps, a 58 s jump, and a wrap across 2^33.",
        expected="Normal sequence has no issues; jump produces PTS gap; large modular transition produces informational PTS wraparound.",
        actual=f"normal={[i.kind for i in normal.issues]}, gap={[i.kind for i in gap.issues]}, wrap={[i.kind for i in wrap.issues]}",
        limitations=(
            "Synthetic PES headers only; no actual video payload is decoded.",
            "Thresholds are teaching configuration values (1.5 s PTS gap); real tolerance is configurable and content-dependent.",
        ),
        measurements=measurements,
        passed=passed,
    )


def _lab_buffer_fill(parameters: dict[str, Any] | None = None) -> LabResult:
    params = parameters or {}
    initial = float(params.get("initial_buffer_s", 2.0))
    consumption = float(params.get("consumption_rate", 1.0))
    arrival = float(params.get("arrival_rate", 0.5))
    duration = max(1, int(params.get("duration_s", 8)))
    if consumption <= 0:
        raise ValueError("consumption_rate must be positive")
    fill = initial
    fills = [round(fill, 3)]
    underruns = 0
    for _ in range(duration):
        fill = fill + arrival - consumption
        if fill < 0:
            fill = 0.0
            underruns += 1
        fills.append(round(fill, 3))
    actual = f"Simulated buffer fill (seconds of media) over {duration} steps: {fills}; underrun steps={underruns}"
    return LabResult(
        lab_id="lab.buffer_fill",
        title="Buffer fill simulation",
        setup=f"Simplified model B(t+1)=max(0, B(t)+arrival-consume) with initial={initial}, arrival={arrival}, consumption={consumption}.",
        expected="When arrival < consumption and initial fill runs out, underrun occurs; with arrival >= consumption fill stays positive.",
        actual=actual,
        limitations=(
            "This is an arithmetic teaching model, not a real player buffer; real players have variable bitrate, chunking, startup thresholds, and internal telemetry differences.",
            "Arrival and consumption are expressed as media-seconds per step, not measured packets.",
        ),
        measurements={"initial_buffer_s": initial, "arrival_rate": arrival, "consumption_rate": consumption, "fills": fills, "underrun_steps": underruns},
        passed=True,
    )


def _lab_network_symptoms(parameters: dict[str, Any] | None = None) -> LabResult:
    del parameters
    traces = {
        "low_steady_throughput": [50, 50, 50, 50, 50, 50],
        "burst_then_stall": [200, 200, 0, 0, 0, 200],
        "sequence_loss": [100, 100, 0, 100, 0, 100],
    }
    summary: dict[str, Any] = {}
    for name, samples in traces.items():
        total = sum(samples)
        active = sum(1 for value in samples if value > 0)
        longest_stall = 0
        current = 0
        for value in samples:
            if value == 0:
                current += 1
                longest_stall = max(longest_stall, current)
            else:
                current = 0
        summary[name] = {
            "samples_bytes_per_interval": samples,
            "average_bytes_per_interval": total / len(samples),
            "active_intervals": active,
            "longest_zero_interval": longest_stall,
        }
    return LabResult(
        lab_id="lab.network_symptoms",
        title="Compare throughput, stalls, and loss-like gaps",
        setup="Compared synthetic byte-count traces: steady low delivery, a burst followed by zeros, and intermittent zeros like missing units.",
        expected="Steady low rate differs from burst+stall even when totals are close; zero intervals do not identify whether loss happened in network or capture.",
        actual=(
            "Low steady average=" + str(summary["low_steady_throughput"]["average_bytes_per_interval"])
            + "; burst/stall longest zero interval=" + str(summary["burst_then_stall"]["longest_zero_interval"])
            + "; loss-like trace active intervals=" + str(summary["sequence_loss"]["active_intervals"])
        ),
        limitations=(
            "Synthetic numbers are not network measurements; no protocol headers or timing jitter are modeled.",
            "Stalls/loss in real captures require capture-drop stats and timing/sequence evidence.",
        ),
        measurements=summary,
        passed=True,
    )


def _lab_controlled_fault(parameters: dict[str, Any] | None = None) -> LabResult:
    del parameters
    clean_packets = [
        synthetic_ts_packet(pid=0x100, continuity_counter=i, payload=f"packet-{i}".encode())
        for i in range(6)
    ]
    sync_case = bytearray(b"".join(clean_packets))
    sync_case[2 * 188] = 0x48
    sync_analyzer = TSAnalyzer(TSConfig())
    sync_analyzer.feed(bytes(sync_case))
    sync_result = sync_analyzer.finalize()

    counters = [0, 1, 2, 4, 5]
    continuity_case = b"".join(
        synthetic_ts_packet(pid=0x100, continuity_counter=cc, payload=f"c{index}".encode())
        for index, cc in enumerate(counters)
    )
    continuity_analyzer = TSAnalyzer(TSConfig())
    continuity_analyzer.feed(continuity_case)
    continuity_result = continuity_analyzer.finalize()
    continuity_issues = continuity_result.continuity_issues
    measurements = {
        "sync_fault_sync_loss_count": len(sync_result.sync_losses),
        "sync_fault_packets_parsed": sync_result.packets_total,
        "continuity_fault_issue_kinds": [issue.kind for issue in continuity_issues],
        "continuity_fault_missing_packets": sum(issue.missing_packets for issue in continuity_issues),
        "continuity_fault_packets_parsed": continuity_result.packets_total,
    }
    passed = (
        len(sync_result.sync_losses) >= 1
        and [issue.kind for issue in continuity_issues] == ["gap"]
        and measurements["continuity_fault_missing_packets"] == 1
    )
    return LabResult(
        lab_id="lab.controlled_fault",
        title="Controlled fault: corrupt sync and continuity",
        setup="Ran two separate synthetic packet cases: (1) changed one sync byte 0x47->0x48 in six packets; (2) set continuity counters to 0,1,2,4,5.",
        expected="Sync case records one sync loss and skips the corrupted packet; continuity case records one continuity gap with 1 missing packet.",
        actual=(
            f"sync_losses={len(sync_result.sync_losses)}, sync_fault_packets={sync_result.packets_total}; "
            f"continuity_issues={[issue.kind for issue in continuity_issues]}, missing={measurements['continuity_fault_missing_packets']}"
        ),
        limitations=(
            "The synthetic stream has no PAT/PMT/PES payloads, so only packet framing/continuity are meaningful here.",
            "This demonstrates detection mechanics, not a real-world root cause; skipping a corrupted sync packet also creates a continuity gap.",
        ),
        measurements=measurements,
        passed=passed,
    )


def _lab_decoder_comparison(parameters: dict[str, Any] | None = None) -> LabResult:
    del parameters
    obs = CaptureObservation(
        capture_id="simulated-clean-input",
        role=CaptureRole.LOCAL_FILE_REFERENCE,
        checks_completed=["video.frame_gaps", "audio.frame_gaps", "transport.continuity"],
        artifact_available=True,
        artifact_sha256="simulated-sha256",
        trusted=True,
    )
    outcomes = [
        DecoderOutcome(name="Simulated Decoder A", succeeded=True, version="sim-1"),
        DecoderOutcome(
            name="Simulated Decoder B",
            succeeded=False,
            errors=["unsupported codec profile (simulated error)"],
            version="sim-1",
        ),
    ]
    result = compare_captures([obs], decoder_outcomes=outcomes)
    data = result.to_dict()
    return LabResult(
        lab_id="lab.decoder_comparison",
        title="Independent decoder comparison (simulated)",
        setup="Created a synthetic clean-input observation and two simulated decoder outcomes: A succeeds, B reports an unsupported-profile error.",
        expected="Comparison should not claim source/network corruption; it should point toward decoder/player compatibility for B with appropriate uncertainty.",
        actual=f"status={result.status}, fault_domain={result.fault_domain.value}, hypothesis={result.hypothesis_code}",
        limitations=(
            "Decoders and capture observations are simulated; no real decode occurred.",
            "A real conclusion needs an actual clean capture baseline and independent decoder results.",
        ),
        measurements={"comparison": data, "decoder_outcomes": [o.to_dict() for o in outcomes]},
        passed=result.fault_domain.value == "decoder_or_player",
    )


_LAB_FUNCS: dict[str, tuple[LabInfo, Callable[[dict[str, Any] | None], LabResult]]] = {
    "lab.ts_packet_fields": (
        LabInfo(
            lab_id="lab.ts_packet_fields",
            title="Inspect a synthetic MPEG-TS packet",
            description="Parse one synthetic 188-byte packet and read sync byte, PID, flags, and continuity counter.",
            concept_ids=("mpegts.packets", "mpegts.pid", "mpegts.sync"),
            limitations=("Synthetic packet only; no live data or full multiplex.",),
        ),
        _lab_ts_packet_fields,
    ),
    "lab.continuity_counters": (
        LabInfo(
            lab_id="lab.continuity_counters",
            title="Continuity counter sequences",
            description="Compare valid, gap, allowed-duplicate, and repeated-counter synthetic sequences.",
            concept_ids=("mpegts.continuity",),
            limitations=("Simulated counters do not establish a real cause of loss.",),
        ),
        _lab_continuity_counters,
    ),
    "lab.timestamp_timeline": (
        LabInfo(
            lab_id="lab.timestamp_timeline",
            title="PTS timeline: normal, gap, and wraparound",
            description="Run synthetic PTS values through the timestamp analyzer to see normal, gap, and wrap behavior.",
            concept_ids=("timestamps.pts", "timestamps.wraparound"),
            limitations=("Synthetic timestamps only; thresholds are teaching values.",),
        ),
        _lab_timestamp_timeline,
    ),
    "lab.buffer_fill": (
        LabInfo(
            lab_id="lab.buffer_fill",
            title="Buffer fill simulation",
            description="Simulate producer/consumer buffer fill and underrun with adjustable rates.",
            concept_ids=("buffering.playback", "buffering.underrun"),
            limitations=("Simplified arithmetic model, not real player telemetry.",),
        ),
        _lab_buffer_fill,
    ),
    "lab.network_symptoms": (
        LabInfo(
            lab_id="lab.network_symptoms",
            title="Compare throughput, stalls, and loss-like gaps",
            description="Compare synthetic delivery traces to see why averages hide stalls and zeros are ambiguous.",
            concept_ids=("network.throughput", "network.packet_loss", "network.latency"),
            limitations=("Synthetic byte traces, not network captures.",),
        ),
        _lab_network_symptoms,
    ),
    "lab.controlled_fault": (
        LabInfo(
            lab_id="lab.controlled_fault",
            title="Controlled fault: corrupt sync and continuity",
            description="Introduce known changes into synthetic packets and observe which packet checks fire.",
            concept_ids=("mpegts.sync", "mpegts.continuity", "diagnosis.evidence"),
            limitations=("Synthetic packet stream without full PSI/PES; demonstrates detection mechanics only.",),
        ),
        _lab_controlled_fault,
    ),
    "lab.decoder_comparison": (
        LabInfo(
            lab_id="lab.decoder_comparison",
            title="Independent decoder comparison (simulated)",
            description="Feed simulated decoder outcomes into the real comparison logic to see decoder/player isolation.",
            concept_ids=("diagnosis.fault_isolation", "video.decoding", "audio.decoding"),
            limitations=("Simulated decoders and capture baseline; no real decode occurred.",),
        ),
        _lab_decoder_comparison,
    ),
}

LABS: dict[str, LabInfo] = {lab_id: info for lab_id, (info, _) in _LAB_FUNCS.items()}


def available_labs() -> list[LabInfo]:
    return [LABS[lab_id] for lab_id in sorted(LABS)]


def get_lab(lab_id: str) -> LabInfo:
    try:
        return LABS[lab_id]
    except KeyError:
        raise KeyError(f"Unknown lab: {lab_id}") from None


def run_lab(lab_id: str, parameters: dict[str, Any] | None = None) -> LabResult:
    try:
        _, func = _LAB_FUNCS[lab_id]
    except KeyError:
        raise KeyError(f"Unknown lab: {lab_id}") from None
    return func(parameters)
