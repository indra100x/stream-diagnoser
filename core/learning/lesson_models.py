from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

LEARNING_CONTENT_VERSION = "1.0.0"


@dataclass(frozen=True)
class ContentBlock:
    """A reusable lesson block (plain language, formal definition, visual, etc.)."""

    kind: str
    title: str
    text: str = ""
    bullets: tuple[str, ...] = ()
    data: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.kind or not self.title:
            raise ValueError("ContentBlock requires kind and title")

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "title": self.title,
            "text": self.text,
            "bullets": list(self.bullets),
            "data": dict(self.data),
        }


@dataclass(frozen=True)
class GlossaryTerm:
    term: str
    expansion: str
    definition: str
    example: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "term": self.term,
            "expansion": self.expansion,
            "definition": self.definition,
            "example": self.example,
        }


@dataclass(frozen=True)
class KnowledgeCheck:
    check_id: str
    question: str
    options: tuple[str, ...]
    answer_index: int
    explanation: str
    concept_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if len(self.options) < 2:
            raise ValueError("KnowledgeCheck requires at least two options")
        if not (0 <= self.answer_index < len(self.options)):
            raise ValueError("KnowledgeCheck answer_index is out of range")
        if not self.explanation:
            raise ValueError("KnowledgeCheck requires an explanation for every answer")

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "question": self.question,
            "options": list(self.options),
            "answer_index": self.answer_index,
            "explanation": self.explanation,
            "concept_ids": list(self.concept_ids),
        }


@dataclass(frozen=True)
class Lesson:
    lesson_id: str
    module_id: str
    title: str
    summary: str
    difficulty: str
    objectives: tuple[str, ...]
    prerequisite_concepts: tuple[str, ...]
    concept_ids: tuple[str, ...]
    content_blocks: tuple[ContentBlock, ...]
    glossary: tuple[GlossaryTerm, ...]
    knowledge_checks: tuple[KnowledgeCheck, ...]
    lab_ids: tuple[str, ...] = ()
    next_lesson_id: str | None = None
    references: tuple[str, ...] = ()
    content_version: str = LEARNING_CONTENT_VERSION

    def __post_init__(self) -> None:
        if not self.lesson_id or not self.module_id or not self.title:
            raise ValueError("Lesson requires lesson_id, module_id and title")
        if not self.objectives:
            raise ValueError("Lesson requires learning objectives")
        if not self.content_blocks:
            raise ValueError("Lesson requires content blocks")
        if not self.knowledge_checks:
            raise ValueError("Lesson requires at least one knowledge check")
        if self.difficulty not in ("beginner", "intermediate", "advanced"):
            raise ValueError("Lesson difficulty must be beginner, intermediate or advanced")

    def blocks_of_kind(self, kind: str) -> list[ContentBlock]:
        return [block for block in self.content_blocks if block.kind == kind]

    def to_dict(self) -> dict[str, Any]:
        return {
            "lesson_id": self.lesson_id,
            "module_id": self.module_id,
            "title": self.title,
            "summary": self.summary,
            "difficulty": self.difficulty,
            "objectives": list(self.objectives),
            "prerequisite_concepts": list(self.prerequisite_concepts),
            "concept_ids": list(self.concept_ids),
            "content_blocks": [block.to_dict() for block in self.content_blocks],
            "glossary": [term.to_dict() for term in self.glossary],
            "knowledge_checks": [check.to_dict() for check in self.knowledge_checks],
            "lab_ids": list(self.lab_ids),
            "next_lesson_id": self.next_lesson_id,
            "references": list(self.references),
            "content_version": self.content_version,
        }


@dataclass(frozen=True)
class LessonModule:
    module_id: str
    title: str
    description: str
    lesson_ids: tuple[str, ...]
    order: int
    difficulty: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "module_id": self.module_id,
            "title": self.title,
            "description": self.description,
            "lesson_ids": list(self.lesson_ids),
            "order": self.order,
            "difficulty": self.difficulty,
        }


@dataclass(frozen=True)
class Concept:
    concept_id: str
    title: str
    plain_language: str
    formal_definition: str
    difficulty: str
    prerequisites: tuple[str, ...] = ()
    glossary: tuple[GlossaryTerm, ...] = ()
    related_codes: tuple[str, ...] = ()
    caveats: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.concept_id or not self.title:
            raise ValueError("Concept requires concept_id and title")
        if not self.plain_language or not self.formal_definition:
            raise ValueError("Concept requires plain_language and formal_definition")
        if self.difficulty not in ("beginner", "intermediate", "advanced"):
            raise ValueError("Concept difficulty must be beginner, intermediate or advanced")

    def to_dict(self) -> dict[str, Any]:
        return {
            "concept_id": self.concept_id,
            "title": self.title,
            "plain_language": self.plain_language,
            "formal_definition": self.formal_definition,
            "difficulty": self.difficulty,
            "prerequisites": list(self.prerequisites),
            "glossary": [term.to_dict() for term in self.glossary],
            "related_codes": list(self.related_codes),
            "caveats": list(self.caveats),
        }


