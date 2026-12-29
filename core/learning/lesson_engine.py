from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any

from core.learning.concept_graph import CONCEPTS, get_concept
from core.learning.curriculum import (
    LESSONS,
    MODULES,
    lesson_ids_in_order,
    lessons_for_code,
    lessons_for_concept,
)
from core.learning.interactive_lab import LABS, LabInfo
from core.learning.lesson_models import ContentBlock, LearningProgress, Lesson
from core.learning.progress import MASTERY_NOTE, next_lesson_id

PREREQUISITE_NOTE = (
    "Prerequisites are learning guidance, not locks: any lesson can be opened directly, "
    "and diagnostic features never depend on lesson completion."
)


@dataclass(frozen=True)
class LessonPrerequisiteStatus:
    lesson_id: str
    required: tuple[str, ...]
    studied: tuple[str, ...]
    missing: tuple[str, ...]
    ready: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "lesson_id": self.lesson_id,
            "required": list(self.required),
            "studied": list(self.studied),
            "missing": list(self.missing),
            "ready": self.ready,
            "note": PREREQUISITE_NOTE,
        }


@dataclass(frozen=True)
class LessonNavigation:
    lesson_id: str
    previous_lesson_id: str | None
    next_lesson_id: str | None
    prerequisites: LessonPrerequisiteStatus
    can_open: bool = True
    recommended_lesson_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "lesson_id": self.lesson_id,
            "previous_lesson_id": self.previous_lesson_id,
            "next_lesson_id": self.next_lesson_id,
            "prerequisites": self.prerequisites.to_dict(),
            "can_open": self.can_open,
            "recommended_lesson_id": self.recommended_lesson_id,
        }


def get_lesson(lesson_id: str) -> Lesson:
    try:
        return LESSONS[lesson_id]
    except KeyError:
        raise KeyError(f"Unknown lesson: {lesson_id}") from None


def get_module(module_id: str):
    try:
        return MODULES[module_id]
    except KeyError:
        raise KeyError(f"Unknown learning module: {module_id}") from None


def lesson_labs(lesson_id: str) -> list[LabInfo]:
    lesson = get_lesson(lesson_id)
    return [LABS[lab_id] for lab_id in lesson.lab_ids if lab_id in LABS]


def prerequisite_status(
    lesson_id: str,
    progress: LearningProgress | None = None,
) -> LessonPrerequisiteStatus:
    lesson = get_lesson(lesson_id)
    required = tuple(lesson.prerequisite_concepts)
    if progress is None:
        studied: tuple[str, ...] = ()
    else:
        studied = tuple(
            concept_id
            for concept_id in required
            if (state := progress.concepts.get(concept_id)) is not None and (state.seen or state.completed)
        )
    missing = tuple(concept_id for concept_id in required if concept_id not in studied)
    return LessonPrerequisiteStatus(
        lesson_id=lesson_id,
        required=required,
        studied=studied,
        missing=missing,
        ready=not missing,
    )


def lesson_navigation(lesson_id: str, progress: LearningProgress | None = None) -> LessonNavigation:
    order = lesson_ids_in_order()
    lesson = get_lesson(lesson_id)
    index = order.index(lesson_id)
    previous_id = order[index - 1] if index > 0 else None
    recommended = next_lesson_id(progress) if progress is not None else None
    return LessonNavigation(
        lesson_id=lesson_id,
        previous_lesson_id=previous_id,
        next_lesson_id=lesson.next_lesson_id,
        prerequisites=prerequisite_status(lesson_id, progress),
        can_open=True,
        recommended_lesson_id=recommended,
    )


def _searchable_text(lesson: Lesson) -> str:
    parts: list[str] = [lesson.title, lesson.summary, lesson.difficulty, lesson.module_id]
    parts.extend(lesson.objectives)
    parts.extend(lesson.concept_ids)
    parts.extend(lesson.references)
    for block in lesson.content_blocks:
        parts.extend((block.kind, block.title, block.text))
        parts.extend(block.bullets)
        for value in block.data.values():
            if isinstance(value, (list, tuple)):
                parts.extend(str(item) for item in value)
            else:
                parts.append(str(value))
    for term in lesson.glossary:
        parts.extend((term.term, term.expansion, term.definition, term.example))
    for check in lesson.knowledge_checks:
        parts.extend((check.question, check.explanation))
        parts.extend(check.options)
    return " ".join(parts).lower()


