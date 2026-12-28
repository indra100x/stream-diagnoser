from __future__ import annotations

import copy

import pytest

from core.learning.explanation import (
    EXPLANATION_DEPTHS,
    explain_code,
    explain_event,
    explain_finding,
)
from core.learning.interactive_lab import LABS, SIMULATION_LABEL, run_lab
from core.learning.lesson_engine import (
    lesson_navigation,
    lesson_outline,
    render_lesson_html,
    render_lesson_markdown,
    search_lessons,
)
from core.models.codes import DiagnosticCode
from core.models.diagnostic_event import DiagnosticEvent, EventNature
from core.models.finding import Finding


def test_every_lab_runs_offline_is_labelled_simulated_and_documents_limitations():
    assert len(LABS) == 7
    for lab_id in LABS:
        result = run_lab(lab_id)
        assert result.simulated is True
        assert result.label == SIMULATION_LABEL
        assert "SIMULATED" in result.label
        assert result.setup and result.expected and result.actual
        assert result.limitations
        assert all(result.limitations)
        assert isinstance(result.measurements, dict)
        assert result.to_dict()["simulated"] is True
        result2 = run_lab(lab_id)
        assert result.actual == result2.actual
    with pytest.raises(KeyError):
        run_lab("lab.does.not.exist")
    with pytest.raises(ValueError):
        run_lab("lab.buffer_fill", {"consumption_rate": 0})


def test_lesson_renderers_hide_answers_by_default_and_escape_html():
    lesson_id = "lesson.foundations.streaming-media"
    markdown = render_lesson_markdown(lesson_id)
    assert markdown.startswith("# What is a media stream?")
    assert "## Objectives" in markdown
    assert "## Glossary" in markdown
    assert "**Answer:**" not in markdown
    with_answers = render_lesson_markdown(lesson_id, include_answers=True)
    assert "**Answer:**" in with_answers
    assert "**Explanation:**" in with_answers
    html = render_lesson_html(lesson_id)
    assert html.startswith("<!doctype html>")
    assert "<style>" in html
    assert 'src="http' not in html and "https://" not in html
    assert "<script" not in html
    outline = lesson_outline(lesson_id)
    assert outline["checks"]
    assert "answer_index" not in outline["checks"][0]
    assert "answer_index" not in outline["lesson"]["knowledge_checks"][0]
    outline_with = lesson_outline(lesson_id, include_answers=True)
    assert "answer_index" in outline_with["checks"][0]


def test_lesson_search_and_navigation_are_guidance_not_locks():
    results = search_lessons("continuity counters")
    assert results
    assert any(lesson.lesson_id == "lesson.mpegts.continuity" for lesson in results)
    code_results = search_lessons("", code="TS_SYNC_LOSS")
    assert code_results and all("mpegts.sync" in lesson.concept_ids for lesson in code_results)
    assert search_lessons("", module_id="module.foundations") == [
        lesson for lesson in search_lessons() if lesson.module_id == "module.foundations"
    ]
    nav = lesson_navigation("lesson.mpegts.continuity")
    assert nav.can_open is True
    assert nav.prerequisites.ready is False
    assert nav.previous_lesson_id is not None
    assert nav.next_lesson_id == "lesson.timing.clock-timestamps"


def _event(**overrides):
    base = dict(
        session_id="learn-session",
        code="TS_CONTINUITY_GAP",
        severity="warning",
        description="Continuity gap on PID 256",
        detector="test.detector",
        detector_version="1.2.3",
        pid=256,
        start_time=1.25,
        end_time=1.75,
        evidence={"expected_counter": 2, "actual_counter": 5, "missing_packets": 2},
    )
    base.update(overrides)
    return DiagnosticEvent.create(**base)


def test_beginner_event_explanation_defines_terms_and_explains_why_evidence_matters():
    event = _event()
    explanation = explain_event(event, depth="beginner")
    assert explanation.event_ids == (event.event_id,)
    assert explanation.concept_ids == ("mpegts.continuity",)
    assert "lesson.mpegts.continuity" in explanation.lesson_ids
    assert explanation.what_was_measured
    assert any(fact.startswith("expected_counter: 2") for fact in explanation.measured_facts)
    assert explanation.why_it_matters
    assert explanation.alternatives
    assert explanation.additional_tests
    assert explanation.technical_terms
    assert any(term["term"] == "continuity counter" for term in explanation.technical_terms)
    assert explanation.measured_values == event.evidence
    assert explanation.simulated is False


