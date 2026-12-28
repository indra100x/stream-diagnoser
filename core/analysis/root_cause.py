from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from core.analysis.correlation import (
    CorrelationGroup,
    correlate_events,
    event_code,
    event_family_label,
    event_interval,
    is_audio_silence,
    is_bitrate_change,
    is_decoder_error,
    is_discontinuity_flag,
    is_timestamp_issue,
    is_transport_corruption,
    same_scope,
)
from core.models.capture_point import CapturePoint
from core.models.codes import DiagnosticCode, code_info
from core.models.diagnostic_event import DiagnosticEvent, EventNature, Severity
from core.models.finding import AlignmentQuality, ConfidenceBand, FaultDomain, Finding

ENGINE_VERSION = "1.0.0"
DETECTOR_NAME = "analysis.root_cause"
DEFAULT_TOLERANCE_S = 0.5


@dataclass(frozen=True)
class RootCauseRule:
    """Metadata describing one deterministic root-cause rule."""

    rule_id: str
    hypothesis_code: str
    title: str
    description: str
    related_concepts: tuple[str, ...] = ("diagnosis.correlation", "diagnosis.fault_isolation")
    version: str = ENGINE_VERSION


RULES: tuple[RootCauseRule, ...] = (
    RootCauseRule(
        rule_id="audio_transport_corruption",
        hypothesis_code="hypothesis.audio_transport_corruption",
        title="Audio transport corruption",
        description=(
            "Correlates overlapping audio transport corruption, audio timestamp gaps, and optional "
            "audio decoder interruptions; checks whether video-side defects contradict the pattern."
        ),
        related_concepts=(
            "diagnosis.correlation",
            "diagnosis.fault_isolation",
            "audio.gaps",
            "mpegts.continuity",
        ),
    ),
    RootCauseRule(
        rule_id="video_transport_corruption",
        hypothesis_code="hypothesis.video_transport_corruption",
        title="Video transport corruption",
        description=(
            "Correlates overlapping video transport corruption, video timestamp gaps, and optional "
            "video decoder interruptions; checks whether audio-side defects contradict the pattern."
        ),
        related_concepts=(
            "diagnosis.correlation",
            "diagnosis.fault_isolation",
            "video.frames",
            "mpegts.continuity",
        ),
    ),
    RootCauseRule(
        rule_id="multi_track_transport_corruption",
        hypothesis_code="hypothesis.multi_track_transport_corruption",
        title="Multi-track transport corruption",
        description=(
            "Correlates transport/timestamp defects affecting multiple tracks in the same interval "
            "without claiming one track remained continuous."
        ),
    ),
    RootCauseRule(
        rule_id="timestamp_discontinuity_not_loss",
        hypothesis_code="hypothesis.timestamp_discontinuity_not_loss",
        title="Timestamp discontinuity rather than packet loss",
        description=(
            "Recognizes a timestamp jump matched with an explicit discontinuity indicator or timestamp "
            "discontinuity observation and reports whether coincident transport corruption prevents "
            "excluding loss."
        ),
        related_concepts=(
            "timestamps.discontinuity",
            "diagnosis.correlation",
            "diagnosis.fault_isolation",
        ),
    ),
    RootCauseRule(
        rule_id="decoder_or_player_compatibility",
        hypothesis_code="hypothesis.decoder_or_player_compatibility",
        title="Decoder/player compatibility",
        description=(
            "When one independent decoder succeeds and another fails on the same captured input and "
            "input transport/timestamp checks are clean, identifies decoder/player compatibility as likely."
        ),
        related_concepts=(
            "video.decoding",
            "audio.decoding",
            "diagnosis.fault_isolation",
            "diagnosis.comparison",
        ),
    ),
    RootCauseRule(
        rule_id="decoder_error_unlocalized",
        hypothesis_code="hypothesis.decoder_error_origin_unlocalized",
        title="Decoder error with unresolved origin",
        description=(
            "Records decoder error observations without a matched transport/timestamp correlation and "
            "keeps the origin inconclusive until coverage and an independent decoder comparison exist."
        ),
        related_concepts=(
            "video.decoding",
            "audio.decoding",
            "diagnosis.uncertainty",
        ),
    ),
    RootCauseRule(
        rule_id="audio_silence_without_correlated_damage",
        hypothesis_code="hypothesis.audio_silence_without_correlated_damage",
        title="Decoded silence without correlated transport or decoder damage",
        description=(
            "Reports decoded PCM silence without overlapping audio transport, timestamp-gap, or decoder "
            "defects; treats intentional content or encoder/level settings as competing explanations."
        ),
        related_concepts=(
            "audio.silence",
            "audio.decoding",
            "diagnosis.uncertainty",
        ),
    ),
    RootCauseRule(
        rule_id="bitrate_change_competing_causes",
        hypothesis_code="hypothesis.bitrate_change_competing_causes",
        title="Bitrate change with competing causes",
        description=(
            "Reports bitrate changes without overlapping transport/timestamp/decoder defects; lists "
            "variable-bitrate content and encoder rate control as competing explanations."
        ),
        related_concepts=(
            "buffering.rate",
            "network.throughput",
            "diagnosis.uncertainty",
        ),
    ),
)


@dataclass(frozen=True)
class _OutcomeView:
    name: str
    succeeded: bool
    errors: tuple[str, ...]


def _normalize_outcomes(outcomes: Iterable[Any]) -> list[_OutcomeView]:
    views: list[_OutcomeView] = []
    for outcome in outcomes:
        if isinstance(outcome, dict):
            name = str(outcome.get("name", "unnamed_decoder"))
            succeeded = bool(outcome.get("succeeded", False))
            raw_errors = outcome.get("errors", ())
        else:
            name = str(getattr(outcome, "name", "unnamed_decoder"))
            succeeded = bool(getattr(outcome, "succeeded", False))
            raw_errors = getattr(outcome, "errors", ())
        if isinstance(raw_errors, str):
            errors: tuple[str, ...] = (raw_errors,) if raw_errors else ()
        else:
            errors = tuple(str(item) for item in raw_errors if str(item))
        views.append(_OutcomeView(name=name, succeeded=succeeded, errors=errors))
    return views


