from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

from core.learning.concept_graph import concepts_for_code, get_concept
from core.learning.curriculum import LESSONS, lessons_for_concept
from core.learning.lesson_models import EvidenceExplanation
from core.models.codes import DiagnosticCategory, code_info
from core.models.diagnostic_event import DiagnosticEvent, EventNature
from core.models.finding import FaultDomain, Finding
from core.utils.validation import Redactor

EXPLANATION_DEPTHS = ("beginner", "technical", "deep_dive")

_CATEGORY_ALTERNATIVES: dict[str, tuple[str, ...]] = {
    DiagnosticCategory.NETWORK.value: (
        "A temporary source-side or network delivery stall rather than a persistent service problem.",
        "A capture-side drop or timeout rather than a problem in the original stream.",
    ),
    DiagnosticCategory.PROTOCOL.value: (
        "A malformed or unsupported playlist/manifest or container rather than damage to media payloads.",
        "A tooling limitation in the parser or probe rather than a defect in the stream.",
    ),
    DiagnosticCategory.TRANSPORT.value: (
        "Damage introduced in transit versus damage already present in the source or capture path.",
        "A capture or parser artifact rather than corruption in the encoded media itself.",
    ),
    DiagnosticCategory.TIMESTAMPS.value: (
        "A source timing discontinuity or encoder clock change rather than missing media payload.",
        "A real discontinuity indicator versus an unintended timestamp jump, which needs context to separate.",
        "Capture clock behavior or decoder interpretation differing from the source timeline.",
    ),
    DiagnosticCategory.AUDIO.value: (
        "Intentional silence or quiet content rather than lost audio data.",
        "A decoder-specific decode problem rather than a defect in the stored stream.",
        "A timestamp/container issue rather than the audio payload itself.",
    ),
    DiagnosticCategory.VIDEO.value: (
        "Normal scene/frame-rate variation or an intentional stream change rather than a fault.",
        "A decoder-specific decode problem rather than a defect in the stored stream.",
        "A timestamp/container issue rather than the video payload itself.",
    ),
    DiagnosticCategory.BUFFERING.value: (
        "A transient delivery stall versus a sustained rate shortfall.",
        "Insufficient or overly conservative playback buffering rather than damaged media.",
    ),
    DiagnosticCategory.BITRATE.value: (
        "An intentional encoder change or scene complexity change rather than a fault.",
        "A measurement-window artifact rather than a persistent rate change.",
    ),
    DiagnosticCategory.COMPARISON.value: (
        "Insufficient alignment, non-overlapping capture intervals, or unsynchronized capture clocks.",
        "A real difference between capture points that requires additional evidence to localize.",
    ),
}

_FAULT_DOMAIN_ALTERNATIVES: dict[FaultDomain, tuple[str, ...]] = {
    FaultDomain.SOURCE_OR_UPSTREAM: (
        "A fault between capture points could produce a similar symptom if the capture baseline is incomplete.",
        "A decoder/player-specific issue could still exist even when the saved content shows the fault.",
    ),
    FaultDomain.BETWEEN_CAPTURE_POINTS: (
        "A source/upstream fault or a local decoder/player issue remains possible if alignment or baselines are imperfect.",
        "A capture artifact at one of the capture points could resemble damage between them.",
    ),
    FaultDomain.DECODER_OR_PLAYER: (
        "Uninspected content damage outside completed checks could still exist.",
        "A decoder-specific failure does not alone prove every independent decoder will behave the same way.",
    ),
    FaultDomain.INCONCLUSIVE: (
        "Multiple fault domains remain possible because alignment, evidence coverage, or capture baselines are insufficient.",
        "The observations may be caused by capture artifacts, source faults, or decoder behavior; more evidence is needed.",
    ),
}

