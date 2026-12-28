from __future__ import annotations

import json
import os

import pytest

from core.learning.curriculum import LESSONS, lesson_ids_in_order
from core.learning.progress import (
    MASTERY_NOTE,
    LearningProgressService,
    ProgressError,
    ProgressStore,
    complete_lesson,
    next_lesson_id,
    progress_summary,
    record_exercise_attempt,
    review_recommendations,
    start_lesson,
    validate_progress,
)

FIRST = "lesson.foundations.streaming-media"


def _wrong_index(check) -> int:
    return (check.answer_index + 1) % len(check.options)


def test_wrong_answer_gives_feedback_marks_review_and_does_not_complete_lesson(tmp_path):
    store = ProgressStore(tmp_path / "progress.json")
    progress = store.load()
    start_lesson(progress, FIRST, timestamp=100.0)
    lesson = LESSONS[FIRST]
    check = lesson.knowledge_checks[0]
    attempt = record_exercise_attempt(progress, FIRST, check.check_id, _wrong_index(check), timestamp=101.0)
    assert attempt.correct is False
    assert attempt.attempt_number == 1
    assert attempt.explanation_shown == check.explanation
    assert attempt.concept_ids == check.concept_ids
    state = progress.lessons[FIRST]
    assert state.started is True
    assert state.completed is False
    assert check.check_id in state.checks_attempted
    assert check.check_id not in state.checks_passed
    concept_state = progress.concepts[check.concept_ids[0]]
    assert concept_state.seen is True
    assert concept_state.needs_review is True
    assert concept_state.completed is False
    assert concept_state.next_review_at == 101.0 + 24 * 60 * 60
    recs = review_recommendations(progress, now=102.0)
    assert recs and recs[0].concept_id == check.concept_ids[0]
    assert "incorrect" in recs[0].reason.lower()
    assert validate_progress(progress) == []


def test_correct_attempts_can_complete_lesson_and_show_mastery_disclaimer(tmp_path):
    store = ProgressStore(tmp_path / "p.json")
    progress = store.load()
    start_lesson(progress, FIRST, timestamp=10.0)
    lesson = LESSONS[FIRST]
    for index, check in enumerate(lesson.knowledge_checks):
        attempt = record_exercise_attempt(progress, FIRST, check.check_id, check.answer_index, timestamp=20.0 + index)
        assert attempt.correct is True
    state = progress.lessons[FIRST]
    assert state.completed is True
    assert state.completed_at == 20.0 + len(lesson.knowledge_checks) - 1
    assert set(state.checks_passed) == {check.check_id for check in lesson.knowledge_checks}
    assert all(progress.concepts[concept_id].completed for concept_id in lesson.concept_ids)
    assert next_lesson_id(progress) == lesson.next_lesson_id
    summary = progress_summary(progress)
    assert summary["lessons_completed"] == 1
    assert summary["next_lesson_id"] == lesson.next_lesson_id
    assert summary["note"] == MASTERY_NOTE
    assert "not proof of mastery" in summary["note"].lower()
    assert validate_progress(progress) == []


def test_progress_is_atomically_persisted_reloaded_and_reset(tmp_path):
    path = tmp_path / "nested" / "progress.json"
    service = LearningProgressService(path)
    service.start_lesson(FIRST, timestamp=5.0)
    check = LESSONS[FIRST].knowledge_checks[0]
    service.record_attempt(FIRST, check.check_id, check.answer_index, timestamp=6.0)
    assert path.exists()
    assert not list(path.parent.glob("*.tmp"))
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["progress_schema_version"] == "1.0"
    if os.name == "posix":
        assert path.stat().st_mode & 0o077 == 0
    reloaded = LearningProgressService(path)
    assert len(reloaded.progress.attempts) == 1
    assert reloaded.progress.lessons[FIRST].started is True
    assert reloaded.progress.attempts[0].correct is True
    assert reloaded.summary()["attempts_correct"] == 1
    reset = reloaded.reset()
    assert reset.attempts == []
    assert not path.exists()


def test_progress_store_handles_corrupt_or_unsupported_files_without_partial_data(tmp_path):
    path = tmp_path / "progress.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ProgressError):
        ProgressStore(path).load()
    path.write_text(json.dumps({"progress_schema_version": "99.0"}), encoding="utf-8")
    with pytest.raises(ProgressError):
        ProgressStore(path).load()
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ProgressError):
        ProgressStore(path).load()


def test_complete_lesson_require_checks_option_and_invalid_inputs(tmp_path):
    progress = LearningProgressService(tmp_path / "p.json").progress
    lesson = LESSONS[FIRST]
    assert complete_lesson(progress, FIRST, require_checks=True, timestamp=1.0) is False
    assert progress.lessons[FIRST].completed is False
    assert complete_lesson(progress, FIRST, timestamp=2.0) is True
    assert progress.lessons[FIRST].completed is True
    with pytest.raises(KeyError):
        record_exercise_attempt(progress, "unknown", "check", 0)
    with pytest.raises(KeyError):
        record_exercise_attempt(progress, FIRST, "unknown-check", 0)
    with pytest.raises(ValueError):
        record_exercise_attempt(progress, FIRST, lesson.knowledge_checks[0].check_id, 999)
    check = lesson.knowledge_checks[0]
    with pytest.raises(ValueError):
        record_exercise_attempt(progress, FIRST, check.check_id, 0, timestamp=float("nan"))


def test_validate_progress_reports_unknown_ids_and_inconsistent_passed_checks(tmp_path):
    progress = LearningProgressService(tmp_path / "p.json").progress
    check = LESSONS[FIRST].knowledge_checks[0]
    start_lesson(progress, FIRST)
    progress.lessons[FIRST].checks_passed.append(check.check_id)
    errors = validate_progress(progress)
    assert any("without attempting" in error for error in errors)
    progress.lessons["lesson.fake"] = progress.lessons[FIRST]
    progress.concepts["concept.fake"] = next(iter(progress.concepts.values()))
    errors = validate_progress(progress)
    assert any("unknown lesson" in error for error in errors)
    assert any("unknown concept" in error for error in errors)
    assert lesson_ids_in_order()[0] == FIRST