def _related_concepts(events: Iterable[DiagnosticEvent], extra: Iterable[str]) -> list[str]:
    concepts: list[str] = list(extra)
    for event in events:
        code = event_code(event)
        if code is None:
            continue
        try:
            concepts.extend(code_info(code).related_concepts)
        except (ValueError, KeyError):
            continue
    return list(dict.fromkeys(concepts))


def _source_context(capture_points: Sequence[CapturePoint]) -> tuple[str, str, str | None]:
    refs = [cp for cp in capture_points if getattr(cp.role, "value", cp.role) == "source_reference"]
    if refs:
        labels = ", ".join(f"{cp.capture_id} ({cp.host_label or 'host unknown'})" for cp in refs)
        return (
            f"A source-side reference capture is available ({labels}); origin attribution still requires a matching comparison.",
            f"Source-side reference capture present: {labels}",
            None,
        )
    return (
        "No source-side reference capture is available, so source-vs-delivery-path origin is not established.",
        "Source-side reference capture: not supplied",
        "source-side reference capture from the origin/encoder (or a second receiver path)",
    )


def _source_context_decoder(capture_points: Sequence[CapturePoint]) -> tuple[str, str, str | None]:
    refs = [cp for cp in capture_points if getattr(cp.role, "value", cp.role) == "source_reference"]
    if refs:
        labels = ", ".join(cp.capture_id for cp in refs)
        return (
            f"A source-side reference capture is available ({labels}); it is not required for this decoder-local test.",
            f"Source-side reference capture present: {labels}",
            None,
        )
    return (
        "No source-side reference capture is available; it is not required for this decoder-local test.",
        "Source-side reference capture: not supplied",
        None,
    )


def _overlaps_window(
    event: DiagnosticEvent,
    start: float | None,
    end: float | None,
    *,
    tolerance_s: float,
) -> bool:
    if start is None:
        return False
    event_start, event_end = event_interval(event)
    if event_start is None or event_end is None:
        return False
    window_end = end if end is not None else start
    return event_start <= window_end + tolerance_s and start <= event_end + tolerance_s


def _video_defects(
    events: Sequence[DiagnosticEvent],
    start: float | None,
    end: float | None,
    *,
    tolerance_s: float,
) -> list[DiagnosticEvent]:
    found: list[DiagnosticEvent] = []
    for event in events:
        if event_family_label(event) != "video":
            continue
        if not (is_transport_corruption(event) or is_timestamp_issue(event)):
            continue
        if _overlaps_window(event, start, end, tolerance_s=tolerance_s):
            found.append(event)
    return found


def _audio_defects(
    events: Sequence[DiagnosticEvent],
    start: float | None,
    end: float | None,
    *,
    tolerance_s: float,
) -> list[DiagnosticEvent]:
    found: list[DiagnosticEvent] = []
    for event in events:
        if event_family_label(event) != "audio":
            continue
        if not (is_transport_corruption(event) or is_timestamp_issue(event) or is_decoder_error(event)):
            continue
        if _overlaps_window(event, start, end, tolerance_s=tolerance_s):
            found.append(event)
    return found


def _video_coverage_checks(checks: Sequence[str]) -> list[str]:
    matches: list[str] = []
    for check in checks:
        lowered = check.lower()
        if "video" not in lowered:
            continue
        if any(token in lowered for token in ("transport", "continuity", "timestamp", "timestamps", "pts", "pcr")):
            matches.append(check)
    return matches


def _transport_coverage_checks(checks: Sequence[str]) -> list[str]:
    return [
        check
        for check in checks
        if check.lower().startswith(("transport.", "ts.transport", "ts_transport", "mpegts.transport"))
    ]


def _timestamp_coverage_checks(checks: Sequence[str]) -> list[str]:
    return [
        check
        for check in checks
        if check.lower().startswith(("timestamps.", "timestamp.", "ts.timestamp", "ts_timestamp", "mpegts.timestamp"))
    ]


def _audio_gap_checks(checks: Sequence[str]) -> list[str]:
    return [c for c in checks if "audio.frame_gaps" in c.lower() or c.lower().startswith("audio.gap")]


def _audio_decode_checks(checks: Sequence[str]) -> list[str]:
    return [c for c in checks if "audio.decoder_errors" in c.lower() or c.lower().startswith("audio.decoder")]


def _input_defect_events(events: Sequence[DiagnosticEvent]) -> list[DiagnosticEvent]:
    defects: list[DiagnosticEvent] = []
    for event in events:
        if event.nature != EventNature.OBSERVATION:
            continue
        code = event_code(event)
        if code == DiagnosticCode.MEDIA_PROBE_ERROR:
            defects.append(event)
            continue
        if is_transport_corruption(event) or is_timestamp_issue(event):
            defects.append(event)
            continue
        if code in (
            DiagnosticCode.MEDIA_AUDIO_TRACK_DISAPPEARED,
            DiagnosticCode.MEDIA_VIDEO_TRACK_DISAPPEARED,
            DiagnosticCode.MEDIA_TRACK_DISAPPEARED,
            DiagnosticCode.MEDIA_VIDEO_RESOLUTION_CHANGE,
            DiagnosticCode.MEDIA_VIDEO_FRAME_RATE_ANOMALY,
        ) and event.severity in (Severity.WARNING, Severity.ERROR, Severity.CRITICAL):
            defects.append(event)
    return defects


def _comparison_finding(
    comparison_findings: Sequence[Finding],
    allowed_domains: set[FaultDomain],
) -> Finding | None:
    candidates = [
        finding
        for finding in comparison_findings
        if getattr(finding, "fault_domain", None) in allowed_domains
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda finding: finding.confidence, reverse=True)
    return candidates[0]


def _default_comparison_domain(
    comparison_findings: Sequence[Finding],
) -> tuple[FaultDomain | None, AlignmentQuality | None, list[str], str | None]:
    comparison = _comparison_finding(
        comparison_findings,
        {
            FaultDomain.SOURCE_OR_UPSTREAM,
            FaultDomain.BETWEEN_CAPTURE_POINTS,
        },
    )
    if comparison is None:
        return None, None, [], None
    return (
        comparison.fault_domain,
        comparison.alignment_quality,
        list(comparison.capture_points_used),
        (
            f"Comparison finding '{comparison.hypothesis_code}' localized the domain to "
            f"{comparison.fault_domain.value} (confidence {comparison.confidence:.2f})"
        ),
    )