def search_lessons(
    query: str = "",
    *,
    module_id: str | None = None,
    difficulty: str | None = None,
    concept_id: str | None = None,
    code: str | None = None,
    lab_id: str | None = None,
) -> list[Lesson]:
    if difficulty is not None and difficulty not in ("beginner", "intermediate", "advanced"):
        raise ValueError("difficulty must be beginner, intermediate or advanced")
    tokens = [token for token in re.split(r"\s+", query.strip().lower()) if token]
    allowed_ids: set[str] | None = None
    if code is not None:
        allowed_ids = {lesson.lesson_id for lesson in lessons_for_code(code)}
    if concept_id is not None:
        concept_lesson_ids = {lesson.lesson_id for lesson in lessons_for_concept(concept_id)}
        allowed_ids = concept_lesson_ids if allowed_ids is None else allowed_ids & concept_lesson_ids
    results: list[Lesson] = []
    for lesson_id in lesson_ids_in_order():
        lesson = LESSONS[lesson_id]
        if module_id is not None and lesson.module_id != module_id:
            continue
        if difficulty is not None and lesson.difficulty != difficulty:
            continue
        if allowed_ids is not None and lesson.lesson_id not in allowed_ids:
            continue
        if lab_id is not None and lab_id not in lesson.lab_ids:
            continue
        if tokens:
            haystack = _searchable_text(lesson)
            if not all(token in haystack for token in tokens):
                continue
        results.append(lesson)
    return results


