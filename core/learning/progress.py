from __future__ import annotations

import json
import math
import os
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.learning.concept_graph import CONCEPTS
from core.learning.curriculum import LESSONS, lesson_ids_in_order, lessons_for_concept
from core.learning.lesson_models import (
    LEARNING_CONTENT_VERSION,
    ConceptProgress,
    ExerciseAttempt,
    LearningProgress,
    LessonProgress,
)
from core.utils.time import utc_now

MASTERY_NOTE = (
    "Progress records study exposure and completed knowledge checks; it is not proof of mastery "
    "or diagnostic competence, and it never gates diagnostic features."
)
REVIEW_AFTER_INCORRECT_SECONDS = 24 * 60 * 60
REVIEW_AFTER_REVIEWED_SECONDS = 3 * 24 * 60 * 60
SUPPORTED_PROGRESS_SCHEMA_VERSIONS = {"1.0"}


class ProgressError(Exception):
    """Raised when saved progress cannot be decoded safely."""


@dataclass(frozen=True)
class ReviewRecommendation:
    concept_id: str
    title: str
    reason: str
    lesson_ids: tuple[str, ...]
    next_review_at: float | None = None
    priority: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "concept_id": self.concept_id,
            "title": self.title,
            "reason": self.reason,
            "lesson_ids": list(self.lesson_ids),
            "next_review_at": self.next_review_at,
            "priority": self.priority,
        }


def default_progress_path() -> Path:
    """Return the default local progress file path without creating it."""
    override = os.environ.get("STREAM_DIAGNOSER_DATA_DIR")
    if override:
        base = Path(override)
    elif sys.platform == "win32" and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"]) / "StreamDiagnoser"
    elif os.environ.get("XDG_DATA_HOME"):
        base = Path(os.environ["XDG_DATA_HOME"]) / "stream-diagnoser"
    else:
        base = Path.home() / ".local" / "share" / "stream-diagnoser"
    return base / "learning_progress.json"


def new_progress() -> LearningProgress:
    return LearningProgress(content_version=LEARNING_CONTENT_VERSION)


def _require_lesson(lesson_id: str):
    try:
        return LESSONS[lesson_id]
    except KeyError:
        raise KeyError(f"Unknown lesson: {lesson_id}") from None


def _get_lesson_progress(progress: LearningProgress, lesson_id: str) -> LessonProgress:
    return progress.lessons.setdefault(lesson_id, LessonProgress(lesson_id=lesson_id))


def _get_concept_progress(progress: LearningProgress, concept_id: str) -> ConceptProgress:
    return progress.concepts.setdefault(concept_id, ConceptProgress(concept_id=concept_id))


def start_lesson(progress: LearningProgress, lesson_id: str, *, timestamp: float | None = None) -> LessonProgress:
    lesson = _require_lesson(lesson_id)
    del lesson
    ts = utc_now() if timestamp is None else float(timestamp)
    item = _get_lesson_progress(progress, lesson_id)
    if not item.started:
        item.started = True
        item.started_at = ts
    for concept_id in LESSONS[lesson_id].concept_ids:
        cp = _get_concept_progress(progress, concept_id)
        cp.seen = True
    progress.updated_at = ts
    return item


def complete_lesson(
    progress: LearningProgress,
    lesson_id: str,
    *,
    timestamp: float | None = None,
    require_checks: bool = False,
) -> bool:
    """Mark a lesson complete.

    ``require_checks=False`` allows a learner to mark completion after reading
    without treating quiz scores as mastery. The return value is False when
    ``require_checks`` is True and not all checks have been passed.
    """
    lesson = _require_lesson(lesson_id)
    required = {check.check_id for check in lesson.knowledge_checks}
    item = _get_lesson_progress(progress, lesson_id)
    if require_checks and not required.issubset(set(item.checks_passed)):
        return False
    ts = utc_now() if timestamp is None else float(timestamp)
    if not item.started:
        item.started = True
        item.started_at = ts
    item.completed = True
    item.completed_at = ts
    for concept_id in lesson.concept_ids:
        cp = _get_concept_progress(progress, concept_id)
        cp.seen = True
        cp.completed = True
        cp.last_reviewed_at = ts
    progress.updated_at = ts
    return True


