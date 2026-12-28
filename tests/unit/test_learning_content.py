from __future__ import annotations

from core.learning.concept_graph import (
    CONCEPTS,
    concepts_for_code,
    missing_prerequisites,
    related_codes_for_concept,
    topological_order,
    validate_concept_graph,
)
from core.learning.curriculum import (
    LESSONS,
    MODULES,
    lesson_ids_in_order,
    lessons_for_code,
    validate_curriculum,
)
from core.models.codes import all_codes


def test_concept_graph_and_curriculum_validate_and_cover_every_code():
    assert validate_concept_graph() == []
    assert validate_curriculum() == []
    assert len(CONCEPTS) >= 40
    order = topological_order()
    assert set(order) == set(CONCEPTS)
    positions = {concept_id: index for index, concept_id in enumerate(order)}
    for concept in CONCEPTS.values():
        for prereq in concept.prerequisites:
            assert positions[prereq] < positions[concept.concept_id]
    routed_concepts = {concept.concept_id for code in all_codes() for concept in concepts_for_code(code)}
    for concept_id in routed_concepts:
        assert related_codes_for_concept(concept_id)
    for code in all_codes():
        concepts = concepts_for_code(code)
        assert concepts, f"{code} has no learning concept"
        for concept in concepts:
            assert code.value in concept.related_codes
        assert lessons_for_code(code), f"{code} has no lesson route"


def test_curriculum_order_teaches_prerequisites_before_dependent_lessons():
    order = lesson_ids_in_order()
    assert order == [lesson.lesson_id for lesson in LESSONS.values()]
    covered: set[str] = set()
    for lesson_id in order:
        lesson = LESSONS[lesson_id]
        for prerequisite in lesson.prerequisite_concepts:
            assert prerequisite in covered, f"{lesson_id} requires {prerequisite} before it is taught"
        for concept_id in lesson.concept_ids:
            assert concept_id in CONCEPTS
            covered.add(concept_id)
        assert lesson.knowledge_checks
        assert lesson.objectives
        assert lesson.content_blocks
        assert lesson.glossary
        for check in lesson.knowledge_checks:
            assert check.explanation
            assert 0 <= check.answer_index < len(check.options)
        assert lesson.prerequisite_concepts != tuple(lesson.concept_ids)
    assert covered == set(CONCEPTS)
    module_lessons = {lesson_id for module in MODULES.values() for lesson_id in module.lesson_ids}
    assert module_lessons == set(LESSONS)


def test_first_lesson_is_accessible_to_a_first_time_learner():
    first_id = lesson_ids_in_order()[0]
    lesson = LESSONS[first_id]
    assert lesson.difficulty == "beginner"
    assert lesson.prerequisite_concepts == ()
    assert missing_prerequisites(list(lesson.concept_ids)) == []
    full_names = {term.term.lower(): term for term in lesson.glossary}
    assert "aac" in full_names and "advanced audio coding" in full_names["aac"].expansion.lower()
    assert "h.264" in full_names
    assert "mpeg-ts" in full_names and "transport stream" in full_names["mpeg-ts"].expansion.lower()
    assert "mp4" in full_names
    assert "codec" in full_names and "container" in full_names
    for term in lesson.glossary:
        assert term.definition
    assert len(lesson.knowledge_checks) >= 3
    assert any(block.kind == "worked_example" for block in lesson.content_blocks)
    assert any(block.kind == "visual" for block in lesson.content_blocks)
    assert any(block.kind == "practical_relevance" for block in lesson.content_blocks)


def test_learning_is_independent_of_live_stream_objects():
    assert len(LESSONS) == 16
    assert sum(bool(lesson.references) for lesson in LESSONS.values()) >= 10
    for lesson in LESSONS.values():
        for block in lesson.blocks_of_kind("lab"):
            assert block.data.get("simulated") is True