def _format_md_value(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(_format_md_value(item) for item in value)
    if isinstance(value, dict):
        return ", ".join(f"{key}: {_format_md_value(val)}" for key, val in value.items())
    return str(value)


def _escape_md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def _render_block_markdown(block: ContentBlock, lines: list[str]) -> None:
    lines.append(f"### {block.title}")
    lines.append("")
    if block.text:
        lines.append(block.text)
        lines.append("")
    for bullet in block.bullets:
        lines.append(f"- {bullet}")
    if block.bullets:
        lines.append("")
    for key in sorted(block.data):
        lines.append(f"- `{key}`: {_format_md_value(block.data[key])}")
    if block.data:
        lines.append("")


def lesson_outline(
    lesson_id: str,
    *,
    progress: LearningProgress | None = None,
    include_answers: bool = False,
) -> dict[str, Any]:
    lesson = get_lesson(lesson_id)
    checks: list[dict[str, Any]] = []
    for check in lesson.knowledge_checks:
        item: dict[str, Any] = {
            "check_id": check.check_id,
            "question": check.question,
            "options": list(check.options),
            "concept_ids": list(check.concept_ids),
        }
        if include_answers:
            item["answer_index"] = check.answer_index
            item["answer"] = check.options[check.answer_index]
            item["explanation"] = check.explanation
        checks.append(item)
    lesson_dict = lesson.to_dict()
    if not include_answers:
        lesson_dict["knowledge_checks"] = [
            {
                "check_id": check.check_id,
                "question": check.question,
                "options": list(check.options),
                "concept_ids": list(check.concept_ids),
            }
            for check in lesson.knowledge_checks
        ]
    return {
        "lesson": lesson_dict,
        "labs": [lab.to_dict() for lab in lesson_labs(lesson_id)],
        "checks": checks,
        "navigation": lesson_navigation(lesson_id, progress).to_dict(),
        "prerequisite_note": PREREQUISITE_NOTE,
        "mastery_note": MASTERY_NOTE,
    }


def render_lesson_markdown(
    lesson_id: str,
    *,
    progress: LearningProgress | None = None,
    include_answers: bool = False,
) -> str:
    lesson = get_lesson(lesson_id)
    nav = lesson_navigation(lesson_id, progress)
    lines: list[str] = [
        f"# {lesson.title}",
        "",
        lesson.summary,
        "",
        f"**Lesson:** `{lesson.lesson_id}`  ",
        f"**Module:** {lesson.module_id}  ",
        f"**Difficulty:** {lesson.difficulty}  ",
        f"**Content version:** {lesson.content_version}",
        "",
        "## Objectives",
        "",
    ]
    for objective in lesson.objectives:
        lines.append(f"- {objective}")
    lines.extend(["", "## Prerequisites", ""])
    if lesson.prerequisite_concepts:
        for concept_id in lesson.prerequisite_concepts:
            try:
                title = get_concept(concept_id).title
            except KeyError:
                title = "unknown concept"
            status = "studied" if concept_id in nav.prerequisites.studied else "not yet studied"
            lines.append(f"- `{concept_id}` — {title} ({status})")
    else:
        lines.append("- None. No prior streaming or networking knowledge is assumed.")
    lines.extend(["", f"*{PREREQUISITE_NOTE}*", ""])

    for block in lesson.content_blocks:
        _render_block_markdown(block, lines)

    if lesson.lab_ids:
        lines.extend(["## Guided labs", ""])
        for lab in lesson_labs(lesson_id):
            lines.append(
                f"- **{lab.title}** (`{lab.lab_id}`): {lab.description} "
                "**SIMULATED TEACHING DATA — not a live or captured measurement.**"
            )
        lines.append("")

    if lesson.glossary:
        lines.extend(["## Glossary", "", "| Term | Expansion | Definition | Example |", "| --- | --- | --- | --- |"])
        for term in lesson.glossary:
            lines.append(
                "| "
                + " | ".join(
                    _escape_md_cell(value)
                    for value in (term.term, term.expansion, term.definition, term.example)
                )
                + " |"
            )
        lines.append("")

    lines.extend(["## Knowledge checks", ""])
    for index, check in enumerate(lesson.knowledge_checks, start=1):
        lines.append(f"### Check {index}: {check.question}")
        lines.append("")
        for option_index, option in enumerate(check.options):
            letter = chr(ord("A") + option_index)
            lines.append(f"- {letter}. {option}")
        lines.append("")
        if include_answers:
            answer_letter = chr(ord("A") + check.answer_index)
            lines.append(f"**Answer:** {answer_letter}. {check.options[check.answer_index]}  ")
            lines.append(f"**Explanation:** {check.explanation}")
            lines.append("")
    if not include_answers:
        lines.extend([
            "_Answers and detailed feedback are revealed after an attempt; use `learning_info.py` with "
            "`--record` or the lesson reader to answer a check._",
            "",
        ])

    lines.extend(["## Next steps", ""])
    if nav.next_lesson_id:
        next_lesson = LESSONS.get(nav.next_lesson_id)
        title = next_lesson.title if next_lesson else nav.next_lesson_id
        lines.append(f"- Next lesson: `{nav.next_lesson_id}` — {title}")
    else:
        lines.append("- This is the end of the current curriculum path.")
    if nav.recommended_lesson_id:
        lines.append(f"- Recommended from your saved progress: `{nav.recommended_lesson_id}`")
    lines.append("")
    if lesson.references:
        lines.extend(["## References", ""])
        for reference in lesson.references:
            lines.append(f"- {reference}")
        lines.append("")
    lines.extend(["---", "", MASTERY_NOTE, ""])
    return "\n".join(lines)


def _escaped_block_html(block: ContentBlock) -> str:
    parts = [f"<section class=\"block block-{html.escape(block.kind)}\">", f"<h3>{html.escape(block.title)}</h3>"]
    if block.text:
        parts.append(f"<p>{html.escape(block.text)}</p>")
    if block.bullets:
        parts.append("<ul>" + "".join(f"<li>{html.escape(item)}</li>" for item in block.bullets) + "</ul>")
    if block.data:
        parts.append("<dl>" + "".join(
            f"<dt>{html.escape(str(key))}</dt><dd>{html.escape(_format_md_value(block.data[key]))}</dd>"
            for key in sorted(block.data)
        ) + "</dl>")
    parts.append("</section>")
    return "\n".join(parts)


def render_lesson_html(
    lesson_id: str,
    *,
    progress: LearningProgress | None = None,
    include_answers: bool = False,
) -> str:
    lesson = get_lesson(lesson_id)
    nav = lesson_navigation(lesson_id, progress)
    title = html.escape(lesson.title)
    sections: list[str] = [
        "<!doctype html>",
        "<html lang=\"en\"><head><meta charset=\"utf-8\">",
        f"<title>{title} — Stream Diagnoser Learning Mode</title>",
        "<style>body{font-family:'Inter','Segoe UI','Noto Sans','DejaVu Sans',sans-serif;max-width:920px;"
        "margin:12px auto;padding:0 10px;line-height:1.55;color:#0f172a;font-size:10.5pt}"
        "h1{font-size:20pt;line-height:1.2;margin:4px 0 8px 0}h2{font-size:13pt;margin:18px 0 6px 0}"
        "h3{font-size:11pt;margin:12px 0 4px 0;line-height:1.25}"
        "p{margin:6px 0}section.block{border-left:3px solid #cbd5e1;background:#f8fafc;padding:6px 12px;margin:12px 0}"
        ".block-plain_language{border-color:#3b82f6;background:#eff6ff}"
        ".block-formal_definition{border-color:#6366f1;background:#eef2ff}"
        ".block-worked_example{border-color:#10b981;background:#f0fdf4}"
        ".block-lab{border-color:#f59e0b;background:#fffbeb}"
        ".block-recap{border-color:#0ea5e9;background:#f0f9ff}"
        "code{background:#e2e8f0;color:#334155;padding:1px 4px}"
        "table{border-collapse:collapse;margin:8px 0;width:100%}"
        "td,th{border:1px solid #e2e8f0;padding:5px 8px;text-align:left;vertical-align:top}"
        "th{background:#f8fafc;color:#475569;font-size:9pt}"
        "li{margin:3px 0}.note{color:#64748b;font-size:9pt}"
        "dl{margin:6px 0}dt{color:#64748b;font-size:8.5pt;font-weight:600}dd{margin:0 0 4px 0}</style>",
        "</head><body>",
        f"<h1>{title}</h1>",
        f"<p>{html.escape(lesson.summary)}</p>",
        f"<p class=\"note\">Lesson <code>{html.escape(lesson.lesson_id)}</code> · Module "
        f"<code>{html.escape(lesson.module_id)}</code> · Difficulty {html.escape(lesson.difficulty)} · "
        f"Content version {html.escape(lesson.content_version)}</p>",
        "<h2>Objectives</h2><ul>" + "".join(f"<li>{html.escape(item)}</li>" for item in lesson.objectives) + "</ul>",
        "<h2>Prerequisites</h2><ul>" + "".join(
            f"<li><code>{html.escape(concept_id)}</code> — "
            f"{html.escape(CONCEPTS[concept_id].title if concept_id in CONCEPTS else 'unknown concept')} "
            f"({'studied' if concept_id in nav.prerequisites.studied else 'not yet studied'})</li>"
            for concept_id in lesson.prerequisite_concepts
        ) + "</ul>" if lesson.prerequisite_concepts else "<h2>Prerequisites</h2><p>None.</p>",
        f"<p class=\"note\">{html.escape(PREREQUISITE_NOTE)}</p>",
    ]
    sections.extend(_escaped_block_html(block) for block in lesson.content_blocks)
    if lesson.lab_ids:
        sections.append("<h2>Guided labs</h2><ul>")
        for lab in lesson_labs(lesson_id):
            sections.append(
                f"<li><strong>{html.escape(lab.title)}</strong> (<code>{html.escape(lab.lab_id)}</code>): "
                f"{html.escape(lab.description)} <strong>SIMULATED TEACHING DATA — not a live measurement.</strong></li>"
            )
        sections.append("</ul>")
    if lesson.glossary:
        sections.append("<h2>Glossary</h2><table><thead><tr><th>Term</th><th>Expansion</th><th>Definition</th><th>Example</th></tr></thead><tbody>")
        for term in lesson.glossary:
            sections.append(
                "<tr>" + "".join(f"<td>{html.escape(value)}</td>" for value in (term.term, term.expansion, term.definition, term.example)) + "</tr>"
            )
        sections.append("</tbody></table>")
    sections.append("<h2>Knowledge checks</h2>")
    for index, check in enumerate(lesson.knowledge_checks, start=1):
        sections.append(f"<h3>Check {index}: {html.escape(check.question)}</h3><ol type=\"A\">")
        sections.extend(f"<li>{html.escape(option)}</li>" for option in check.options)
        sections.append("</ol>")
        if include_answers:
            sections.append(
                f"<p><strong>Answer:</strong> {html.escape(chr(ord('A') + check.answer_index))}. "
                f"{html.escape(check.options[check.answer_index])}<br>"
                f"<strong>Explanation:</strong> {html.escape(check.explanation)}</p>"
            )
    if not include_answers:
        sections.append("<p class=\"note\">Answers and explanations appear after an attempt.</p>")
    if nav.next_lesson_id:
        next_lesson = LESSONS.get(nav.next_lesson_id)
        sections.append(
            f"<p>Next lesson: <code>{html.escape(nav.next_lesson_id)}</code>"
            + (f" — {html.escape(next_lesson.title)}" if next_lesson else "")
            + "</p>"
        )
    if lesson.references:
        sections.append("<h2>References</h2><ul>" + "".join(f"<li>{html.escape(item)}</li>" for item in lesson.references) + "</ul>")
    sections.append(f"<hr><p class=\"note\">{html.escape(MASTERY_NOTE)}</p></body></html>")
    return "\n".join(sections)