def test_technical_and_deep_dive_explanations_show_actual_values_times_and_formal_mechanics():
    event = _event()
    technical = explain_event(event, depth="technical")
    text = "\n".join(technical.measured_facts)
    assert "1.250000 s" in text and "1.750000 s" in text
    assert "test.detector" in text and "1.2.3" in text
    assert "PID: 0x0100 (256)" in text
    assert "Event confidence: 1.00" in text
    assert "actual_counter: 5" in text
    deep = explain_event(event, depth="deep_dive")
    assert "Formal definition" in "\n".join(deep.calculated_or_inferred)
    assert "Counter gaps can result from packet loss" in "\n".join(deep.calculated_or_inferred)
    assert "Standards" not in "\n".join(deep.measured_facts)
    with pytest.raises(ValueError):
        explain_event(event, depth="expert")


def test_code_definition_explanation_never_invents_measurement():
    explanation = explain_code("TS_SYNC_LOSS")
    assert explanation.event_ids == ()
    assert explanation.measured_values == {}
    assert any("No measured event values were supplied" in fact for fact in explanation.measured_facts)
    assert "definition-only" in explanation.disclaimer
    assert explanation.concept_ids
    assert explanation.lesson_ids
    with_values = explain_code("TS_SYNC_LOSS", measured_values={"skipped_bytes": 188}, depth="technical")
    assert with_values.measured_values == {"skipped_bytes": 188}
    assert any("skipped_bytes: 188" in fact for fact in with_values.measured_facts)
    with pytest.raises(ValueError):
        explain_code("NOT_A_CODE")


def test_finding_explanation_shows_chain_contradictions_missing_evidence_and_does_not_mutate():
    supporting = _event()
    contradicting = _event(
        code="TS_DISCONTINUITY_INDICATOR",
        severity="info",
        description="Discontinuity flag preceded the counter jump",
        event_id="contradict-1",
        evidence={"discontinuity_indicator": True},
    )
    finding = Finding(
        session_id="learn-session",
        hypothesis_code="hypothesis.transport_impairment",
        hypothesis="Transport packet loss occurred between the capture points.",
        fault_domain="between_capture_points",
        supporting_event_ids=[supporting.event_id],
        contradicting_event_ids=[contradicting.event_id],
        supporting_evidence=["Continuity gap on PID 256"],
        contradicting_evidence=["Discontinuity flag immediately before the jump"],
        confidence=0.55,
        missing_evidence=["Capture-drop statistics from both capture points"],
        suggested_next_test="Capture at an intermediate point and compare aligned packets.",
        related_concepts=["mpegts.continuity"],
    )
    before = copy.deepcopy(finding.to_dict())
    explanation = explain_finding(finding, [supporting, contradicting], depth="technical")
    assert finding.to_dict() == before
    assert explanation.finding_id == finding.finding_id
    assert explanation.event_ids == (supporting.event_id, contradicting.event_id)
    assert "mpegts.continuity" in explanation.concept_ids
    assert any("Supporting evidence" in fact for fact in explanation.measured_facts)
    assert any("Contradicting evidence" in fact for fact in explanation.measured_facts)
    assert any("Missing evidence" in fact for fact in explanation.measured_facts)
    assert any("not a direct measurement" in fact for fact in explanation.calculated_or_inferred)
    assert any("Capture-drop statistics" in alt for alt in explanation.alternatives)
    assert any("Suggested next test" in test for test in explanation.additional_tests)


def test_hypothesis_event_is_labeled_as_inference_not_observation():
    hypothesis_event = _event(
        code=DiagnosticCode.TS_PID_DISAPPEARED,
        nature=EventNature.HYPOTHESIS,
        confidence=0.4,
        description="PID 256 may have disappeared during the tail window",
    )
    explanation = explain_event(hypothesis_event, depth="deep_dive")
    assert any("hypothesis, not a direct measurement" in item for item in explanation.calculated_or_inferred)
    assert explanation.measured_values == hypothesis_event.evidence
    assert all(depth in EXPLANATION_DEPTHS for depth in ("beginner", "technical", "deep_dive"))
