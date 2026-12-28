from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

from core.comparison.alignment import AlignmentResult
from core.models.capture_point import CapturePoint, CaptureRole
from core.models.codes import DiagnosticCategory, DiagnosticCode, code_info
from core.models.diagnostic_event import DiagnosticEvent, Severity
from core.models.finding import (
    AlignmentQuality,
    ConfidenceBand,
    FaultDomain,
    Finding,
    band_from_confidence,
)

COMPARISON_DETECTOR = "comparison.fault_isolation"
COMPARISON_VERSION = "1.0.0"

DEFECT_SEVERITIES = {Severity.WARNING, Severity.ERROR, Severity.CRITICAL}


def event_family(event: DiagnosticEvent) -> str | None:
    """Map a raw diagnostic observation into a broad comparison family."""
    try:
        code = event.code if isinstance(event.code, DiagnosticCode) else DiagnosticCode(event.code)
        category = code_info(code).category
    except (ValueError, KeyError):
        return "other"
    if code in (
        DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
        DiagnosticCode.CMP_CLOCKS_UNSYNCHRONIZED,
        DiagnosticCode.CMP_INTERVALS_NOT_OVERLAPPING,
    ):
        return None
    if code == DiagnosticCode.MEDIA_TRACK_DISCOVERY:
        return None
    if code in (
        DiagnosticCode.TS_SYNC_LOSS,
        DiagnosticCode.TS_TEI,
        DiagnosticCode.TS_TRUNCATED_PACKET,
        DiagnosticCode.TS_CONTINUITY_GAP,
        DiagnosticCode.TS_CONTINUITY_DUPLICATE,
        DiagnosticCode.TS_CONTINUITY_REPEAT,
        DiagnosticCode.TS_DISCONTINUITY_INDICATOR,
        DiagnosticCode.TS_PAT_MISSING,
        DiagnosticCode.TS_PAT_MALFORMED,
        DiagnosticCode.TS_PMT_MALFORMED,
        DiagnosticCode.TS_PSI_CRC_ERROR,
        DiagnosticCode.TS_PES_MALFORMED,
        DiagnosticCode.TS_PID_DISAPPEARED,
    ):
        return "transport"
    if code.value.startswith("TS_") and category == DiagnosticCategory.TIMESTAMPS:
        return "timestamps"
    if category == DiagnosticCategory.AUDIO or code.value.startswith("MEDIA_AUDIO_"):
        return "audio"
    if category == DiagnosticCategory.VIDEO or code.value.startswith("MEDIA_VIDEO_"):
        return "video"
    if code in (DiagnosticCode.MEDIA_BITRATE_CHANGE, DiagnosticCode.MEDIA_AUDIO_BITRATE_CHANGE):
        return "bitrate"
    if code == DiagnosticCode.MEDIA_BUFFER_UNDERRUN_RISK:
        return "buffering"
    if code in (DiagnosticCode.MEDIA_DECODE_ERROR, DiagnosticCode.MEDIA_PROBE_ERROR, DiagnosticCode.MEDIA_TRACK_DISAPPEARED):
        return "media"
    if category in (DiagnosticCategory.NETWORK, DiagnosticCategory.PROTOCOL):
        return "delivery"
    if category == DiagnosticCategory.TRANSPORT:
        return "transport"
    if category == DiagnosticCategory.TIMESTAMPS:
        return "timestamps"
    if category == DiagnosticCategory.BUFFERING:
        return "buffering"
    if category == DiagnosticCategory.BITRATE:
        return "bitrate"
    return "other"


def checks_family(check: str) -> str | None:
    name = check.lower()
    if "timestamp" in name or ".pts" in name or ".pcr" in name or "av_offset" in name:
        return "timestamps"
    if "bitrate" in name:
        return "bitrate"
    if "buffer" in name:
        return "buffering"
    if "audio" in name:
        return "audio"
    if "video" in name:
        return "video"
    if any(token in name for token in ("transport", "mpegts", "continuity", "packet", "sync", "tei", "psi", "pes", "pid")):
        return "transport"
    if any(token in name for token in ("media.", "probe", "track")):
        return "media"
    if any(token in name for token in ("network", "delivery", "protocol", "acquisition", "http", "hls", "dash")):
        return "delivery"
    return None