_NEXT_TESTS: dict[str, tuple[str, ...]] = {
    DiagnosticCategory.NETWORK.value: (
        "Repeat acquisition while recording throughput, stalls, timeout behavior, and capture-drop counts.",
        "If possible, acquire from another network vantage point and compare the delivered stream.",
    ),
    DiagnosticCategory.PROTOCOL.value: (
        "Validate the playlist/manifest structure and segment sequence boundaries directly.",
        "Compare the probe/parser output with another compatible tool to distinguish stream and tooling issues.",
    ),
    DiagnosticCategory.TRANSPORT.value: (
        "Capture at another point in the delivery path and compare aligned streams for the same packet anomaly.",
        "Check capture-drop statistics and whether the anomaly repeats consistently across two captures.",
    ),
    DiagnosticCategory.TIMESTAMPS.value: (
        "Compare aligned capture points and inspect around the timestamp anomaly, including discontinuity flags.",
        "Repeat measurement over a longer interval to see whether the timing change is isolated or persistent.",
    ),
    DiagnosticCategory.AUDIO.value: (
        "Decode the saved capture with an independent decoder and compare the same time interval.",
        "Try a clean reference capture when available, and check whether silence is intentional content.",
    ),
    DiagnosticCategory.VIDEO.value: (
        "Decode the saved capture with an independent decoder and compare the same time interval.",
        "Try a clean reference capture when available, and check whether a scene or resolution change is intentional.",
    ),
    DiagnosticCategory.BUFFERING.value: (
        "Compare delivery rate against media consumption rate over multiple windows and repeat the capture.",
        "Check whether buffering grows at playback start in the player under test before attributing an underrun.",
    ),
    DiagnosticCategory.BITRATE.value: (
        "Compare bitrate over multiple windows and correlate changes with scene content or encoder configuration.",
        "Check the stream on a second capture point to rule out capture-side variation.",
    ),
    DiagnosticCategory.COMPARISON.value: (
        "Verify capture-clock synchronization and overlapping capture intervals, then repeat the comparison.",
        "Add another capture point to localize where the two streams diverge.",
    ),
}

_GENERIC_NEXT_TESTS = (
    "Repeat the measurement with a longer capture or an additional capture point to test persistence.",
    "Collect the missing evidence listed by the finding before treating the hypothesis as confirmed.",
)


def _validate_depth(depth: str) -> str:
    if depth not in EXPLANATION_DEPTHS:
        raise ValueError(f"depth must be one of {EXPLANATION_DEPTHS}, got {depth!r}")
    return depth


def _event_obj(event: DiagnosticEvent | Mapping[str, Any]) -> DiagnosticEvent:
    if isinstance(event, DiagnosticEvent):
        return event
    if isinstance(event, Mapping):
        return DiagnosticEvent.from_dict(dict(event))
    raise TypeError("event must be a DiagnosticEvent or mapping")


def _finding_obj(finding: Finding | Mapping[str, Any]) -> Finding:
    if isinstance(finding, Finding):
        return finding
    if isinstance(finding, Mapping):
        return Finding.from_dict(dict(finding))
    raise TypeError("finding must be a Finding or mapping")


def _short(value: Any, max_length: int = 240) -> str:
    if isinstance(value, (list, tuple)):
        items = [_short(item, max_length) for item in value[:8]]
        suffix = f", ... ({len(value)} items total)" if len(value) > 8 else ""
        return "[" + ", ".join(items) + suffix + "]"
    if isinstance(value, dict):
        text = json.dumps(value, sort_keys=True, default=str)
    else:
        text = str(value)
    if len(text) > max_length:
        return text[: max_length - 3] + "..."
    return text


def _fact_strings(evidence: Mapping[str, Any], *, max_fields: int | None = None) -> tuple[str, ...]:
    facts: list[str] = []
    for index, key in enumerate(sorted(evidence)):
        if max_fields is not None and index >= max_fields:
            remaining = len(evidence) - max_fields
            facts.append(f"... {remaining} more evidence field(s) are available in measured_values")
            break
        facts.append(f"{key}: {_short(evidence[key])}")
    return tuple(facts)


def _time_fact(value: float | None) -> str:
    if value is None:
        return "not recorded"
    return f"{value:.6f} s"


def _concept_ids_for(code: str) -> tuple[str, ...]:
    ids: list[str] = []
    for concept in concepts_for_code(code):
        if concept.concept_id not in ids:
            ids.append(concept.concept_id)
    return tuple(ids)


def _concept_ids_for_finding(finding: Finding, events: Iterable[DiagnosticEvent]) -> tuple[str, ...]:
    ids: list[str] = []
    for concept_id in finding.related_concepts:
        if concept_id not in ids:
            ids.append(concept_id)
    for event in events:
        for concept_id in _concept_ids_for(event.code):
            if concept_id not in ids:
                ids.append(concept_id)
    return tuple(ids)


def _lesson_ids_for(concept_ids: Iterable[str]) -> tuple[str, ...]:
    lesson_ids: list[str] = []
    for concept_id in concept_ids:
        for lesson in lessons_for_concept(concept_id):
            if lesson.lesson_id not in lesson_ids:
                lesson_ids.append(lesson.lesson_id)
    if not lesson_ids:
        lesson_ids = [lesson.lesson_id for lesson in LESSONS.values()]
    return tuple(lesson_ids)


