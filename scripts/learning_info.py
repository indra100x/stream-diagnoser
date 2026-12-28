#!/usr/bin/env python3
"""Offline Learning Mode CLI: lessons, labs, evidence explanations, and progress."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.learning.concept_graph import CONCEPTS  # noqa: E402
from core.learning.curriculum import LESSONS, MODULES, lesson_ids_in_order  # noqa: E402
from core.learning.explanation import explain_code, explain_event, explain_finding  # noqa: E402
from core.learning.interactive_lab import (  # noqa: E402
    LABS,
    SIMULATION_LABEL,
    available_labs,
    run_lab,
)
from core.learning.lesson_engine import (  # noqa: E402
    render_lesson_html,
    render_lesson_markdown,
)
from core.learning.progress import (  # noqa: E402
    MASTERY_NOTE,
    LearningProgressService,
    ProgressError,
    ProgressStore,
    progress_summary,
)
from core.models.codes import all_codes  # noqa: E402
from core.models.diagnostic_event import DiagnosticEvent  # noqa: E402
from core.models.finding import Finding  # noqa: E402


def _load_json_arg(value: str, name: str) -> dict[str, Any]:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{name} must be valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{name} must be a JSON object")
    return parsed


def _load_progress(path: str | None):
    try:
        return ProgressStore(path).load()
    except ProgressError as exc:
        raise ValueError(str(exc)) from exc


def _render_explanation(explanation) -> str:
    lines = [
        f"# {explanation.title}",
        "",
        f"Depth: {explanation.depth} | Concepts: {', '.join(explanation.concept_ids) or 'none'}",
        f"Lessons: {', '.join(explanation.lesson_ids) or 'none'}",
    ]
    if explanation.finding_id:
        lines.append(f"Finding ID: {explanation.finding_id}")
    if explanation.event_ids:
        lines.append("Event IDs: " + ", ".join(explanation.event_ids))
    if explanation.simulated:
        lines.append(f"\n**{explanation.disclaimer or SIMULATION_LABEL}**")
    lines.extend(["", f"**What was measured:** {explanation.what_was_measured}"])
    lines.extend(["", "## Measured facts", ""])
    lines.extend(f"- {fact}" for fact in explanation.measured_facts)
    lines.extend(["", "## Calculated or inferred", ""])
    lines.extend(f"- {item}" for item in explanation.calculated_or_inferred)
    lines.extend(["", f"**Why it matters:** {explanation.why_it_matters}", "", "## Alternatives still possible", ""])
    lines.extend(f"- {item}" for item in explanation.alternatives)
    lines.extend(["", "## Additional tests to distinguish explanations", ""])
    lines.extend(f"- {item}" for item in explanation.additional_tests)
    if explanation.technical_terms:
        lines.extend(["", "## Technical terms", ""])
        for term in explanation.technical_terms:
            expansion = f" — {term['expansion']}" if term.get("expansion") else ""
            lines.append(f"- **{term['term']}**{expansion}: {term['definition']}")
    if explanation.measured_values:
        lines.extend(["", "## Measured values (structured)", "", "```json", json.dumps(explanation.measured_values, indent=2, sort_keys=True), "```"])
    if explanation.disclaimer and not explanation.simulated:
        lines.extend(["", explanation.disclaimer])
    return "\n".join(lines)


def _load_report(path: str) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read report {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("Report must be a JSON object")
    return data


def _report_events(report: dict[str, Any]) -> list[DiagnosticEvent]:
    raw = list(report.get("observations") or []) + list(report.get("event_hypotheses") or [])
    events: list[DiagnosticEvent] = []
    for item in raw:
        if item.get("session_id"):
            events.append(DiagnosticEvent.from_dict(item))
    return events


def _report_findings(report: dict[str, Any]) -> list[Finding]:
    return [Finding.from_dict(item) for item in (report.get("findings") or []) if item.get("session_id")]


def _print_list(as_json: bool) -> None:
    if as_json:
        payload = {
            "content_version": next(iter(LESSONS.values())).content_version,
            "module_count": len(MODULES),
            "lesson_count": len(LESSONS),
            "concept_count": len(CONCEPTS),
            "lab_count": len(LABS),
            "modules": [MODULES[module_id].to_dict() for module_id in sorted(MODULES, key=lambda m: MODULES[m].order)],
            "lessons": [
                {
                    "lesson_id": LESSONS[lesson_id].lesson_id,
                    "module_id": LESSONS[lesson_id].module_id,
                    "title": LESSONS[lesson_id].title,
                    "summary": LESSONS[lesson_id].summary,
                    "difficulty": LESSONS[lesson_id].difficulty,
                    "prerequisite_concepts": list(LESSONS[lesson_id].prerequisite_concepts),
                    "concept_ids": list(LESSONS[lesson_id].concept_ids),
                    "lab_ids": list(LESSONS[lesson_id].lab_ids),
                }
                for lesson_id in lesson_ids_in_order()
            ],
        }
        print(json.dumps(payload, indent=2, sort_keys=False))
        return
    print(f"Stream Diagnoser learning path ({len(LESSONS)} lessons, {len(CONCEPTS)} concepts, {len(LABS)} offline labs)\n")
    for module in sorted(MODULES.values(), key=lambda item: item.order):
        print(f"{module.order}. {module.title} ({module.module_id}, {module.difficulty})")
        print(f"   {module.description}")
        for lesson_id in module.lesson_ids:
            lesson = LESSONS[lesson_id]
            prereq = ", ".join(lesson.prerequisite_concepts) or "none"
            print(f"   - {lesson.lesson_id}: {lesson.title} [prereqs: {prereq}]")
        print()
    print("Run: python scripts/learning_info.py --lesson <lesson_id>")
    print("Run: python scripts/learning_info.py --lab <lab_id>")
    print("Labs are simulated teaching data, not live measurements.")
    print("Prerequisites are guidance, not locks; diagnostics never depend on lesson completion.")


def _print_labs(as_json: bool) -> None:
    labs = [lab.to_dict() for lab in available_labs()]
    if as_json:
        print(json.dumps({"labs": labs, "simulated": True, "label": SIMULATION_LABEL}, indent=2))
        return
    print("Offline labs (all simulated)\n")
    for lab in available_labs():
        print(f"- {lab.lab_id}: {lab.title}")
        print(f"  {lab.description}")
        print(f"  Concepts: {', '.join(lab.concept_ids)}")
    print(f"\n{SIMULATION_LABEL}")


def _run_lab_cli(lab_id: str, params_json: str | None, as_json: bool) -> None:
    params = _load_json_arg(params_json, "--params") if params_json else None
    result = run_lab(lab_id, params)
    if as_json:
        print(json.dumps(result.to_dict(), indent=2, sort_keys=False))
        return
    print(f"{result.title} ({result.lab_id})")
    print(f"**{result.label}**\n")
    print(f"Setup: {result.setup}")
    print(f"Expected: {result.expected}")
    print(f"Observed: {result.actual}")
    print(f"Lab check passed: {result.passed}")
    print("Limitations:")
    for item in result.limitations:
        print(f"- {item}")
    print("\nMeasurements: " + json.dumps(result.measurements, indent=2, sort_keys=True))


def _progress_human(progress) -> str:
    summary = progress_summary(progress)
    lines = [
        f"Learning progress: {summary['lessons_completed']}/{summary['lessons_total']} lessons, "
        f"{summary['concepts_completed']}/{summary['concepts_total']} concepts, "
        f"{summary['attempts_correct']}/{summary['attempts_total']} correct checks.",
        f"Next recommended lesson: {summary['next_lesson_id'] or 'none (path complete)'}",
        f"Content version: {summary['content_version']} | schema: {summary['progress_schema_version']}",
    ]
    if summary["review_recommendations"]:
        lines.append("Review recommendations:")
        for rec in summary["review_recommendations"]:
            lines.append(f"- {rec['concept_id']} — {rec['title']}: {rec['reason']}")
    else:
        lines.append("Review recommendations: none due.")
    lines.append(f"Note: {MASTERY_NOTE}")
    return "\n".join(lines)


def _handle_progress(args: argparse.Namespace) -> bool:
    actions = bool(args.reset_progress or args.start or args.complete or args.record or args.progress)
    if not actions:
        return False
    try:
        if args.reset_progress:
            progress = ProgressStore(args.progress_path).reset()
        else:
            service = LearningProgressService(args.progress_path)
            progress = service.progress
            for lesson_id in args.start or []:
                service.start_lesson(lesson_id)
            for record in args.record or []:
                try:
                    lesson_id, check_id, response_text = record.rsplit(":", 2)
                    response_index = int(response_text)
                except ValueError:
                    raise ValueError("--record expects LESSON_ID:CHECK_ID:RESPONSE_INDEX") from None
                attempt = service.record_attempt(lesson_id, check_id, response_index)
                if not args.json:
                    verdict = "correct" if attempt.correct else "incorrect"
                    print(f"{lesson_id}/{check_id}: {verdict} (attempt {attempt.attempt_number})")
                    print(f"Feedback: {attempt.explanation_shown}\n")
            for lesson_id in args.complete or []:
                ok = service.complete_lesson(lesson_id, require_checks=args.require_checks)
                if not args.json:
                    print(f"Complete {lesson_id}: {'ok' if ok else 'not completed (require-checks unmet)'}")
            progress = service.progress
    except (KeyError, ValueError, ProgressError, OSError) as exc:
        raise ValueError(str(exc)) from exc

    if args.json:
        if args.reset_progress and not (args.start or args.record or args.complete or args.progress):
            payload = {"reset": True, "summary": progress_summary(progress)}
        else:
            payload = {
                "reset": bool(args.reset_progress),
                "summary": progress_summary(progress),
                "progress": progress.to_dict(),
                "note": MASTERY_NOTE,
            }
        print(json.dumps(payload, indent=2, sort_keys=False))
    else:
        print(_progress_human(progress))
    return True


def _lesson_cli(args: argparse.Namespace) -> None:
    if args.lesson not in LESSONS:
        raise KeyError(f"Unknown lesson: {args.lesson}")
    progress = _load_progress(args.progress_path) if args.progress_path else None
    if args.html:
        print(render_lesson_html(args.lesson, progress=progress, include_answers=args.answers))
        return
    if args.json:
        from core.learning.lesson_engine import lesson_outline

        print(json.dumps(lesson_outline(args.lesson, progress=progress, include_answers=args.answers), indent=2, sort_keys=False))
        return
    print(render_lesson_markdown(args.lesson, progress=progress, include_answers=args.answers))


def _explain_cli(args: argparse.Namespace) -> bool:
    if args.explain:
        if args.explain not in {code.value for code in all_codes()}:
            raise KeyError(f"Unknown diagnostic code: {args.explain}")
        values = _load_json_arg(args.values, "--values") if args.values else None
        explanation = explain_code(args.explain, depth=args.depth, measured_values=values)
        print(json.dumps(explanation.to_dict(), indent=2) if args.json else _render_explanation(explanation))
        return True
    if args.explain_event or args.explain_finding:
        if not args.report:
            raise ValueError("--explain-event/--explain-finding requires --report PATH")
        report = _load_report(args.report)
        events = _report_events(report)
        if args.explain_event:
            matches = [event for event in events if event.event_id == args.explain_event]
            if not matches:
                raise KeyError(f"Event ID not found in report: {args.explain_event}")
            explanation = explain_event(matches[0], depth=args.depth)
        else:
            findings = _report_findings(report)
            matches = [finding for finding in findings if finding.finding_id == args.explain_finding]
            if not matches:
                raise KeyError(f"Finding ID not found in report: {args.explain_finding}")
            explanation = explain_finding(matches[0], events, depth=args.depth)
        print(json.dumps(explanation.to_dict(), indent=2) if args.json else _render_explanation(explanation))
        return True
    return False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stream Diagnoser offline Learning Mode CLI")
    parser.add_argument("--list", action="store_true", help="List modules and lessons")
    parser.add_argument("--labs", action="store_true", help="List synthetic offline labs")
    parser.add_argument("--lesson", metavar="LESSON_ID", help="Render a lesson")
    parser.add_argument("--answers", action="store_true", help="Include knowledge-check answers (after an attempt)")
    parser.add_argument("--html", action="store_true", help="Render lesson as self-contained HTML")
    parser.add_argument("--lab", metavar="LAB_ID", help="Run an offline simulated lab")
    parser.add_argument("--params", metavar="JSON", help="JSON object of lab parameters")
    parser.add_argument("--explain", metavar="CODE", help="Explain a diagnostic code")
    parser.add_argument("--explain-event", metavar="EVENT_ID", help="Explain an event from --report")
    parser.add_argument("--explain-finding", metavar="FINDING_ID", help="Explain a finding from --report")
    parser.add_argument("--report", metavar="PATH", help="JSON report containing events/findings")
    parser.add_argument("--values", metavar="JSON", help="Measured values JSON for --explain")
    parser.add_argument("--depth", choices=("beginner", "technical", "deep_dive"), default="beginner")
    parser.add_argument("--progress", action="store_true", help="Show saved learning progress")
    parser.add_argument("--progress-path", metavar="PATH", help="Path to local learning progress JSON")
    parser.add_argument("--start", action="append", metavar="LESSON_ID", help="Mark a lesson started")
    parser.add_argument("--complete", action="append", metavar="LESSON_ID", help="Mark a lesson complete")
    parser.add_argument("--require-checks", action="store_true", help="Require passed checks for --complete")
    parser.add_argument("--record", action="append", metavar="LESSON:CHECK:INDEX", help="Record a knowledge-check response")
    parser.add_argument("--reset-progress", action="store_true", help="Delete saved learning progress")
    parser.add_argument("--json", action="store_true", help="Emit JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        handled = False
        if args.list:
            _print_list(args.json)
            handled = True
        if args.labs:
            _print_labs(args.json)
            handled = True
        if args.lesson:
            if args.html and args.json:
                raise ValueError("--html and --json cannot be combined for --lesson")
            _lesson_cli(args)
            handled = True
        if args.lab:
            if args.lab not in LABS:
                raise KeyError(f"Unknown lab: {args.lab}")
            _run_lab_cli(args.lab, args.params, args.json)
            handled = True
        if _explain_cli(args):
            handled = True
        if _handle_progress(args):
            handled = True
        if handled:
            return 0
        if args.progress:
            return 0
        parser.print_help()
        return 0
    except KeyError as exc:
        print(f"Error: {exc.args[0] if exc.args else exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