def record_exercise_attempt(
    progress: LearningProgress,
    lesson_id: str,
    check_id: str,
    response_index: int,
    *,
    timestamp: float | None = None,
) -> ExerciseAttempt:
    lesson = _require_lesson(lesson_id)
    check = next((item for item in lesson.knowledge_checks if item.check_id == check_id), None)
    if check is None:
        raise KeyError(f"Unknown knowledge check {check_id!r} for lesson {lesson_id!r}")
    if not isinstance(response_index, int) or not (0 <= response_index < len(check.options)):
        raise ValueError("response_index is out of range for this knowledge check")
    ts = utc_now() if timestamp is None else float(timestamp)
    if not math.isfinite(ts):
        raise ValueError("timestamp must be finite")

    lesson_state = _get_lesson_progress(progress, lesson_id)
    if not lesson_state.started:
        lesson_state.started = True
        lesson_state.started_at = ts
    attempt_number = 1 + sum(
        1
        for attempt in progress.attempts
        if attempt.lesson_id == lesson_id and attempt.check_id == check_id
    )
    correct = response_index == check.answer_index
    concept_ids = check.concept_ids or lesson.concept_ids
    attempt = ExerciseAttempt(
        lesson_id=lesson_id,
        check_id=check_id,
        response_index=response_index,
        correct=correct,
        explanation_shown=check.explanation,
        concept_ids=tuple(concept_ids),
        timestamp=ts,
        attempt_number=attempt_number,
    )
    progress.attempts.append(attempt)
    if check_id not in lesson_state.checks_attempted:
        lesson_state.checks_attempted.append(check_id)
    if correct and check_id not in lesson_state.checks_passed:
        lesson_state.checks_passed.append(check_id)

    for concept_id in concept_ids:
        cp = _get_concept_progress(progress, concept_id)
        cp.seen = True
        cp.last_reviewed_at = ts
        if correct:
            cp.completed = True
            if cp.needs_review:
                cp.needs_review = False
                cp.review_step = max(1, cp.review_step)
                cp.next_review_at = ts + REVIEW_AFTER_REVIEWED_SECONDS
            else:
                cp.next_review_at = None
        else:
            cp.needs_review = True
            cp.review_step = 0
            cp.next_review_at = ts + REVIEW_AFTER_INCORRECT_SECONDS

    all_required = {item.check_id for item in lesson.knowledge_checks}
    if lesson_state.started and all_required.issubset(set(lesson_state.checks_passed)):
        lesson_state.completed = True
        lesson_state.completed_at = ts
        for concept_id in lesson.concept_ids:
            cp = _get_concept_progress(progress, concept_id)
            cp.seen = True
            cp.completed = True
            cp.last_reviewed_at = ts
    progress.updated_at = ts
    return attempt