def _technical_terms(concept_ids: Iterable[str], lesson_ids: Iterable[str]) -> tuple[dict[str, str], ...]:
    terms: list[dict[str, str]] = []
    seen: set[str] = set()
    for concept_id in concept_ids:
        try:
            concept = get_concept(concept_id)
        except KeyError:
            continue
        for term in concept.glossary:
            key = term.term.lower()
            if key not in seen:
                seen.add(key)
                terms.append(term.to_dict())
        key = concept.title.lower()
        if key not in seen and not concept.glossary:
            seen.add(key)
            terms.append(
                {
                    "term": concept.title,
                    "expansion": "",
                    "definition": concept.plain_language,
                    "example": "",
                }
            )
    by_id = LESSONS
    for lesson_id in lesson_ids:
        lesson = by_id.get(lesson_id)
        if lesson is None:
            continue
        for term in lesson.glossary:
            key = term.term.lower()
            if key not in seen:
                seen.add(key)
                terms.append(term.to_dict())
    return tuple(terms)


def _alternatives_for_category(category: str) -> list[str]:
    return list(_CATEGORY_ALTERNATIVES.get(category, (
        "Other stages of the delivery path may produce a similar symptom; this evidence alone does not localize the cause.",
    )))


def _next_tests_for_category(category: str) -> list[str]:
    return list(_NEXT_TESTS.get(category, _GENERIC_NEXT_TESTS))


def _why_it_matters(category: str, concept_ids: tuple[str, ...], *, hypothesis: bool) -> str:
    if hypothesis:
        base = (
            "This matters because a hypothesis suggests where to look next, but it is not a confirmed cause; "
            "acting on the wrong stage can waste troubleshooting effort or hide the real fault."
        )
    else:
        base = (
            "This matters because an observation records what happened in the measured data; it helps narrow "
            "the troubleshooting path without pretending that one observation proves a root cause."
        )
    for concept_id in concept_ids:
        try:
            concept = get_concept(concept_id)
        except KeyError:
            continue
        return f"{base} Key idea — {concept.title}: {concept.plain_language}"
    return base


def _depth_details(
    concept_ids: tuple[str, ...],
    depth: str,
) -> tuple[list[str], dict[str, Any] | None]:
    inferred: list[str] = []
    if depth != "deep_dive":
        return inferred, None
    for concept_id in concept_ids:
        try:
            concept = get_concept(concept_id)
        except KeyError:
            continue
        inferred.append(f"Formal definition — {concept.title}: {concept.formal_definition}")
        for caveat in concept.caveats:
            inferred.append(f"Edge case / caveat — {concept.title}: {caveat}")
    return inferred, None


def _safe_values(evidence: Mapping[str, Any]) -> dict[str, Any]:
    return Redactor().mapping(dict(evidence))


def explain_code(
    code: str,
    *,
    depth: str = "beginner",
    measured_values: Mapping[str, Any] | None = None,
    event_ids: Iterable[str] = (),
    finding_id: str | None = None,
    simulated: bool = False,
) -> EvidenceExplanation:
    """Explain a diagnostic code without inventing measured values.

    If ``measured_values`` is omitted, the result is explicitly a definition-only
    explanation that says no values were supplied.
    """
    depth = _validate_depth(depth)
    info = code_info(code)
    concept_ids = _concept_ids_for(info.code.value)
    lesson_ids = _lesson_ids_for(concept_ids)
    values = _safe_values(measured_values or {})
    measured = [
        f"Definition: {info.title} — {info.summary}",
        "Scope: this explanation is generated from the diagnostic code definition and the measured values supplied to it.",
    ]
    if values:
        if depth == "beginner":
            measured.extend(_fact_strings(values, max_fields=4))
        else:
            measured.extend(_fact_strings(values))
    else:
        measured.append("No measured event values were supplied; no occurrence or magnitude is being claimed.")
    inferred = [
        "No causal hypothesis is added by a code definition explanation; the code describes what evidence the check looks for.",
        "Direct measurements and remembered inference must remain separate in any report.",
    ]
    inferred.extend(_depth_details(concept_ids, depth)[0])
    terms = _technical_terms(concept_ids, lesson_ids)
    disclaimer = "This is a definition-only teaching explanation." if not values else ""
    return EvidenceExplanation(
        event_ids=tuple(event_ids),
        finding_id=finding_id,
        concept_ids=concept_ids,
        lesson_ids=lesson_ids,
        depth=depth,
        title=info.title,
        what_was_measured=(
            f"The diagnostic check '{info.title}' looks for: {info.summary}"
            if not values
            else f"Supplied measured values for '{info.title}': {info.summary}"
        ),
        measured_facts=tuple(measured),
        calculated_or_inferred=tuple(inferred),
        why_it_matters=_why_it_matters(info.category.value, concept_ids, hypothesis=False),
        alternatives=tuple(_alternatives_for_category(info.category.value)),
        additional_tests=tuple(_next_tests_for_category(info.category.value)),
        measured_values=values,
        technical_terms=terms,
        simulated=simulated,
        disclaimer=disclaimer,
    )