@dataclass
class CaptureObservation:
    """Diagnostic evidence collected at one capture point.

    Events are raw observations, never hypotheses. Empty evidence without a
    completed check is *unknown*, not clean.
    """

    capture_id: str
    role: CaptureRole
    events: list[DiagnosticEvent] = field(default_factory=list)
    checks_completed: list[str] = field(default_factory=list)
    checks_not_analyzed: dict[str, str] = field(default_factory=dict)
    artifact_available: bool = True
    artifact_sha256: str | None = None
    trusted: bool | None = None
    capture_drops: dict[str, Any] = field(default_factory=dict)
    clock_source: str = "unknown"
    clock_offset_estimate: float | None = None
    window_start: float | None = None
    window_end: float | None = None
    host_label: str = ""

    def __post_init__(self) -> None:
        if isinstance(self.role, str):
            self.role = CaptureRole(self.role)

    @classmethod
    def from_capture_point(
        cls,
        point: CapturePoint,
        *,
        events: Iterable[DiagnosticEvent] = (),
        checks_completed: Iterable[str] = (),
        checks_not_analyzed: dict[str, str] | None = None,
        trusted: bool | None = None,
        artifact_available: bool | None = None,
    ) -> CaptureObservation:
        artifact_path = point.artifact_path
        available = artifact_available
        if available is None:
            available = bool(artifact_path)
        return cls(
            capture_id=point.capture_id,
            role=point.role,
            events=list(events),
            checks_completed=list(checks_completed),
            checks_not_analyzed=dict(checks_not_analyzed or {}),
            artifact_available=available,
            artifact_sha256=point.artifact_sha256,
            trusted=trusted,
            capture_drops=dict(point.capture_drops),
            clock_source=point.clock_source.value,
            clock_offset_estimate=point.clock_offset_estimate,
            window_start=point.start_time,
            window_end=point.end_time,
            host_label=point.host_label,
        )

    @property
    def is_source(self) -> bool:
        return self.role in (CaptureRole.SOURCE_REFERENCE, CaptureRole.LOCAL_FILE_REFERENCE)

    @property
    def is_receiver(self) -> bool:
        return self.role in (CaptureRole.RECEIVER_PRIMARY, CaptureRole.RECEIVER_SECONDARY)

    def defect_events(self) -> list[DiagnosticEvent]:
        return [
            event
            for event in self.events
            if event.severity in DEFECT_SEVERITIES and event_family(event) is not None
        ]

    def defects_by_family(self) -> dict[str, list[DiagnosticEvent]]:
        grouped: dict[str, list[DiagnosticEvent]] = {}
        for event in self.defect_events():
            family = event_family(event)
            if family is not None:
                grouped.setdefault(family, []).append(event)
        return grouped

    def observed_families(self) -> set[str]:
        return set(self.defects_by_family())

    def checked_families(self) -> set[str]:
        return {family for check in self.checks_completed if (family := checks_family(check))}

    def clean_for(self, family: str) -> bool:
        return family not in self.defects_by_family() and family in self.checked_families()

    def nonartifact_drops(self) -> bool:
        for key, value in self.capture_drops.items():
            if "artifact" in str(key).lower() or "hash" in str(key).lower():
                continue
            if isinstance(value, (int, float)) and value > 0:
                return True
            if isinstance(value, dict):
                for sub in value.values():
                    if isinstance(sub, (int, float)) and sub > 0:
                        return True
        return False

    def trustworthy_source(self) -> tuple[bool, list[str]]:
        reasons: list[str] = []
        if self.trusted is not None:
            if not self.trusted:
                reasons.append("source capture was explicitly marked untrusted")
        else:
            if not self.is_source:
                reasons.append("capture does not have a source-side role")
            if not self.artifact_available:
                reasons.append("source capture artifact is unavailable or unverified")
            if not self.artifact_sha256:
                reasons.append("source capture has no artifact SHA-256 hash")
            if self.nonartifact_drops():
                reasons.append("source capture reports capture drops; it may not represent the source faithfully")
        if self.trusted is True and self.is_source:
            return True, reasons
        return not reasons, reasons


@dataclass(frozen=True)
class DecoderOutcome:
    name: str
    succeeded: bool
    errors: list[str] = field(default_factory=list)
    version: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "succeeded": self.succeeded, "errors": list(self.errors), "version": self.version}