def validate_progress(progress: LearningProgress) -> list[str]:
    errors: list[str] = []
    if progress.progress_schema_version not in SUPPORTED_PROGRESS_SCHEMA_VERSIONS:
        errors.append(
            f"Unsupported progress schema version {progress.progress_schema_version!r}; "
            f"supported: {sorted(SUPPORTED_PROGRESS_SCHEMA_VERSIONS)}"
        )
    if progress.content_version != LEARNING_CONTENT_VERSION:
        errors.append(
            f"Content version differs: saved {progress.content_version!r}, current {LEARNING_CONTENT_VERSION!r}"
        )
    for lesson_id in progress.lessons:
        if lesson_id not in LESSONS:
            errors.append(f"Progress contains unknown lesson {lesson_id!r}")
            continue
        known_checks = {check.check_id for check in LESSONS[lesson_id].knowledge_checks}
        state = progress.lessons[lesson_id]
        for check_id in state.checks_attempted:
            if check_id not in known_checks:
                errors.append(f"Lesson {lesson_id!r} has unknown attempted check {check_id!r}")
        for check_id in state.checks_passed:
            if check_id not in known_checks:
                errors.append(f"Lesson {lesson_id!r} has unknown passed check {check_id!r}")
            if check_id not in state.checks_attempted:
                errors.append(f"Lesson {lesson_id!r} passed {check_id!r} without attempting it")
    for concept_id in progress.concepts:
        if concept_id not in CONCEPTS:
            errors.append(f"Progress contains unknown concept {concept_id!r}")
    seen_attempts: set[tuple[str, str, int]] = set()
    for attempt in progress.attempts:
        lesson = LESSONS.get(attempt.lesson_id)
        if lesson is None:
            errors.append(f"Attempt references unknown lesson {attempt.lesson_id!r}")
            continue
        check = next((item for item in lesson.knowledge_checks if item.check_id == attempt.check_id), None)
        if check is None:
            errors.append(f"Attempt references unknown check {attempt.check_id!r} in {attempt.lesson_id!r}")
            continue
        if not (0 <= attempt.response_index < len(check.options)):
            errors.append(f"Attempt {attempt.lesson_id}/{attempt.check_id} has out-of-range response index")
        if attempt.attempt_number < 1:
            errors.append(f"Attempt {attempt.lesson_id}/{attempt.check_id} has invalid attempt_number")
        if attempt.attempt_number in seen_attempts:
            errors.append(f"Duplicate attempt number for {attempt.lesson_id}/{attempt.check_id}: {attempt.attempt_number}")
        seen_attempts.add((attempt.lesson_id, attempt.check_id, attempt.attempt_number))
        if not math.isfinite(attempt.timestamp):
            errors.append(f"Attempt {attempt.lesson_id}/{attempt.check_id} has non-finite timestamp")
    return errors


def review_recommendations(
    progress: LearningProgress,
    *,
    now: float | None = None,
    limit: int = 10,
) -> list[ReviewRecommendation]:
    current = time.time() if now is None else float(now)
    urgent: list[ReviewRecommendation] = []
    scheduled: list[ReviewRecommendation] = []
    for concept_id, cp in progress.concepts.items():
        concept = CONCEPTS.get(concept_id)
        if concept is None:
            continue
        lessons = tuple(lesson.lesson_id for lesson in lessons_for_concept(concept_id))
        if cp.needs_review:
            due = cp.next_review_at
            reason = "A knowledge check was answered incorrectly or this concept was marked for review."
            if due is not None and due <= current:
                reason = "Review is due after an earlier incorrect check."
            urgent.append(
                ReviewRecommendation(
                    concept_id=concept_id,
                    title=concept.title,
                    reason=reason,
                    lesson_ids=lessons,
                    next_review_at=due,
                    priority=30 if due is None or due <= current else 20,
                )
            )
        elif cp.seen and not cp.completed:
            urgent.append(
                ReviewRecommendation(
                    concept_id=concept_id,
                    title=concept.title,
                    reason="You have seen this concept, but it is not yet marked complete in a lesson.",
                    lesson_ids=lessons,
                    next_review_at=cp.next_review_at,
                    priority=10,
                )
            )
        elif cp.completed and cp.next_review_at is not None and cp.next_review_at <= current:
            scheduled.append(
                ReviewRecommendation(
                    concept_id=concept_id,
                    title=concept.title,
                    reason="A scheduled review is due; refresh the idea and its caveats.",
                    lesson_ids=lessons,
                    next_review_at=cp.next_review_at,
                    priority=5,
                )
            )
    urgent.sort(key=lambda item: (-item.priority, item.next_review_at or 0.0, item.concept_id))
    scheduled.sort(key=lambda item: (item.next_review_at or 0.0, item.concept_id))
    return (urgent + scheduled)[: max(0, limit)]


def next_lesson_id(progress: LearningProgress) -> str | None:
    """Return the next recommended lesson without gating any feature."""
    order = lesson_ids_in_order()
    for lesson_id in order:
        state = progress.lessons.get(lesson_id)
        if state is not None and state.completed:
            continue
        lesson = LESSONS[lesson_id]
        for prereq in lesson.prerequisite_concepts:
            cp = progress.concepts.get(prereq)
            if cp is not None and (cp.seen or cp.completed):
                continue
            for prerequisite_lesson in lessons_for_concept(prereq):
                p_state = progress.lessons.get(prerequisite_lesson.lesson_id)
                if p_state is None or not p_state.completed:
                    return prerequisite_lesson.lesson_id
        return lesson_id
    return None