@dataclass(frozen=True)
class ExerciseAttempt:
    lesson_id: str
    check_id: str
    response_index: int
    correct: bool
    explanation_shown: str
    concept_ids: tuple[str, ...]
    timestamp: float
    attempt_number: int = 1

    def __post_init__(self) -> None:
        if not self.lesson_id or not self.check_id:
            raise ValueError("ExerciseAttempt requires lesson_id and check_id")
        if not math.isfinite(self.timestamp):
            raise ValueError("ExerciseAttempt timestamp must be finite")

    def to_dict(self) -> dict[str, Any]:
        return {
            "lesson_id": self.lesson_id,
            "check_id": self.check_id,
            "response_index": self.response_index,
            "correct": self.correct,
            "explanation_shown": self.explanation_shown,
            "concept_ids": list(self.concept_ids),
            "timestamp": self.timestamp,
            "attempt_number": self.attempt_number,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExerciseAttempt:
        return cls(
            lesson_id=data["lesson_id"],
            check_id=data["check_id"],
            response_index=int(data.get("response_index", -1)),
            correct=bool(data.get("correct", False)),
            explanation_shown=str(data.get("explanation_shown", "")),
            concept_ids=tuple(data.get("concept_ids", ())),
            timestamp=float(data.get("timestamp", 0.0)),
            attempt_number=int(data.get("attempt_number", 1)),
        )


@dataclass
class LessonProgress:
    lesson_id: str
    started: bool = False
    completed: bool = False
    started_at: float | None = None
    completed_at: float | None = None
    checks_passed: list[str] = field(default_factory=list)
    checks_attempted: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "lesson_id": self.lesson_id,
            "started": self.started,
            "completed": self.completed,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "checks_passed": list(self.checks_passed),
            "checks_attempted": list(self.checks_attempted),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LessonProgress:
        return cls(
            lesson_id=data["lesson_id"],
            started=bool(data.get("started", False)),
            completed=bool(data.get("completed", False)),
            started_at=data.get("started_at"),
            completed_at=data.get("completed_at"),
            checks_passed=list(data.get("checks_passed", [])),
            checks_attempted=list(data.get("checks_attempted", [])),
        )


@dataclass
class ConceptProgress:
    concept_id: str
    seen: bool = False
    completed: bool = False
    needs_review: bool = False
    last_reviewed_at: float | None = None
    next_review_at: float | None = None
    review_step: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "concept_id": self.concept_id,
            "seen": self.seen,
            "completed": self.completed,
            "needs_review": self.needs_review,
            "last_reviewed_at": self.last_reviewed_at,
            "next_review_at": self.next_review_at,
            "review_step": self.review_step,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ConceptProgress:
        return cls(
            concept_id=data["concept_id"],
            seen=bool(data.get("seen", False)),
            completed=bool(data.get("completed", False)),
            needs_review=bool(data.get("needs_review", False)),
            last_reviewed_at=data.get("last_reviewed_at"),
            next_review_at=data.get("next_review_at"),
            review_step=int(data.get("review_step", 0)),
        )


@dataclass
class LearningProgress:
    progress_schema_version: str = "1.0"
    content_version: str = LEARNING_CONTENT_VERSION
    lessons: dict[str, LessonProgress] = field(default_factory=dict)
    concepts: dict[str, ConceptProgress] = field(default_factory=dict)
    attempts: list[ExerciseAttempt] = field(default_factory=list)
    updated_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "progress_schema_version": self.progress_schema_version,
            "content_version": self.content_version,
            "lessons": {k: v.to_dict() for k, v in self.lessons.items()},
            "concepts": {k: v.to_dict() for k, v in self.concepts.items()},
            "attempts": [attempt.to_dict() for attempt in self.attempts],
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LearningProgress:
        progress = cls(
            progress_schema_version=str(data.get("progress_schema_version", "1.0")),
            content_version=str(data.get("content_version", LEARNING_CONTENT_VERSION)),
            updated_at=data.get("updated_at"),
        )
        progress.lessons = {
            key: LessonProgress.from_dict(value)
            for key, value in (data.get("lessons") or {}).items()
        }
        progress.concepts = {
            key: ConceptProgress.from_dict(value)
            for key, value in (data.get("concepts") or {}).items()
        }
        progress.attempts = [
            ExerciseAttempt.from_dict(item) for item in (data.get("attempts") or [])
        ]
        return progress


@dataclass(frozen=True)
class EvidenceExplanation:
    """Read-only explanation generated from an event/finding contract.

    Explanations never modify diagnostic facts or findings.
    """

    event_ids: tuple[str, ...]
    finding_id: str | None
    concept_ids: tuple[str, ...]
    lesson_ids: tuple[str, ...]
    depth: str
    title: str
    what_was_measured: str
    measured_facts: tuple[str, ...]
    calculated_or_inferred: tuple[str, ...]
    why_it_matters: str
    alternatives: tuple[str, ...]
    additional_tests: tuple[str, ...]
    measured_values: dict[str, Any] = field(default_factory=dict)
    technical_terms: tuple[dict[str, str], ...] = ()
    simulated: bool = False
    disclaimer: str = ""
    content_version: str = LEARNING_CONTENT_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_ids": list(self.event_ids),
            "finding_id": self.finding_id,
            "concept_ids": list(self.concept_ids),
            "lesson_ids": list(self.lesson_ids),
            "depth": self.depth,
            "title": self.title,
            "what_was_measured": self.what_was_measured,
            "measured_facts": list(self.measured_facts),
            "calculated_or_inferred": list(self.calculated_or_inferred),
            "why_it_matters": self.why_it_matters,
            "alternatives": list(self.alternatives),
            "additional_tests": list(self.additional_tests),
            "measured_values": dict(self.measured_values),
            "technical_terms": [dict(term) for term in self.technical_terms],
            "simulated": self.simulated,
            "disclaimer": self.disclaimer,
            "content_version": self.content_version,
        }