def explain_event(
    event: DiagnosticEvent | Mapping[str, Any],
    *,
    depth: str = "beginner",
    simulated: bool = False,
    disclaimer: str = "",
) -> EvidenceExplanation:
    """Explain one observation or hypothesis event strictly from its recorded contract."""
    depth = _validate_depth(depth)
    ev = _event_obj(event)
    info = code_info(ev.code)
    concept_ids = _concept_ids_for(ev.code)
    lesson_ids = _lesson_ids_for(concept_ids)
    values = _safe_values(ev.evidence)

    is_hypothesis = ev.nature is EventNature.HYPOTHESIS
    measured: list[str] = [ev.description]
    if depth == "beginner":
        measured.extend(_fact_strings(values, max_fields=3))
        if ev.start_time is not None or ev.end_time is not None:
            measured.append(
                f"Recorded time range: {_time_fact(ev.start_time)} to {_time_fact(ev.end_time)}"
            )
    else:
        measured.extend(_fact_strings(values))
        measured.append(
            f"Recorded time range: {_time_fact(ev.start_time)} to {_time_fact(ev.end_time)}; "
            f"event duration: {_time_fact(ev.duration)}"
        )
        measured.append(f"Detector: {ev.detector or 'not recorded'} (version {ev.detector_version})")
        measured.append(f"Event confidence: {ev.confidence:.2f}")
        if ev.pid is not None:
            measured.append(f"MPEG-TS PID: 0x{ev.pid:04x} ({ev.pid})")
        if ev.track is not None:
            measured.append(f"Track: {ev.track}")
        if ev.stream_index is not None:
            measured.append(f"Stream index: {ev.stream_index}")

    inferred: list[str] = []
    if is_hypothesis:
        inferred.append(
            f"This event is recorded as a hypothesis, not a direct measurement; confidence is {ev.confidence:.2f}."
        )
    else:
        inferred.append(
            "This event is recorded as a direct observation; the explanation adds no new causal claim."
        )
    inferred.append(
        f"Severity '{ev.severity.value}' and category '{info.category.value}' are assigned by the detector from evidence, not measured by the medical-style certainty of the event itself."
    )
    inferred.extend(_depth_details(concept_ids, depth)[0])
    if depth == "deep_dive":
        inferred.append(
            "Deep-dive mechanics: see the linked lesson references for protocol details; this explanation does not add standards citations beyond those lesson references."
        )

    alternatives = _alternatives_for_category(info.category.value)
    alternatives.append(
        "This single event does not establish where along the delivery path the condition originated."
    )
    terms = _technical_terms(concept_ids, lesson_ids)
    return EvidenceExplanation(
        event_ids=(ev.event_id,),
        finding_id=None,
        concept_ids=concept_ids,
        lesson_ids=lesson_ids,
        depth=depth,
        title=info.title,
        what_was_measured=(
            f"{'Hypothesis' if is_hypothesis else 'Observation'} event '{info.title}' — {info.summary}"
        ),
        measured_facts=tuple(measured),
        calculated_or_inferred=tuple(inferred),
        why_it_matters=_why_it_matters(info.category.value, concept_ids, hypothesis=is_hypothesis),
        alternatives=tuple(alternatives),
        additional_tests=tuple(_next_tests_for_category(info.category.value)),
        measured_values=values,
        technical_terms=terms,
        simulated=simulated,
        disclaimer=disclaimer,
    )