def progress_summary(progress: LearningProgress) -> dict[str, Any]:
    completed_lessons = sum(1 for item in progress.lessons.values() if item.completed)
    completed_concepts = sum(1 for item in progress.concepts.values() if item.completed)
    correct_checks = sum(1 for attempt in progress.attempts if attempt.correct)
    return {
        "lessons_total": len(LESSONS),
        "lessons_completed": completed_lessons,
        "concepts_total": len(CONCEPTS),
        "concepts_completed": completed_concepts,
        "attempts_total": len(progress.attempts),
        "attempts_correct": correct_checks,
        "next_lesson_id": next_lesson_id(progress),
        "review_recommendations": [item.to_dict() for item in review_recommendations(progress)],
        "content_version": progress.content_version,
        "progress_schema_version": progress.progress_schema_version,
        "note": MASTERY_NOTE,
    }


class ProgressStore:
    """Atomic local JSON progress storage; no network or credential data."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else default_progress_path()

    def load(self) -> LearningProgress:
        if not self.path.exists():
            return new_progress()
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ProgressError(f"Could not read learning progress from {self.path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ProgressError(f"Learning progress in {self.path} must be a JSON object")
        version = str(data.get("progress_schema_version", "1.0"))
        if version not in SUPPORTED_PROGRESS_SCHEMA_VERSIONS:
            raise ProgressError(f"Unsupported learning progress schema version: {version}")
        try:
            return LearningProgress.from_dict(data)
        except (KeyError, TypeError, ValueError) as exc:
            raise ProgressError(f"Invalid learning progress in {self.path}: {exc}") from exc

    def save(self, progress: LearningProgress) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(progress.to_dict(), indent=2, sort_keys=True, allow_nan=False)
        temp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=self.path.name + ".",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temp_name = handle.name
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.chmod(temp_name, 0o600)
            except OSError:
                pass
            os.replace(temp_name, self.path)
            temp_name = None
        except (OSError, ValueError, TypeError) as exc:
            raise ProgressError(f"Could not save learning progress to {self.path}: {exc}") from exc
        finally:
            if temp_name is not None:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass

    def reset(self) -> LearningProgress:
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise ProgressError(f"Could not reset learning progress at {self.path}: {exc}") from exc
        return new_progress()


class LearningProgressService:
    """Small stateful service for UI/CLI use over a local ProgressStore."""

    def __init__(self, path: str | Path | None = None):
        self.store = ProgressStore(path)
        self.progress = self.store.load()

    def start_lesson(self, lesson_id: str, *, timestamp: float | None = None, save: bool = True) -> LessonProgress:
        result = start_lesson(self.progress, lesson_id, timestamp=timestamp)
        if save:
            self.store.save(self.progress)
        return result

    def record_attempt(
        self,
        lesson_id: str,
        check_id: str,
        response_index: int,
        *,
        timestamp: float | None = None,
        save: bool = True,
    ) -> ExerciseAttempt:
        attempt = record_exercise_attempt(
            self.progress,
            lesson_id,
            check_id,
            response_index,
            timestamp=timestamp,
        )
        if save:
            self.store.save(self.progress)
        return attempt

    def complete_lesson(
        self,
        lesson_id: str,
        *,
        timestamp: float | None = None,
        require_checks: bool = False,
        save: bool = True,
    ) -> bool:
        result = complete_lesson(
            self.progress,
            lesson_id,
            timestamp=timestamp,
            require_checks=require_checks,
        )
        if save and result:
            self.store.save(self.progress)
        return result

    def reset(self) -> LearningProgress:
        self.progress = self.store.reset()
        return self.progress

    def summary(self) -> dict[str, Any]:
        return progress_summary(self.progress)