class RootCauseEngine:
    """Deterministic, explainable correlation and root-cause analysis.

    Rules consume raw observation events and optionally comparison findings or
    decoder outcomes. Every output is a Finding (explicitly a hypothesis) that
    cites supporting raw event IDs and records contradictory evidence, missing
    evidence, and a recommended next test. No machine learning is used.
    """

    version = ENGINE_VERSION

    def __init__(self, *, tolerance_s: float = DEFAULT_TOLERANCE_S) -> None:
        if tolerance_s < 0:
            raise ValueError("tolerance_s must be non-negative")
        self.tolerance_s = tolerance_s

    @property
    def rules(self) -> tuple[RootCauseRule, ...]:
        return RULES

    def analyze(
        self,
        *,
        session_id: str,
        events: Iterable[DiagnosticEvent],
        capture_points: Iterable[CapturePoint] = (),
        comparison_findings: Iterable[Finding] = (),
        decoder_outcomes: Iterable[Any] | None = None,
        checks_completed: Iterable[str] = (),
        checks_not_analyzed: dict[str, str] | None = None,
    ) -> list[Finding]:
        event_list = sorted(
            (event for event in events if event.nature == EventNature.OBSERVATION),
            key=lambda event: event.sort_key(),
        )
        capture_list = list(capture_points)
        checks = list(checks_completed)
        comparisons = list(comparison_findings)
        outcomes = _normalize_outcomes(decoder_outcomes) if decoder_outcomes else []
        if not event_list and not outcomes:
            return []
        groups = correlate_events(event_list, tolerance_s=self.tolerance_s)
        by_id = {event.event_id: event for event in event_list}
        findings: list[Finding] = []
        claimed_event_ids: set[str] = set()

        for group in groups:
            members = [by_id[event_id] for event_id in group.event_ids if event_id in by_id]
            if group.kind in (
                "audio_transport_corruption",
                "video_transport_corruption",
                "multi_track_transport_corruption",
                "transport_timestamp_corruption",
            ):
                finding = self._transport_finding(
                    session_id=session_id,
                    group=group,
                    members=members,
                    events=event_list,
                    capture_points=capture_list,
                    comparison_findings=comparisons,
                    checks_completed=checks,
                )
                findings.append(finding)
                claimed_event_ids.update(group.event_ids)
            elif group.kind == "timestamp_discontinuity":
                finding = self._discontinuity_finding(
                    session_id=session_id,
                    group=group,
                    members=members,
                    events=event_list,
                    capture_points=capture_list,
                    comparison_findings=comparisons,
                )
                findings.append(finding)
                claimed_event_ids.update(group.event_ids)

        if outcomes:
            decoder_findings, decoder_claimed = self._decoder_outcome_findings(
                session_id=session_id,
                events=event_list,
                outcomes=outcomes,
                capture_points=capture_list,
                checks_completed=checks,
                comparison_findings=comparisons,
            )
            findings.extend(decoder_findings)
            claimed_event_ids.update(decoder_claimed)
        else:
            unlocalized = self._decoder_unlocalized_finding(
                session_id=session_id,
                events=[
                    event
                    for event in event_list
                    if is_decoder_error(event) and event.event_id not in claimed_event_ids
                ],
                capture_points=capture_list,
                comparison_findings=comparisons,
                checks_completed=checks,
            )
            if unlocalized is not None:
                findings.append(unlocalized)
                claimed_event_ids.update(unlocalized.supporting_event_ids)

        silence_findings = self._silence_findings(
            session_id=session_id,
            events=event_list,
            capture_points=capture_list,
            checks_completed=checks,
            claimed_event_ids=claimed_event_ids,
        )
        findings.extend(silence_findings)
        bitrate_findings = self._bitrate_findings(
            session_id=session_id,
            events=event_list,
            capture_points=capture_list,
            claimed_event_ids=claimed_event_ids,
        )
        findings.extend(bitrate_findings)
        findings.sort(
            key=lambda finding: (
                finding.hypothesis_code,
                -finding.confidence,
                tuple(finding.supporting_event_ids),
                finding.hypothesis,
            )
        )
        return findings

    def _transport_finding(
        self,
        *,
        session_id: str,
        group: CorrelationGroup,
        members: list[DiagnosticEvent],
        events: list[DiagnosticEvent],
        capture_points: list[CapturePoint],
        comparison_findings: list[Finding],
        checks_completed: list[str],
    ) -> Finding:
        transport_events = [event for event in members if is_transport_corruption(event)]
        timestamp_events = [event for event in members if is_timestamp_issue(event)]
        decoder_events = [event for event in members if is_decoder_error(event)]
        families = {event_family_label(event) for event in members}
        has_audio = "audio" in families or group.kind == "audio_transport_corruption"
        has_video = "video" in families or group.kind == "video_transport_corruption"
        if group.kind in ("multi_track_transport_corruption", "transport_timestamp_corruption"):
            has_audio = "audio" in families
            has_video = "video" in families
        start = group.start_time
        end = group.end_time
        video_defects = _video_defects(events, start, end, tolerance_s=self.tolerance_s)
        audio_defects = _audio_defects(events, start, end, tolerance_s=self.tolerance_s)
        video_defects = [event for event in video_defects if event.event_id not in group.event_ids]
        audio_defects = [event for event in audio_defects if event.event_id not in group.event_ids]

        if group.kind == "audio_transport_corruption" and video_defects:
            # Presence of overlapping video defects contradicts the
            # "video remained continuous" premise: switch to a multi-track rule.
            has_video = True
            lead = "multi"
        elif group.kind == "video_transport_corruption" and audio_defects:
            has_audio = True
            lead = "multi"
        elif group.kind == "audio_transport_corruption":
            lead = "audio"
        elif group.kind == "video_transport_corruption":
            lead = "video"
        elif has_audio and has_video:
            lead = "multi"
        elif has_audio:
            lead = "audio"
        elif has_video:
            lead = "video"
        else:
            lead = "multi"

        if lead == "audio":
            rule_code = "hypothesis.audio_transport_corruption"
            contradicting_events = video_defects
            other_side_defects = video_defects
            other_side_name = "video"
            other_side_coverage = _video_coverage_checks(checks_completed)
            other_side_covered = bool(other_side_coverage)
        elif lead == "video":
            rule_code = "hypothesis.video_transport_corruption"
            contradicting_events = audio_defects
            other_side_defects = audio_defects
            other_side_name = "audio"
            other_side_coverage = _audio_gap_checks(checks_completed) + _audio_decode_checks(checks_completed)
            other_side_covered = bool(other_side_coverage)
        else:
            rule_code = "hypothesis.multi_track_transport_corruption"
            contradicting_events = []
            other_side_defects = []
            other_side_name = "unaffected"
            other_side_coverage = []
            other_side_covered = False

        discontinuity_conflicts = [
            event
            for event in events
            if is_discontinuity_flag(event)
            and event.event_id not in group.event_ids
            and any(same_scope(event, member) for member in members)
            and _overlaps_window(event, start, end, tolerance_s=self.tolerance_s)
        ]
        if discontinuity_conflicts and lead in ("audio", "video"):
            contradicting_events = list(contradicting_events) + discontinuity_conflicts
        supporting_event_ids = list(group.event_ids)
        if lead == "multi":
            extra_supporting = [
                event
                for event in [*video_defects, *audio_defects]
                if event.event_id not in group.event_ids
            ]
            seen_ids = set(supporting_event_ids)
            for event in extra_supporting:
                if event.event_id not in seen_ids:
                    supporting_event_ids.append(event.event_id)
                    seen_ids.add(event.event_id)
        contradicting_event_ids = [event.event_id for event in contradicting_events]
        supporting_evidence: list[str] = [
            (
                f"Correlated {len(members)} observation(s) across families "
                f"{', '.join(group.families or ('transport',))}: "
                f"{', '.join(dict.fromkeys(event.code for event in members))}"
            )
        ]
        if start is not None and end is not None:
            supporting_evidence.append(
                f"Matched interval: {start:.3f}-{end:.3f} s (correlation tolerance {self.tolerance_s:.3f} s)"
            )
        else:
            supporting_evidence.append("Matched interval has incomplete timing metadata")
        if transport_events:
            supporting_evidence.append(
                "Transport corruption observations: "
                + "; ".join(event.description for event in transport_events[:4])
            )
        if timestamp_events:
            supporting_evidence.append(
                "Audio/video timestamp observations: "
                + "; ".join(event.description for event in timestamp_events[:4])
            )
        if decoder_events:
            supporting_evidence.append(
                "Decoder interruption evidence: "
                + "; ".join(event.description for event in decoder_events[:3])
            )
        if lead == "multi" and (video_defects or audio_defects):
            overlapping_codes = list(
                dict.fromkeys(
                    event.code for event in [*video_defects, *audio_defects] if event.event_id not in group.event_ids
                )
            )
            supporting_evidence.append(
                "Overlapping defects on another track were included in this multi-track correlation: "
                + ", ".join(overlapping_codes)
            )
        contradicting_evidence: list[str] = []
        missing_evidence: list[str] = []
        if lead in ("audio", "video") and discontinuity_conflicts:
            contradicting_evidence.append(
                "An overlapping timestamp discontinuity observation was present: "
                f"{', '.join(dict.fromkeys(event.code for event in discontinuity_conflicts))}; "
                "timestamp discontinuity rather than transport loss is a competing explanation."
            )
        elif lead in ("audio", "video") and other_side_defects:
            contradicting_evidence.append(
                f"Overlapping {other_side_name}-side defect observations were also present: "
                f"{', '.join(dict.fromkeys(event.code for event in other_side_defects[:5]))}"
            )
        else:
            if lead in ("audio", "multi"):
                pass
            if lead in ("audio", "video"):
                if other_side_defects:
                    pass
                elif other_side_covered:
                    supporting_evidence.append(
                        f"{other_side_name.capitalize()} continuity coverage checked with no overlapping "
                        f"{other_side_name}-side transport/timestamp defect observations "
                        f"({', '.join(other_side_coverage[:4])})"
                    )
                else:
                    missing_evidence.append(
                        f"completed {other_side_name} PID transport/timestamp checks covering the matched interval"
                    )
        if lead == "multi":
            supporting_evidence.append(
                "Affected scope includes more than one track or no single track was verified as unaffected; "
                "do not claim that video/audio remained continuous."
            )
        if not decoder_events:
            missing_evidence.append(
                "independent decoder/player interruption evidence or logs for the affected track"
            )
        if not supporting_event_ids:
            supporting_event_ids = [event.event_id for event in members]
        if not decoder_events and not timestamp_events and not transport_events:
            supporting_evidence.append("Correlation group contains only unclassified observations")

        if lead == "audio":
            hypothesis = (
                "Audio transport corruption is a likely contributor: audio PID transport corruption and "
                "a matched audio timestamp gap/jump overlap in the same interval"
            )
        elif lead == "video":
            hypothesis = (
                "Video transport corruption is a likely contributor: video PID transport corruption and "
                "a matched video timestamp gap/jump overlap in the same interval"
            )
        else:
            hypothesis = (
                "Multi-track transport corruption is a likely contributor: transport corruption and "
                "matched timestamp gap/jump observations affect more than one track or the unaffected "
                "side was not established"
            )
        if decoder_events:
            hypothesis += ", with an independent decoder interruption observation in that interval."
        else:
            hypothesis += "; decoder confirmation was not available."
        if lead in ("audio", "video"):
            if other_side_defects:
                hypothesis += (
                    f" {other_side_name.capitalize()}-side defects also overlapped, so no single unaffected "
                    "track is claimed."
                )
            elif other_side_covered:
                hypothesis += (
                    f" {other_side_name.capitalize()} PID transport/timestamp checks completed without a "
                    "matching defect in that interval."
                )
            else:
                hypothesis += (
                    f" {other_side_name.capitalize()} PID continuity coverage was not confirmed for that interval."
                )

        confidence = 0.72
        if decoder_events:
            confidence += 0.10
        if lead in ("audio", "video") and other_side_covered and not other_side_defects:
            confidence += 0.04
        if lead == "multi":
            confidence -= 0.04
        if contradicting_events:
            confidence -= 0.10
        if discontinuity_conflicts and lead in ("audio", "video"):
            confidence -= 0.06
        domain, alignment_quality, capture_points_used, comparison_evidence = _default_comparison_domain(
            comparison_findings
        )
        if domain is None:
            domain = FaultDomain.INCONCLUSIVE
        else:
            confidence += 0.04
            if comparison_evidence:
                supporting_evidence.append(comparison_evidence)
        confidence = min(0.92, max(0.25, confidence))

        source_phrase, source_evidence, source_missing = _source_context(capture_points)
        hypothesis = f"{hypothesis} {source_phrase}"
        supporting_evidence.append(source_evidence)
        if source_missing:
            missing_evidence.append(source_missing)
        if domain == FaultDomain.INCONCLUSIVE:
            missing_evidence.append(
                "a source-side reference or second receiver comparison narrowing source vs delivery path"
            )
        if domain == FaultDomain.INCONCLUSIVE and not comparison_findings:
            supporting_evidence.append(
                "No definitive comparison result was supplied; this hypothesis does not assign source vs network fault domain"
            )
            domain = FaultDomain.INCONCLUSIVE

        next_test = (
            "Capture a source-side reference over the same interval and compare aligned packet/timestamp "
            "observations; if no source capture is available, repeat with a second receiver path and save "
            "decoder logs for the affected track."
        )
        if decoder_events:
            next_test = (
                "Test the same saved artifact with an independent decoder/player and compare a source-side "
                "reference or second receiver path over the matched interval."
            )
        return Finding(
            session_id=session_id,
            hypothesis_code=rule_code,
            hypothesis=hypothesis,
            fault_domain=domain,
            supporting_event_ids=supporting_event_ids,
            contradicting_event_ids=contradicting_event_ids,
            supporting_evidence=supporting_evidence,
            contradicting_evidence=contradicting_evidence,
            confidence=confidence,
            missing_evidence=list(dict.fromkeys(missing_evidence)),
            suggested_next_test=next_test,
            capture_points_used=capture_points_used,
            alignment_quality=alignment_quality,
            related_concepts=_related_concepts(
                [*members, *contradicting_events],
                ("diagnosis.correlation", "diagnosis.fault_isolation"),
            ),
            detector=DETECTOR_NAME,
            detector_version=ENGINE_VERSION,
        )

    def _discontinuity_finding(
        self,
        *,
        session_id: str,
        group: CorrelationGroup,
        members: list[DiagnosticEvent],
        events: list[DiagnosticEvent],
        capture_points: list[CapturePoint],
        comparison_findings: list[Finding],
    ) -> Finding:
        flags = [event for event in members if is_discontinuity_flag(event)]
        jumps = [
            event
            for event in members
            if is_timestamp_issue(event) and not is_discontinuity_flag(event)
        ]
        explicit = any(event_code(event) == DiagnosticCode.TS_DISCONTINUITY_INDICATOR for event in flags)
        start, end = group.start_time, group.end_time
        conflicts = [
            event
            for event in events
            if is_transport_corruption(event)
            and event.event_id not in group.event_ids
            and any(same_scope(event, member) for member in members)
            and _overlaps_window(event, start, end, tolerance_s=self.tolerance_s)
        ]
        supporting_event_ids = list(group.event_ids)
        supporting_evidence = [
            f"Discontinuity flag observations: {', '.join(dict.fromkeys(event.code for event in flags))}",
            f"Timestamp jump/issue observations: {', '.join(dict.fromkeys(event.code for event in jumps))}",
            (
                f"Matched interval: {start:.3f}-{end:.3f} s"
                if start is not None and end is not None
                else "Matched interval has incomplete timing metadata"
            ),
        ]
        contradicting_evidence: list[str] = []
        contradicting_event_ids: list[str] = []
        if conflicts:
            contradicting_event_ids = [event.event_id for event in conflicts]
            contradicting_evidence.append(
                "Coincident transport corruption observations were also present: "
                f"{', '.join(dict.fromkeys(event.code for event in conflicts))}; packet loss cannot be excluded."
            )
        if explicit:
            hypothesis = (
                "A timestamp discontinuity is the likely explanation for the matched timestamp jump: an "
                "explicit MPEG-TS discontinuity_indicator was observed, so the jump alone is not evidence "
                "of packet loss."
            )
        else:
            hypothesis = (
                "A timestamp discontinuity (rather than inferred packet loss) is the likely explanation for "
                "the matched timestamp jump: a timestamp discontinuity observation was recorded; the jump "
                "alone is not evidence of packet loss."
            )
        if conflicts:
            hypothesis += (
                " Coincident transport corruption was also observed, so packet loss as a co-contributor "
                "cannot be excluded."
            )
        domain, alignment_quality, capture_points_used, comparison_evidence = _default_comparison_domain(
            comparison_findings
        )
        if domain is None:
            domain = FaultDomain.INCONCLUSIVE
        elif comparison_evidence:
            supporting_evidence.append(comparison_evidence)
        confidence = 0.62 if conflicts else 0.80
        if domain != FaultDomain.INCONCLUSIVE:
            confidence = min(0.9, confidence + 0.04)
        source_phrase, source_evidence, source_missing = _source_context(capture_points)
        hypothesis = f"{hypothesis} {source_phrase}"
        supporting_evidence.append(source_evidence)
        missing_evidence = list(
            dict.fromkeys(
                [
                    "source-side reference capture showing whether the timestamp jump was intentional or upstream",
                    *([source_missing] if source_missing else []),
                    "timestamp discontinuity indicator context from the encoder/remultiplexer",
                ]
            )
        )
        return Finding(
            session_id=session_id,
            hypothesis_code="hypothesis.timestamp_discontinuity_not_loss",
            hypothesis=hypothesis,
            fault_domain=domain,
            supporting_event_ids=supporting_event_ids,
            contradicting_event_ids=contradicting_event_ids,
            supporting_evidence=supporting_evidence,
            contradicting_evidence=contradicting_evidence,
            confidence=confidence,
            missing_evidence=missing_evidence,
            suggested_next_test=(
                "Compare timestamp behavior at a source-side reference and at a second receiver path; check "
                "whether an intentional encoder/remultiplexer discontinuity or timeline reset explains the jump."
            ),
            capture_points_used=capture_points_used,
            alignment_quality=alignment_quality,
            related_concepts=_related_concepts(
                [*members, *conflicts],
                ("timestamps.discontinuity", "diagnosis.correlation", "diagnosis.fault_isolation"),
            ),
            detector=DETECTOR_NAME,
            detector_version=ENGINE_VERSION,
        )

    def _decoder_outcome_findings(
        self,
        *,
        session_id: str,
        events: list[DiagnosticEvent],
        outcomes: list[_OutcomeView],
        capture_points: list[CapturePoint],
        checks_completed: list[str],
        comparison_findings: list[Finding],
    ) -> tuple[list[Finding], set[str]]:
        failures = [outcome for outcome in outcomes if not outcome.succeeded]
        successes = [outcome for outcome in outcomes if outcome.succeeded]
        findings: list[Finding] = []
        decoder_event_ids = [event.event_id for event in events if is_decoder_error(event)]
        if not failures:
            return findings, set(decoder_event_ids)
        input_defects = _input_defect_events(events)
        transport_checks = _transport_coverage_checks(checks_completed)
        timestamp_checks = _timestamp_coverage_checks(checks_completed)
        baseline_clean = not input_defects and bool(transport_checks) and bool(timestamp_checks)
        decoder_evidence = [
            f"Failed decoder/player: {outcome.name}"
            + (f" ({'; '.join(outcome.errors)})" if outcome.errors else "")
            for outcome in failures
        ] + [f"Succeeded decoder/player: {outcome.name}" for outcome in successes]
        source_phrase, source_evidence, _ = _source_context_decoder(capture_points)
        input_evidence: list[str] = []
        if not input_defects:
            input_evidence.append("No transport/timestamp input defect observation events were present")
        else:
            input_evidence.append(
                "Input defect observations were present: "
                + ", ".join(dict.fromkeys(event.code for event in input_defects[:8]))
            )
        if transport_checks and timestamp_checks:
            input_evidence.append(
                "Transport and timestamp coverage checks completed: "
                + ", ".join((transport_checks + timestamp_checks)[:6])
            )
        else:
            missing_cov: list[str] = []
            if not transport_checks:
                missing_cov.append("transport continuity")
            if not timestamp_checks:
                missing_cov.append("timestamps")
            input_evidence.append("Input baseline coverage is incomplete (missing " + ", ".join(missing_cov) + ")")

        if failures and successes:
            if baseline_clean:
                finding = Finding(
                    session_id=session_id,
                    hypothesis_code="hypothesis.decoder_or_player_compatibility",
                    hypothesis=(
                        "Decoder/player compatibility is the likely contributor: one independent decoder/player "
                        "succeeded on the same captured input while another failed, and completed transport/"
                        "timestamp checks observed no input defect in this session. "
                        + source_phrase
                    ),
                    fault_domain=FaultDomain.DECODER_OR_PLAYER,
                    supporting_event_ids=decoder_event_ids,
                    supporting_evidence=decoder_evidence + input_evidence + [source_evidence],
                    contradicting_evidence=[],
                    confidence=0.84,
                    confidence_band=ConfidenceBand.HIGH,
                    missing_evidence=[
                        "exact player/decoder versions and settings for the failing and succeeding paths",
                        "reproduction of the failure on a third independent player if the result is disputed",
                    ],
                    suggested_next_test=(
                        "Retry the same saved capture on another independent decoder/player and compare codec/"
                        "container support and version/settings; a source-side reference capture is not "
                        "required for this decoder-local conclusion."
                    ),
                    capture_points_used=[cp.capture_id for cp in capture_points],
                    alignment_quality=None,
                    related_concepts=_related_concepts(
                        [event for event in events if is_decoder_error(event)],
                        ("video.decoding", "audio.decoding", "diagnosis.comparison", "diagnosis.fault_isolation"),
                    ),
                    detector=DETECTOR_NAME,
                    detector_version=ENGINE_VERSION,
                )
            elif input_defects:
                finding = Finding(
                    session_id=session_id,
                    hypothesis_code="hypothesis.decoder_outcome_difference_with_input_defects",
                    hypothesis=(
                        "Decoder outcomes differed, but input transport/timestamp defect observations were also "
                        "present, so decoder/player compatibility cannot be isolated from input damage. "
                        + source_phrase
                    ),
                    fault_domain=FaultDomain.INCONCLUSIVE,
                    supporting_event_ids=[event.event_id for event in input_defects] + decoder_event_ids,
                    supporting_evidence=decoder_evidence + input_evidence + [source_evidence],
                    contradicting_evidence=[
                        "Input was not clean in the analyzed interval; decoder-specific attribution is not isolated"
                    ],
                    confidence=0.45,
                    missing_evidence=[
                        "a clean source-side capture or clean input interval to test decoders against",
                        "comparison against a source-side reference capture",
                    ],
                    suggested_next_test=(
                        "Check transport/timestamp coverage and compare a source-side reference or second receiver "
                        "path, then retest both decoders on the same clean artifact."
                    ),
                    capture_points_used=[cp.capture_id for cp in capture_points],
                    related_concepts=_related_concepts(
                        [*input_defects, *(event for event in events if is_decoder_error(event))],
                        ("video.decoding", "audio.decoding", "diagnosis.uncertainty"),
                    ),
                    detector=DETECTOR_NAME,
                    detector_version=ENGINE_VERSION,
                )
            else:
                finding = Finding(
                    session_id=session_id,
                    hypothesis_code="hypothesis.decoder_or_player_compatibility_unconfirmed_input",
                    hypothesis=(
                        "Decoder outcomes differed, but completed transport/timestamp checks on the captured input "
                        "are missing, so decoder-specific attribution remains inconclusive. "
                        + source_phrase
                    ),
                    fault_domain=FaultDomain.INCONCLUSIVE,
                    supporting_event_ids=decoder_event_ids,
                    supporting_evidence=decoder_evidence + input_evidence + [source_evidence],
                    contradicting_evidence=[],
                    confidence=0.45,
                    missing_evidence=[
                        "completed transport continuity checks over the matched input interval",
                        "completed timestamp checks over the matched input interval",
                    ],
                    suggested_next_test=(
                        "Run full TS transport/timestamp checks on the captured input and retest a second "
                        "independent decoder/player on the same artifact."
                    ),
                    capture_points_used=[cp.capture_id for cp in capture_points],
                    related_concepts=_related_concepts(
                        [event for event in events if is_decoder_error(event)],
                        ("video.decoding", "audio.decoding", "diagnosis.uncertainty"),
                    ),
                    detector=DETECTOR_NAME,
                    detector_version=ENGINE_VERSION,
                )
            findings.append(finding)
            return findings, set(decoder_event_ids) | {event.event_id for event in input_defects}

        # Failures with no successful decoder baseline: never localize to decoder.
        if baseline_clean:
            code = "hypothesis.all_decoders_failed_on_clean_input"
            confidence = 0.45
            hypothesis = (
                "Every tested decoder/player failed although completed transport/timestamp checks observed no "
                "input defect in this session; unsupported codec/container support or a decoder-wide limitation "
                "may be involved, but a successful decoder baseline is missing. "
                + source_phrase
            )
            missing = [
                "a decoder/player that succeeds on the same saved capture",
                "input codec/container support confirmation for the tested decoders",
            ]
            next_test = (
                "Try a known-good independent player/decoder and document codec/container support; compare a "
                "source-side reference capture if the failure is disputed."
            )
        elif input_defects:
            code = "hypothesis.decoder_failure_with_input_defects"
            confidence = 0.35
            hypothesis = (
                "All tested decoders/players failed and input transport/timestamp defect observations were also "
                "present; input damage and decoder/format support cannot be separated. "
                + source_phrase
            )
            missing = [
                "a clean source-side input interval or capture for decoder testing",
                "a decoder/player that succeeds on the same artifact",
            ]
            next_test = (
                "Compare a source-side reference capture with the receiver artifact and test a known-good decoder "
                "on the clean interval."
            )
        else:
            code = "hypothesis.all_decoders_failed_baseline_unconfirmed"
            confidence = 0.35
            hypothesis = (
                "All tested decoders/players failed, and completed transport/timestamp checks on the captured "
                "input are missing; neither input damage nor decoder/format support can be excluded. "
                + source_phrase
            )
            missing = [
                "completed transport/timestamp checks on the captured input",
                "a decoder/player that succeeds on the same saved capture",
            ]
            next_test = (
                "Run full TS transport/timestamp checks and retry a known-good decoder/player on the same saved "
                "capture; collect a source-side reference capture if errors persist."
            )
        findings.append(
            Finding(
                session_id=session_id,
                hypothesis_code=code,
                hypothesis=hypothesis,
                fault_domain=FaultDomain.INCONCLUSIVE,
                supporting_event_ids=[event.event_id for event in input_defects] + decoder_event_ids,
                supporting_evidence=decoder_evidence + input_evidence + [source_evidence],
                contradicting_evidence=[],
                confidence=confidence,
                missing_evidence=missing,
                suggested_next_test=next_test,
                capture_points_used=[cp.capture_id for cp in capture_points],
                related_concepts=_related_concepts(
                    [*input_defects, *(event for event in events if is_decoder_error(event))],
                    ("video.decoding", "audio.decoding", "diagnosis.uncertainty"),
                ),
                detector=DETECTOR_NAME,
                detector_version=ENGINE_VERSION,
            )
        )
        return findings, set(decoder_event_ids) | {event.event_id for event in input_defects}

    def _decoder_unlocalized_finding(
        self,
        *,
        session_id: str,
        events: list[DiagnosticEvent],
        capture_points: list[CapturePoint],
        comparison_findings: list[Finding],
        checks_completed: list[str],
    ) -> Finding | None:
        if not events:
            return None
        if any(
            "decoder" in finding.hypothesis_code.lower()
            or finding.fault_domain == FaultDomain.DECODER_OR_PLAYER
            for finding in comparison_findings
        ):
            return None
        source_phrase, source_evidence, source_missing = _source_context(capture_points)
        supporting_evidence = [
            f"Decoder error observation(s) reported: {', '.join(dict.fromkeys(event.code for event in events))}",
            "No overlapping transport/timestamp correlation matched these decoder errors in this session",
            source_evidence,
        ]
        missing = [
            "completed transport/timestamp checks over the same interval",
            "an independent decoder/player that succeeds on the same artifact",
            "source-side reference capture if the decoder errors persist",
        ]
        if source_missing:
            missing.append(source_missing)
        return Finding(
            session_id=session_id,
            hypothesis_code="hypothesis.decoder_error_origin_unlocalized",
            hypothesis=(
                "Decoder error observations were reported without a matched transport/timestamp correlation; "
                "the captured artifact contains decoder-visible damage, but whether it originated in transport, "
                "the stored file, or decoder/player support is unresolved. "
                + source_phrase
            ),
            fault_domain=FaultDomain.INCONCLUSIVE,
            supporting_event_ids=[event.event_id for event in events],
            supporting_evidence=supporting_evidence,
            contradicting_evidence=[],
            confidence=0.35,
            missing_evidence=list(dict.fromkeys(missing)),
            suggested_next_test=(
                "Run full TS transport/timestamp checks and compare a second independent decoder/player on the "
                "same saved capture; collect a source-side reference capture if the error remains reproducible."
            ),
            capture_points_used=[cp.capture_id for cp in capture_points],
            related_concepts=_related_concepts(
                events,
                ("video.decoding", "audio.decoding", "diagnosis.uncertainty"),
            ),
            detector=DETECTOR_NAME,
            detector_version=ENGINE_VERSION,
        )

    def _silence_findings(
        self,
        *,
        session_id: str,
        events: list[DiagnosticEvent],
        capture_points: list[CapturePoint],
        checks_completed: list[str],
        claimed_event_ids: set[str],
    ) -> list[Finding]:
        findings: list[Finding] = []
        silence_events = [event for event in events if is_audio_silence(event)]
        if not silence_events:
            return findings
        gap_checks = _audio_gap_checks(checks_completed)
        decode_checks = _audio_decode_checks(checks_completed)
        source_phrase, source_evidence, source_missing = _source_context(capture_points)
        for event in silence_events:
            if event.event_id in claimed_event_ids:
                continue
            correlated: list[DiagnosticEvent] = []
            for other in events:
                if other.event_id == event.event_id or not same_scope(event, other):
                    continue
                if not (is_transport_corruption(other) or is_timestamp_issue(other) or is_decoder_error(other)):
                    continue
                other_start, other_end = event_interval(other)
                own_start, own_end = event_interval(event)
                if other_start is None or own_start is None:
                    continue
                if other_start <= (own_end or own_start) + self.tolerance_s and own_start <= (other_end or other_start) + self.tolerance_s:
                    correlated.append(other)
            if correlated:
                continue
            supporting_evidence = [
                f"Decoded PCM silence observation: {event.description}",
                "No overlapping audio transport, timestamp-gap, or decoder-error observation was found for the same track",
                source_evidence,
            ]
            missing = [
                "program/reference audio confirming whether the silence was intentional content",
            ]
            if not gap_checks:
                missing.append("completed audio frame-timestamp gap checks covering the silence interval")
            else:
                supporting_evidence.append(
                    "Audio frame-gap coverage checks completed: " + ", ".join(gap_checks[:4])
                )
            if not decode_checks:
                missing.append("completed audio decoder-error checks covering the silence interval")
            else:
                supporting_evidence.append(
                    "Audio decoder-error coverage checks completed: " + ", ".join(decode_checks[:4])
                )
            if source_missing:
                missing.append(source_missing)
            confidence = 0.62 if (gap_checks and decode_checks) else 0.55
            findings.append(
                Finding(
                    session_id=session_id,
                    hypothesis_code="hypothesis.audio_silence_without_correlated_damage",
                    hypothesis=(
                        "Decoded PCM audio was near-silent without correlated audio transport, timestamp-gap, or "
                        "decoder-error observations; silence may reflect intentional program content or an encoder/"
                        "level setting rather than missing audio. "
                        + source_phrase
                    ),
                    fault_domain=FaultDomain.INCONCLUSIVE,
                    supporting_event_ids=[event.event_id],
                    supporting_evidence=supporting_evidence,
                    contradicting_evidence=[],
                    confidence=confidence,
                    missing_evidence=list(dict.fromkeys(missing)),
                    suggested_next_test=(
                        "Verify whether the same interval is silent in a source/reference recording and check "
                        "audio source/encoder levels; do not treat silence as packet loss without transport, "
                        "timestamp, or decoder evidence."
                    ),
                    capture_points_used=[cp.capture_id for cp in capture_points],
                    related_concepts=_related_concepts(
                        [event],
                        ("audio.silence", "audio.decoding", "diagnosis.uncertainty"),
                    ),
                    detector=DETECTOR_NAME,
                    detector_version=ENGINE_VERSION,
                )
            )
        return findings

    def _bitrate_findings(
        self,
        *,
        session_id: str,
        events: list[DiagnosticEvent],
        capture_points: list[CapturePoint],
        claimed_event_ids: set[str],
    ) -> list[Finding]:
        findings: list[Finding] = []
        bitrate_events = [event for event in events if is_bitrate_change(event)]
        if not bitrate_events:
            return findings
        source_phrase, source_evidence, source_missing = _source_context(capture_points)
        for event in bitrate_events:
            if event.event_id in claimed_event_ids:
                continue
            start, end = event_interval(event)
            conflicting: list[DiagnosticEvent] = []
            for other in events:
                if other.event_id == event.event_id or not same_scope(event, other):
                    continue
                if not (is_transport_corruption(other) or is_timestamp_issue(other) or is_decoder_error(other)):
                    continue
                if _overlaps_window(other, start, end, tolerance_s=self.tolerance_s):
                    conflicting.append(other)
            if conflicting:
                continue
            supporting_evidence = [
                f"Bitrate change observation: {event.description}",
                "No overlapping transport, timestamp, or decoder defect observation was found for the same stream",
                source_evidence,
            ]
            missing = [
                "encoder rate-control settings and target bitrate",
                "source-side reference bitrate behavior over the same interval",
                "program/content complexity context for the changed interval",
            ]
            if source_missing:
                missing.append(source_missing)
            findings.append(
                Finding(
                    session_id=session_id,
                    hypothesis_code="hypothesis.bitrate_change_competing_causes",
                    hypothesis=(
                        "Bitrate changed between adjacent measurement windows without correlated transport, "
                        "timestamp, or decoder defects; variable-bitrate content, scene complexity, or encoder "
                        "rate-control changes are plausible contributors and the change alone does not prove "
                        "corruption. "
                        + source_phrase
                    ),
                    fault_domain=FaultDomain.INCONCLUSIVE,
                    supporting_event_ids=[event.event_id],
                    supporting_evidence=supporting_evidence,
                    contradicting_evidence=[],
                    confidence=0.55,
                    missing_evidence=list(dict.fromkeys(missing)),
                    suggested_next_test=(
                        "Compare additional measurement windows with encoder rate-control logs and a source-side "
                        "reference bitrate trace over the same content."
                    ),
                    capture_points_used=[cp.capture_id for cp in capture_points],
                    related_concepts=_related_concepts(
                        [event],
                        ("buffering.rate", "network.throughput", "diagnosis.uncertainty"),
                    ),
                    detector=DETECTOR_NAME,
                    detector_version=ENGINE_VERSION,
                )
            )
        return findings


def analyze_root_cause(
    session_id: str,
    events: Iterable[DiagnosticEvent],
    *,
    capture_points: Iterable[CapturePoint] = (),
    comparison_findings: Iterable[Finding] = (),
    decoder_outcomes: Iterable[Any] | None = None,
    checks_completed: Iterable[str] = (),
    checks_not_analyzed: dict[str, str] | None = None,
    tolerance_s: float = DEFAULT_TOLERANCE_S,
) -> list[Finding]:
    return RootCauseEngine(tolerance_s=tolerance_s).analyze(
        session_id=session_id,
        events=events,
        capture_points=capture_points,
        comparison_findings=comparison_findings,
        decoder_outcomes=decoder_outcomes,
        checks_completed=checks_completed,
        checks_not_analyzed=checks_not_analyzed,
    )


__all__ = [
    "DEFAULT_TOLERANCE_S",
    "DETECTOR_NAME",
    "ENGINE_VERSION",
    "RootCauseEngine",
    "RootCauseRule",
    "RULES",
    "analyze_root_cause",
]