def explain_finding(
    finding: Finding | Mapping[str, Any],
    events: Iterable[DiagnosticEvent | Mapping[str, Any]] = (),
    *,
    depth: str = "beginner",
    simulated: bool = False,
) -> EvidenceExplanation:
    """Explain a finding and its evidence chain without mutating the finding."""
    depth = _validate_depth(depth)
    fd = _finding_obj(finding)
    event_list = [_event_obj(item) for item in events]
    by_id = {event.event_id: event for event in event_list}
    concept_ids = _concept_ids_for_finding(fd, event_list)
    lesson_ids = _lesson_ids_for(concept_ids)
    values: dict[str, Any] = {
        "supporting_event_ids": list(fd.supporting_event_ids),
        "contradicting_event_ids": list(fd.contradicting_event_ids),
        "supporting_evidence": list(fd.supporting_evidence),
        "contradicting_evidence": list(fd.contradicting_evidence),
        "confidence": fd.confidence,
        "confidence_band": fd.confidence_band.value if fd.confidence_band else None,
        "fault_domain": fd.fault_domain.value,
        "alignment_quality": fd.alignment_quality.value if fd.alignment_quality else None,
        "capture_points_used": list(fd.capture_points_used),
        "missing_evidence": list(fd.missing_evidence),
        "suggested_next_test": fd.suggested_next_test,
        "hypothesis_code": fd.hypothesis_code,
    }
    values = _safe_values(values)

    measured: list[str] = [
        "A finding is an inference assembled from referenced observations; it does not introduce a new direct measurement."
    ]
    if fd.supporting_event_ids:
        measured.append("Supporting observation IDs: " + ", ".join(fd.supporting_event_ids))
    if fd.contradicting_event_ids:
        measured.append("Contradicting observation IDs: " + ", ".join(fd.contradicting_event_ids))
    for text in fd.supporting_evidence:
        measured.append(f"Supporting evidence: {text}")
    for text in fd.contradicting_evidence:
        measured.append(f"Contradicting evidence: {text}")
    if depth != "beginner":
        if fd.capture_points_used:
            measured.append("Capture points used: " + ", ".join(fd.capture_points_used))
        if fd.alignment_quality is not None:
            measured.append(f"Alignment quality: {fd.alignment_quality.value}")
        measured.append(
            f"Confidence: {fd.confidence:.2f} ({fd.confidence_band.value if fd.confidence_band else 'unknown'}); "
            f"fault domain: {fd.fault_domain.value}"
        )
        measured.append(f"Detector: {fd.detector or 'not recorded'} (version {fd.detector_version})")
        for event_id in fd.supporting_event_ids:
            referenced = by_id.get(event_id)
            if referenced is not None:
                measured.append(f"Referenced observation {event_id}: {referenced.code} — {referenced.description}")

    if fd.missing_evidence:
        for missing in fd.missing_evidence:
            measured.append(f"Missing evidence (not concealed): {missing}")

    inferred: list[str] = [
        f"Hypothesis (not a direct measurement): {fd.hypothesis}",
        f"Assigned fault domain '{fd.fault_domain.value}' and confidence {fd.confidence:.2f} "
        f"({fd.confidence_band.value if fd.confidence_band else 'unknown'}) by a rule-based combination of evidence.",
        "The hypothesis is not proof of root cause; supporting and contradicting evidence remain separately labelled.",
    ]
    if depth != "beginner":
        inferred.append(f"Hypothesis code: {fd.hypothesis_code}")
    inferred.extend(_depth_details(concept_ids, depth)[0])

    alternatives = list(_FAULT_DOMAIN_ALTERNATIVES[fd.fault_domain])
    for missing in fd.missing_evidence:
        alternatives.append(f"Alternative remains open because evidence is missing: {missing}")
    if not fd.missing_evidence:
        alternatives.append("The rule's confidence is limited by the evidence and checks actually completed; unchecked causes remain possible.")

    tests: list[str] = []
    if fd.suggested_next_test:
        tests.append(f"Suggested next test: {fd.suggested_next_test}")
    if fd.missing_evidence:
        tests.append("Collect or check the missing evidence before treating this hypothesis as confirmed: " + "; ".join(fd.missing_evidence))
    code_categories: list[str] = []
    for event in event_list:
        try:
            category = code_info(event.code).category.value
        except (KeyError, ValueError):
            continue
        if category not in code_categories:
            code_categories.append(category)
    for category in code_categories:
        tests.extend(_next_tests_for_category(category))
    if not tests:
        tests.extend(_GENERIC_NEXT_TESTS)

    terms = _technical_terms(concept_ids, lesson_ids)
    return EvidenceExplanation(
        event_ids=tuple(fd.supporting_event_ids) + tuple(fd.contradicting_event_ids),
        finding_id=fd.finding_id,
        concept_ids=concept_ids,
        lesson_ids=lesson_ids,
        depth=depth,
        title=fd.hypothesis,
        what_was_measured=(
            f"Evidence summary for hypothesis '{fd.hypothesis_code}' — no new measurement is taken; "
            "the referenced observations are the measured facts."
        ),
        measured_facts=tuple(measured),
        calculated_or_inferred=tuple(inferred),
        why_it_matters=_why_it_matters("diagnosis", concept_ids, hypothesis=True),
        alternatives=tuple(alternatives),
        additional_tests=tuple(tests),
        measured_values=values,
        technical_terms=terms,
        simulated=simulated,
        disclaimer="",
    )