@dataclass
class ComparisonResult:
    status: str  # localized | no_defect_observed | comparison_inconclusive
    fault_domain: FaultDomain
    hypothesis_code: str
    hypothesis: str
    supporting_event_ids: list[str] = field(default_factory=list)
    contradicting_event_ids: list[str] = field(default_factory=list)
    supporting_evidence: list[str] = field(default_factory=list)
    contradicting_evidence: list[str] = field(default_factory=list)
    capture_points_used: list[str] = field(default_factory=list)
    alignment_quality: AlignmentQuality = AlignmentQuality.INCONCLUSIVE
    alignment: AlignmentResult | None = None
    confidence: float = 0.0
    confidence_band: ConfidenceBand | None = None
    missing_evidence: list[str] = field(default_factory=list)
    suggested_next_test: str | None = None
    related_concepts: list[str] = field(default_factory=list)
    code: DiagnosticCode | None = None
    warnings: list[str] = field(default_factory=list)
    detector: str = COMPARISON_DETECTOR
    detector_version: str = COMPARISON_VERSION

    def __post_init__(self) -> None:
        if isinstance(self.fault_domain, str):
            self.fault_domain = FaultDomain(self.fault_domain)
        if isinstance(self.alignment_quality, str):
            self.alignment_quality = AlignmentQuality(self.alignment_quality)
        if self.confidence_band is None:
            self.confidence_band = band_from_confidence(self.confidence)
        elif isinstance(self.confidence_band, str):
            self.confidence_band = ConfidenceBand(self.confidence_band)
        if not self.supporting_event_ids and not self.supporting_evidence:
            self.supporting_evidence.append(self.hypothesis)

    @property
    def inconclusive(self) -> bool:
        return self.status == "comparison_inconclusive"

    def to_finding(self, session_id: str) -> Finding:
        return Finding(
            session_id=session_id,
            hypothesis_code=self.hypothesis_code,
            hypothesis=self.hypothesis,
            fault_domain=self.fault_domain,
            supporting_event_ids=list(self.supporting_event_ids),
            contradicting_event_ids=list(self.contradicting_event_ids),
            supporting_evidence=list(self.supporting_evidence),
            contradicting_evidence=list(self.contradicting_evidence),
            confidence=self.confidence,
            confidence_band=self.confidence_band,
            missing_evidence=list(self.missing_evidence),
            suggested_next_test=self.suggested_next_test,
            capture_points_used=list(self.capture_points_used),
            alignment_quality=self.alignment_quality,
            related_concepts=list(self.related_concepts),
            detector=self.detector,
            detector_version=self.detector_version,
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["fault_domain"] = self.fault_domain.value
        data["alignment_quality"] = self.alignment_quality.value
        data["confidence_band"] = self.confidence_band.value if self.confidence_band else None
        data["code"] = self.code.value if self.code else None
        data["alignment"] = self.alignment.to_dict() if self.alignment else None
        return data


def _inconclusive(
    *,
    code: DiagnosticCode,
    hypothesis_code: str,
    hypothesis: str,
    captures: list[CaptureObservation],
    alignment: AlignmentResult | None,
    supporting_evidence: list[str],
    supporting_events: Iterable[DiagnosticEvent] = (),
    contradicting_evidence: list[str] | None = None,
    missing_evidence: list[str] | None = None,
    suggested_next_test: str = "Collect a second capture point and repeat the comparison.",
    warnings: list[str] | None = None,
    confidence: float = 0.0,
    related_concepts: list[str] | None = None,
) -> ComparisonResult:
    return ComparisonResult(
        status="comparison_inconclusive",
        fault_domain=FaultDomain.INCONCLUSIVE,
        hypothesis_code=hypothesis_code,
        hypothesis=hypothesis,
        supporting_event_ids=[e.event_id for e in supporting_events],
        supporting_evidence=supporting_evidence,
        contradicting_evidence=list(contradicting_evidence or []),
        capture_points_used=[c.capture_id for c in captures],
        alignment_quality=alignment.quality if alignment else AlignmentQuality.INCONCLUSIVE,
        alignment=alignment,
        confidence=confidence,
        missing_evidence=list(missing_evidence or []),
        suggested_next_test=suggested_next_test,
        related_concepts=list(related_concepts or ["diagnosis.comparison", "diagnosis.uncertainty"]),
        code=code,
        warnings=list(warnings or []),
    )


def _decoder_localization(
    input_obs: CaptureObservation,
    outcomes: list[DecoderOutcome],
    alignment: AlignmentResult | None,
) -> ComparisonResult | None:
    failures = [outcome for outcome in outcomes if not outcome.succeeded]
    successes = [outcome for outcome in outcomes if outcome.succeeded]
    if not failures or not successes:
        return None
    defects = input_obs.defects_by_family()
    if defects:
        return None
    if not input_obs.checks_completed:
        return _inconclusive(
            code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
            hypothesis_code="comparison.decoder_comparison_missing_baseline",
            hypothesis=(
                "Decoder outcomes differ, but no completed input checks support calling the "
                "captured input clean; decoder-specific attribution remains inconclusive"
            ),
            captures=[input_obs],
            alignment=alignment,
            supporting_evidence=["Decoder outcomes: " + "; ".join(
                f"{o.name}={'ok' if o.succeeded else 'failed'}" for o in outcomes
            )],
            missing_evidence=["completed input checks showing the capture is clean"],
            suggested_next_test="Run transport, timestamp, and media decode checks on the saved capture before comparing decoders.",
            warnings=["Missing checks are not treated as passed"],
        )
    supporting = [
        f"Input capture '{input_obs.capture_id}' had no defect observations in completed checks: "
        + ", ".join(sorted(input_obs.checked_families()))
    ]
    supporting.extend(
        f"{outcome.name} failed with: {'; '.join(outcome.errors) or 'no error text supplied'}"
        for outcome in failures
    )
    supporting.extend(f"{outcome.name} succeeded on the same input" for outcome in successes)
    return ComparisonResult(
        status="localized",
        fault_domain=FaultDomain.DECODER_OR_PLAYER,
        hypothesis_code="comparison.decoder_or_player_compatibility",
        hypothesis=(
            "The captured input showed no analyzed defects, but at least one decoder/player failed "
            "while another succeeded; decoder/player compatibility is the likely fault domain"
        ),
        supporting_evidence=supporting,
        contradicting_evidence=[],
        capture_points_used=[input_obs.capture_id],
        alignment_quality=alignment.quality if alignment else AlignmentQuality.INCONCLUSIVE,
        alignment=alignment,
        confidence=0.82,
        missing_evidence=["A decoder failure reproduced on a second independent input file would further isolate the issue"],
        suggested_next_test="Reproduce the failure with the same capture in another player/decoder and compare codec/container support.",
        related_concepts=["video.decoding", "audio.decoding", "diagnosis.comparison"],
    )


def _clock_and_interval_notes(
    captures: list[CaptureObservation],
    alignment: AlignmentResult,
) -> tuple[list[str], list[str], ComparisonResult | None]:
    warnings: list[str] = []
    missing: list[str] = []
    for obs in captures:
        if obs.clock_source in ("unknown", "system_wall") or (
            obs.clock_offset_estimate is not None and abs(obs.clock_offset_estimate) > 0.5
        ):
            warnings.append(
                f"Capture {obs.capture_id} clock source is '{obs.clock_source}'"
                + (f" with offset estimate {obs.clock_offset_estimate:.3f}s" if obs.clock_offset_estimate is not None else "")
                + "; cross-capture wall times may be unsynchronized (CMP_CLOCKS_UNSYNCHRONIZED)"
            )
        if alignment.time_offset_s is not None and abs(alignment.time_offset_s) > 0.05:
            warnings.append(
                f"Media alignment applied {alignment.time_offset_s:+.3f}s offset between "
                f"{alignment.capture_a_id} and {alignment.capture_b_id}; wall-clock times are not assumed comparable"
            )
        if obs.window_start is None or obs.window_end is None:
            missing.append(f"capture window start/end for {obs.capture_id}")
    if len(captures) >= 2:
        a, b = captures[0], captures[1]
        if None not in (a.window_start, a.window_end, b.window_start, b.window_end):
            shift = alignment.time_offset_s
            if shift is not None:
                a_start, a_end = a.window_start + shift, a.window_end + shift
                overlap = min(a_end, b.window_end) >= max(a_start, b.window_start)
                if not overlap:
                    return warnings, missing, _inconclusive(
                        code=DiagnosticCode.CMP_INTERVALS_NOT_OVERLAPPING,
                        hypothesis_code="comparison.intervals_not_overlapping",
                        hypothesis="Capture intervals do not overlap after media-time alignment, so matched comparison is not possible",
                        captures=captures,
                        alignment=alignment,
                        supporting_evidence=[
                            f"Shifted interval for {a.capture_id}: [{a_start:.3f}, {a_end:.3f}]",
                            f"Interval for {b.capture_id}: [{b.window_start:.3f}, {b.window_end:.3f}]",
                        ],
                        missing_evidence=["overlapping captures of the same media time span"],
                        suggested_next_test="Recapture the receiver while the source reference capture is active.",
                        warnings=warnings,
                    )
    return warnings, missing, None


def compare_captures(
    captures: Iterable[CaptureObservation],
    alignment: AlignmentResult | None = None,
    *,
    decoder_outcomes: Iterable[DecoderOutcome] | None = None,
) -> ComparisonResult:
    """Compare capture points and return an explainable fault-domain hypothesis.

    Alignment is mandatory for a definitive multi-capture result. Single-receiver
    observations stay inconclusive even when a defect is obvious.
    """
    obs = list(captures)
    if not obs:
        return ComparisonResult(
            status="comparison_inconclusive",
            fault_domain=FaultDomain.INCONCLUSIVE,
            hypothesis_code="comparison.no_captures",
            hypothesis="No capture observations were supplied for comparison",
            supporting_evidence=["Comparison input was empty"],
            missing_evidence=["at least one capture"],
            suggested_next_test="Attach a receiver capture or source reference capture.",
        )
    # Decoder comparison can localize a failure from one input capture without
    # needing cross-capture alignment, but never without a clean-input baseline.
    if decoder_outcomes:
        outcomes = list(decoder_outcomes)
        input_obs = next((c for c in obs if c.role == CaptureRole.LOCAL_FILE_REFERENCE), obs[0])
        decoder_result = _decoder_localization(input_obs, outcomes, alignment)
        if decoder_result is not None:
            return decoder_result
        failures = [outcome for outcome in outcomes if not outcome.succeeded]
        successes = [outcome for outcome in outcomes if outcome.succeeded]
        if failures and not successes and not input_obs.defects_by_family() and input_obs.checks_completed:
            return _inconclusive(
                code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                hypothesis_code="comparison.decoder_all_failed",
                hypothesis=(
                    "Every tested decoder failed on a captured input that has no analyzed defects; "
                    "decoder/player compatibility cannot be isolated without a successful comparison decoder"
                ),
                captures=[input_obs],
                alignment=alignment,
                supporting_evidence=[
                    f"Input capture {input_obs.capture_id} had no observed defects in completed checks",
                    "Failed decoders: " + "; ".join(
                        f"{o.name} ({'; '.join(o.errors) or 'no error text supplied'})" for o in failures
                    ),
                ],
                missing_evidence=["a decoder/player that succeeds on the same saved capture"],
                suggested_next_test="Try another independent player/decoder and verify codec/container support.",
                related_concepts=["video.decoding", "audio.decoding", "diagnosis.uncertainty"],
                confidence=0.3,
            )
    if len(obs) == 1:
        single = obs[0]
        defects = single.defects_by_family()
        if not defects:
            if not single.checked_families():
                return _inconclusive(
                    code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                    hypothesis_code="comparison.no_checks_completed",
                    hypothesis="No defect events were observed, but no completed checks establish that the capture is clean",
                    captures=obs,
                    alignment=alignment,
                    supporting_evidence=["No defect events were present"],
                    missing_evidence=["completed checks covering transport, timestamps, and media"],
                    suggested_next_test="Run the full diagnostic suite on the capture.",
                )
            return ComparisonResult(
                status="no_defect_observed",
                fault_domain=FaultDomain.INCONCLUSIVE,
                hypothesis_code="comparison.no_defect_observed",
                hypothesis="No analyzed defect was observed in the single capture; this does not prove the stream is fault-free",
                supporting_evidence=[
                    "Completed checks with no warning/error observations: " + ", ".join(sorted(single.checked_families()))
                ],
                capture_points_used=[single.capture_id],
                alignment_quality=alignment.quality if alignment else AlignmentQuality.INCONCLUSIVE,
                alignment=alignment,
                confidence=0.5,
                missing_evidence=["a second capture point and/or independent decoder comparison"],
                suggested_next_test="Add an independent decoder/player comparison or a second capture point if a problem is reported.",
                related_concepts=["diagnosis.comparison", "diagnosis.uncertainty"],
            )
        all_events = [event for events in defects.values() for event in events]
        if single.is_source and single.trustworthy_source()[0]:
            return ComparisonResult(
                status="localized",
                fault_domain=FaultDomain.SOURCE_OR_UPSTREAM,
                hypothesis_code="comparison.source_side_defect",
                hypothesis=(
                    "A trustworthy source-side capture contains defect observations; source/origin or "
                    "upstream contribution is likely, but downstream persistence was not observed"
                ),
                supporting_event_ids=[e.event_id for e in all_events],
                supporting_evidence=[
                    f"Defect families at source-side capture {single.capture_id}: {', '.join(sorted(defects))}"
                ],
                contradicting_evidence=[],
                capture_points_used=[single.capture_id],
                alignment_quality=AlignmentQuality.INCONCLUSIVE,
                alignment=alignment,
                confidence=0.55,
                missing_evidence=["a downstream receiver capture to confirm the defect persists"],
                suggested_next_test="Capture the same stream at a receiver while this source-side condition occurs.",
                related_concepts=["diagnosis.comparison", "diagnosis.fault_isolation"],
            )
        return _inconclusive(
            code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
            hypothesis_code="comparison.single_vantage_inconclusive",
            hypothesis=(
                "A defect was observed at one receiver-side capture; without a source-side capture or a "
                "second receiver path, source-vs-path attribution is inconclusive"
            ),
            captures=obs,
            alignment=alignment,
            supporting_evidence=[
                f"Receiver capture {single.capture_id} observed defect families: {', '.join(sorted(defects))}"
            ],
            supporting_events=all_events,
            contradicting_evidence=[],
            missing_evidence=[
                "source-side reference capture",
                "or a second independent receiver/path capture",
                "or an independent decoder comparison on the same saved capture",
            ],
            suggested_next_test=(
                "Save/share this capture manifest, compare an independent decoder on the same artifact, "
                "or collect a source reference/second receiver capture."
            ),
            related_concepts=["diagnosis.single_vantage", "diagnosis.comparison", "diagnosis.uncertainty"],
        )
    if alignment is None or not alignment.conclusive:
        evidence = ["No conclusive alignment result was supplied"] if alignment is None else list(alignment.reasons)
        missing = ["reliable alignment of the two captures"]
        if alignment is not None:
            evidence.extend(alignment.reasons or ["Alignment result was marked inconclusive"])
            missing.extend(alignment.warnings)
        return _inconclusive(
            code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
            hypothesis_code="comparison.alignment_inconclusive",
            hypothesis=(
                "Captures could not be aligned reliably enough for a definitive comparison; "
                "packet or media identity is not assumed across remuxing, transcoding, or timestamp restamping"
            ),
            captures=obs,
            alignment=alignment,
            supporting_evidence=evidence,
            missing_evidence=missing,
            suggested_next_test=(
                "Capture the same source timeline at both points without remuxing/transcoding, or provide "
                "a format with comparable sequence/segment metadata."
            ),
            confidence=0.0,
        )
    warnings, missing, interval_result = _clock_and_interval_notes(obs, alignment)
    if interval_result is not None:
        return interval_result

    sources = [c for c in obs if c.is_source]
    receivers = [c for c in obs if c.is_receiver]

    def events_for(observations: list[CaptureObservation], family: str) -> list[DiagnosticEvent]:
        return [e for c in observations for e in c.defects_by_family().get(family, [])]

    if sources and receivers:
        source = sources[0]
        source_trusted, trust_reasons = source.trustworthy_source()
        source_defects = source.defects_by_family()
        receiver_defects_all: dict[str, list[DiagnosticEvent]] = {}
        for receiver in receivers:
            for family, events in receiver.defects_by_family().items():
                receiver_defects_all.setdefault(family, []).extend(events)
        shared_families = sorted(set(source_defects) & set(receiver_defects_all))
        if source_defects and receiver_defects_all and source_trusted:
            if not shared_families:
                return _inconclusive(
                    code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                    hypothesis_code="comparison.unmatched_defects",
                    hypothesis=(
                        "Source and receiver captures show different defect families; the observations "
                        "cannot be attributed to one transmitted defect without further evidence"
                    ),
                    captures=[source, *receivers],
                    alignment=alignment,
                    supporting_events=[e for e in source_defects.values() for e in e],
                    supporting_evidence=[
                        f"Source defects: {', '.join(sorted(source_defects))}",
                        f"Receiver defects: {', '.join(sorted(receiver_defects_all))}",
                    ],
                    missing_evidence=["aligned matching observations of the same defect"],
                    suggested_next_test="Review event timelines together and capture again with tighter alignment.",
                    warnings=warnings,
                )
            matching_events = [e for family in shared_families for e in source_defects[family]]
            matching_events.extend(e for family in shared_families for e in receiver_defects_all[family])
            if any(r.nonartifact_drops() for r in receivers):
                return _inconclusive(
                    code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                    hypothesis_code="comparison.receiver_capture_drops",
                    hypothesis=(
                        "The defect is present at the source and receiver, but receiver capture drops "
                        "reduce confidence that all downstream observations reflect the transmitted stream"
                    ),
                    captures=[source, *receivers],
                    alignment=alignment,
                    supporting_events=matching_events,
                    supporting_evidence=[
                        f"Shared defect family/families: {', '.join(shared_families)}",
                        "Source capture was considered trustworthy: " + "; ".join(trust_reasons or ["no trust issues detected"]),
                    ],
                    missing_evidence=["a receiver capture with verified drop-free acquisition"],
                    suggested_next_test="Repeat receiver acquisition with drop counters and verify artifact integrity.",
                    warnings=warnings,
                )
            return ComparisonResult(
                status="localized",
                fault_domain=FaultDomain.SOURCE_OR_UPSTREAM,
                hypothesis_code="comparison.source_or_upstream_defect",
                hypothesis=(
                    "The same defect family is present at a trustworthy source-side capture and persists "
                    "at a downstream receiver capture; source/origin or upstream contribution is likely"
                ),
                supporting_event_ids=[e.event_id for e in matching_events],
                supporting_evidence=[
                    f"Shared defect family/families: {', '.join(shared_families)}",
                    f"Trustworthy source capture: {source.capture_id}",
                    f"Receiver capture(s) also observe the defect: {', '.join(r.capture_id for r in receivers)}",
                    f"Alignment quality: {alignment.quality.value} (offset {alignment.time_offset_s})",
                ],
                contradicting_evidence=[
                    f"Candidate defect families observed but not shared: {', '.join(sorted(set(source_defects) ^ set(receiver_defects_all)))}"
                ]
                if set(source_defects) ^ set(receiver_defects_all)
                else [],
                capture_points_used=[source.capture_id, *[r.capture_id for r in receivers]],
                alignment_quality=alignment.quality,
                alignment=alignment,
                confidence=min(0.92, max(0.6, alignment.confidence * 0.35 + 0.62)),
                missing_evidence=[
                    "Source-side capture trust assumed from artifact integrity and metadata"
                ],
                suggested_next_test="Check encoder/origin logs or capture at a point upstream of the source reference to narrow the origin.",
                related_concepts=["diagnosis.comparison", "diagnosis.fault_isolation"],
                warnings=warnings,
            )
        if source_defects and receiver_defects_all and not source_trusted:
            return _inconclusive(
                code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                hypothesis_code="comparison.untrusted_source_capture",
                hypothesis=(
                    "Defects appear at both capture points, but the source-side capture is not trustworthy "
                    "enough to establish that the defect was already present at the source"
                ),
                captures=[source, *receivers],
                alignment=alignment,
                supporting_evidence=[f"Source trust issues: {'; '.join(trust_reasons)}"],
                missing_evidence=["a trustworthy source reference capture with verified artifact and drop-free capture"],
                suggested_next_test="Recapture at the origin with verified artifact hash and capture-drop statistics.",
                warnings=warnings,
            )
        if source_defects and not receiver_defects_all:
            return _inconclusive(
                code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                hypothesis_code="comparison.source_defect_not_observed_downstream",
                hypothesis=(
                    "A defect was observed at the source-side capture but not at the receiver capture; "
                    "the observations are contradictory and do not localize a single fault domain"
                ),
                captures=[source, *receivers],
                alignment=alignment,
                supporting_events=[e for events in source_defects.values() for e in events],
                supporting_evidence=[
                    f"Source defect families: {', '.join(sorted(source_defects))}",
                    "Receiver capture had no warning/error observations in analyzed checks",
                ],
                contradicting_evidence=["Source-side defect was not observed downstream"],
                missing_evidence=["aligned receiver checks covering the source defect families"],
                suggested_next_test="Verify the receiver capture overlaps the defect interval and rerun media/transport checks.",
                warnings=warnings,
            )
        # Source has no defect observations; receiver has defects (or neither has).
        if receiver_defects_all:
            if not source_trusted:
                return _inconclusive(
                    code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                    hypothesis_code="comparison.untrusted_source_capture",
                    hypothesis=(
                        "The defect appears only at the receiver, but the source capture is not trustworthy "
                        "enough to exclude a source-side contribution"
                    ),
                    captures=[source, *receivers],
                    alignment=alignment,
                    supporting_events=[e for events in receiver_defects_all.values() for e in events],
                    supporting_evidence=[f"Source trust issues: {'; '.join(trust_reasons)}"],
                    missing_evidence=["trustworthy source-side reference capture"],
                    suggested_next_test="Recapture at the origin with verified artifact hash and drop-free capture.",
                    warnings=warnings,
                )
            missing_source_checks = [
                family
                for family in receiver_defects_all
                if not source.clean_for(family)
            ]
            if missing_source_checks:
                return _inconclusive(
                    code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                    hypothesis_code="comparison.source_check_missing",
                    hypothesis=(
                        "The receiver has defects, but the source capture does not include completed checks "
                        "for those families; a clean source cannot be assumed"
                    ),
                    captures=[source, *receivers],
                    alignment=alignment,
                    supporting_events=[e for events in receiver_defects_all.values() for e in events],
                    supporting_evidence=[
                        f"Receiver defect families: {', '.join(sorted(receiver_defects_all))}",
                        f"Source completed check families: {', '.join(sorted(source.checked_families())) or 'none'}",
                    ],
                    missing_evidence=[f"completed source checks for: {', '.join(sorted(missing_source_checks))}"],
                    suggested_next_test="Run matching transport/timestamp/media checks on the source reference capture.",
                    warnings=warnings,
                )
            if any(r.nonartifact_drops() for r in receivers):
                return _inconclusive(
                    code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                    hypothesis_code="comparison.receiver_capture_drops",
                    hypothesis=(
                        "The source capture appears clean while only receiver observations show defects, "
                        "but receiver capture drops could explain or contribute to those defects"
                    ),
                    captures=[source, *receivers],
                    alignment=alignment,
                    supporting_events=[e for events in receiver_defects_all.values() for e in events],
                    supporting_evidence=[
                        "Receiver capture reports nonzero drop statistics; a clean intermediate path cannot be inferred"
                    ],
                    missing_evidence=["a drop-free receiver capture"],
                    suggested_next_test="Repeat receiver acquisition and verify capture drop statistics before attributing the path.",
                    warnings=warnings,
                )
            receiver_events = [e for events in receiver_defects_all.values() for e in events]
            receiver_conf = 0.7
            if any(receiver.nonartifact_drops() for receiver in receivers):
                receiver_conf = 0.45
            return ComparisonResult(
                status="localized",
                fault_domain=FaultDomain.BETWEEN_CAPTURE_POINTS,
                hypothesis_code="comparison.between_capture_points_defect",
                hypothesis=(
                    "The source-side capture appears clean for the affected checks and the defect appears "
                    "at the receiver capture; the delivery path or receiver-side acquisition between those "
                    "capture points is likely implicated"
                ),
                supporting_event_ids=[e.event_id for e in receiver_events],
                supporting_evidence=[
                    f"Receiver defect families: {', '.join(sorted(receiver_defects_all))}",
                    f"Source capture {source.capture_id} was clean for: {', '.join(sorted(receiver_defects_all))}",
                    f"Alignment quality: {alignment.quality.value} (offset {alignment.time_offset_s})",
                ],
                contradicting_evidence=[],
                capture_points_used=[source.capture_id, *[r.capture_id for r in receivers]],
                alignment_quality=alignment.quality,
                alignment=alignment,
                confidence=min(0.88, max(0.55, alignment.confidence * 0.3 + receiver_conf)),
                missing_evidence=["Independent verification at an intermediate network point or decoder comparison"],
                suggested_next_test=(
                    "Capture at a second receiver/network point and run an independent decoder comparison on the saved artifact."
                ),
                related_concepts=["diagnosis.comparison", "diagnosis.fault_isolation", "network.packet_loss"],
                warnings=warnings,
            )
        # No defects at either capture.
        if not source.checked_families() or not any(r.checked_families() for r in receivers):
            return _inconclusive(
                code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                hypothesis_code="comparison.clean_checks_missing",
                hypothesis=(
                    "No defect events were observed, but one or both captures lack completed checks; "
                    "the absence of observed faults cannot be treated as a clean result"
                ),
                captures=[source, *receivers],
                alignment=alignment,
                supporting_evidence=["No warning/error defect events were present"],
                missing_evidence=["completed checks on both captures covering transport, timestamps, and media"],
                suggested_next_test="Run the full diagnostic suite on both saved captures.",
                warnings=warnings,
            )
        return ComparisonResult(
            status="no_defect_observed",
            fault_domain=FaultDomain.INCONCLUSIVE,
            hypothesis_code="comparison.no_defect_observed",
            hypothesis=(
                "No analyzed defect was observed at either the trustworthy source-side capture or the receiver "
                "capture; no fault domain is implicated by these checks"
            ),
            supporting_evidence=[
                f"Source completed checks: {', '.join(sorted(source.checked_families()))}",
                "Receivers completed checks: " + "; ".join(
                    f"{r.capture_id}=" + ",".join(sorted(r.checked_families())) for r in receivers
                ),
                f"Alignment quality: {alignment.quality.value}",
            ],
            capture_points_used=[source.capture_id, *[r.capture_id for r in receivers]],
            alignment_quality=alignment.quality,
            alignment=alignment,
            confidence=min(0.8, max(0.45, alignment.confidence * 0.4 + 0.3)),
            missing_evidence=["longer monitoring duration or a decoder-specific reproduction"],
            suggested_next_test="If a player still fails, compare an independent decoder on the same capture and extend capture duration.",
            related_concepts=["diagnosis.comparison", "diagnosis.uncertainty"],
            warnings=warnings,
        )
    if len(receivers) >= 2 and not sources:
        first, second = receivers[0], receivers[1]
        d1, d2 = first.defects_by_family(), second.defects_by_family()
        if d1 and d2:
            common = sorted(set(d1) & set(d2))
            hypothesis = (
                "Both receiver captures observe the same defect family; it could originate at the source/"
                "upstream or on a shared path, so source-vs-path attribution remains inconclusive"
                if common
                else "The two receiver captures show different defect families; no single fault domain is supported"
            )
            return _inconclusive(
                code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                hypothesis_code="comparison.two_receivers_inconclusive",
                hypothesis=hypothesis,
                captures=receivers,
                alignment=alignment,
                supporting_events=[e for events in (*d1.values(), *d2.values()) for e in events],
                supporting_evidence=[
                    f"{first.capture_id} defects: {', '.join(sorted(d1))}",
                    f"{second.capture_id} defects: {', '.join(sorted(d2))}",
                ],
                missing_evidence=["a trustworthy source-side reference capture"],
                suggested_next_test="Obtain a source/encoder reference capture or capture upstream of the shared path.",
                warnings=warnings,
            )
        if bool(d1) != bool(d2):
            failing, clean = (first, second) if d1 else (second, first)
            fault_families = d1 if d1 else d2
            if not all(clean.clean_for(family) for family in fault_families):
                return _inconclusive(
                    code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                    hypothesis_code="comparison.receiver_clean_checks_missing",
                    hypothesis=(
                        "One receiver capture shows defects while the other does not, but the other capture "
                        "lacks completed checks for those defect families"
                    ),
                    captures=receivers,
                    alignment=alignment,
                    supporting_events=[e for events in fault_families.values() for e in events],
                    supporting_evidence=[
                        f"Failing receiver: {failing.capture_id} ({', '.join(sorted(fault_families))})",
                        f"Other receiver completed checks: {', '.join(sorted(clean.checked_families())) or 'none'}",
                    ],
                    missing_evidence=[f"completed checks on {clean.capture_id}"],
                    suggested_next_test="Run matching checks on the clean receiver capture.",
                    warnings=warnings,
                )
            if failing.nonartifact_drops():
                return _inconclusive(
                    code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                    hypothesis_code="comparison.receiver_capture_drops",
                    hypothesis=(
                        "Only one receiver path shows defects, but that receiver capture reports drops; "
                        "the local capture process cannot be separated from the delivery path"
                    ),
                    captures=receivers,
                    alignment=alignment,
                    supporting_events=[e for events in fault_families.values() for e in events],
                    supporting_evidence=["The failing receiver capture reports nonzero capture drops"],
                    missing_evidence=["a drop-free capture on the failing receiver path"],
                    suggested_next_test="Repeat the failing receiver capture with verified drop-free acquisition.",
                    warnings=warnings,
                )
            return ComparisonResult(
                status="localized",
                fault_domain=FaultDomain.BETWEEN_CAPTURE_POINTS,
                hypothesis_code="comparison.path_specific_defect",
                hypothesis=(
                    "The defect appears on one receiver path while another receiver capture is clean for "
                    "those checks; a path between the capture points to the failing receiver is likely implicated"
                ),
                supporting_event_ids=[e.event_id for events in fault_families.values() for e in events],
                supporting_evidence=[
                    f"Failing receiver {failing.capture_id} defect families: {', '.join(sorted(fault_families))}",
                    f"Other receiver {clean.capture_id} was clean for: {', '.join(sorted(fault_families))}",
                    f"Alignment quality: {alignment.quality.value}",
                ],
                contradicting_evidence=[],
                capture_points_used=[first.capture_id, second.capture_id],
                alignment_quality=alignment.quality,
                alignment=alignment,
                confidence=min(0.82, max(0.5, alignment.confidence * 0.35 + 0.45)),
                missing_evidence=["source-side reference capture to rule out source content affecting paths differently"],
                suggested_next_test="Add a source reference capture or an intermediate network capture and compare decoders.",
                related_concepts=["diagnosis.comparison", "diagnosis.fault_isolation"],
                warnings=warnings,
            )
        if not first.checked_families() or not second.checked_families():
            return _inconclusive(
                code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
                hypothesis_code="comparison.clean_checks_missing",
                hypothesis="No defects observed, but completed checks are missing on one or both receivers",
                captures=receivers,
                alignment=alignment,
                supporting_evidence=["No defect events were present"],
                missing_evidence=["completed checks on both receiver captures"],
                suggested_next_test="Run matching diagnostic checks on both captures.",
                warnings=warnings,
            )
        return ComparisonResult(
            status="no_defect_observed",
            fault_domain=FaultDomain.INCONCLUSIVE,
            hypothesis_code="comparison.no_defect_observed",
            hypothesis="No analyzed defect was observed on either receiver capture",
            supporting_evidence=[
                f"{first.capture_id} and {second.capture_id} completed checks without warning/error observations"
            ],
            capture_points_used=[first.capture_id, second.capture_id],
            alignment_quality=alignment.quality,
            alignment=alignment,
            confidence=min(0.78, alignment.confidence * 0.5 + 0.3),
            missing_evidence=["source-side reference capture"],
            suggested_next_test="Add a source reference capture or reproduce the reported failure with another decoder.",
            related_concepts=["diagnosis.comparison", "diagnosis.uncertainty"],
            warnings=warnings,
        )
    # Two source references are not a source-vs-receiver comparison.
    return _inconclusive(
        code=DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
        hypothesis_code="comparison.roles_incomparable",
        hypothesis="The supplied capture roles do not form a source-vs-path or multi-receiver comparison",
        captures=obs,
        alignment=alignment,
        supporting_evidence=[f"Roles: {', '.join(c.role.value for c in obs)}"],
        missing_evidence=["a receiver capture paired with a source reference, or two receiver captures"],
        suggested_next_test="Attach a receiver capture and compare it with the source reference.",
        warnings=warnings,
    )
