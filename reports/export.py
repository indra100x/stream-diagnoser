from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from core.models.session import AnalysisSession
from core.utils.time import utc_now
from core.utils.validation import Redactor

REPORT_SCHEMA_VERSION = "1.0"
REPORT_GENERATOR = "stream-diagnoser"


def _json_default(value: Any) -> Any:
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return str(value)


def build_report(
    session: AnalysisSession,
    *,
    redactor: Redactor | None = None,
) -> dict[str, Any]:
    """Build a credential-redacted, reproducible JSON report for a session."""
    redactor = redactor or Redactor()
    session_data = redactor.mapping(session.to_dict())
    events = session.events
    findings = session.findings
    observations = [event for event in events if event.nature.value == "observation"]
    hypotheses = [event for event in events if event.nature.value == "hypothesis"]
    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_type": "stream_diagnoser.session",
        "generator": REPORT_GENERATOR,
        "generated_at": utc_now(),
        "tool_version": session.tool_version,
        "redaction_applied": True,
        "summary": {
            "session_id": session.session_id,
            "state": session.state.value,
            "mode": session.mode.value,
            "observation_count": len(observations),
            "event_hypothesis_count": len(hypotheses),
            "finding_count": len(findings),
            "checks_completed": len(session.checks_completed),
            "checks_not_analyzed": len(session.checks_not_analyzed),
            "health_score": session.health_report.overall_score if session.health_report else None,
            "health_band": session.health_report.band.value if session.health_report else None,
            "health_provisional": session.health_report.provisional if session.health_report else None,
            "coverage": session.health_report.coverage if session.health_report else None,
            "note": (
                "Raw observations are facts/measurements; findings are hypotheses that cite observation IDs. "
                "A missing check is not a passed check."
            ),
        },
        "observations": [redactor.mapping(event.to_dict()) for event in observations],
        "event_hypotheses": [redactor.mapping(event.to_dict()) for event in hypotheses],
        "findings": [redactor.mapping(finding.to_dict()) for finding in findings],
        "limitations": [
            "A single receiver-side capture cannot prove whether a defect originated at the source/upstream or on the delivery path.",
            "Scores are transparent product heuristics, not broadcast-standard compliance verdicts.",
            "Not-analyzed checks reduce coverage and are not counted as passed.",
        ],
        "session": session_data,
    }
    return report


def report_to_json(report: dict[str, Any], *, indent: int = 2) -> str:
    return json.dumps(report, indent=indent, sort_keys=False, default=_json_default)


def export_report_json(
    session: AnalysisSession,
    output_path: str | Path | None = None,
    *,
    redactor: Redactor | None = None,
    indent: int = 2,
) -> str:
    report = build_report(session, redactor=redactor)
    payload = report_to_json(report, indent=indent)
    if output_path is not None:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(target)
    return payload


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _score_text(report: dict[str, Any]) -> str:
    summary = report["summary"]
    score = summary.get("health_score")
    if score is None:
        return "Unknown (not enough checks completed)"
    suffix = " (provisional)" if summary.get("health_provisional") else ""
    band = summary.get("health_band") or "unknown"
    return f"{score:.1f} / 100 — {band}{suffix}"


def _render_finding(finding: dict[str, Any]) -> str:
    supporting_events = finding.get("supporting_event_ids") or []
    contradicting_events = finding.get("contradicting_event_ids") or []
    evidence_items = "".join(
        f"<li>{_e(item)}</li>" for item in finding.get("supporting_evidence", [])
    )
    contradicting_items = "".join(
        f"<li>{_e(item)}</li>" for item in finding.get("contradicting_evidence", [])
    )
    missing_items = "".join(
        f"<li>{_e(item)}</li>" for item in finding.get("missing_evidence", [])
    )
    concept_items = "".join(
        f"<li><code>{_e(item)}</code></li>" for item in finding.get("related_concepts", [])
    )
    next_test = finding.get("suggested_next_test")
    return f"""
    <article class="card hypothesis">
      <h3>{_e(finding.get('hypothesis_code'))}</h3>
      <p class="hypothesis-text">{_e(finding.get('hypothesis'))}</p>
      <dl>
        <dt>Confidence</dt><dd>{_e(finding.get('confidence_band'))} ({float(finding.get('confidence', 0.0)) * 100:.0f}%)</dd>
        <dt>Fault domain</dt><dd>{_e(finding.get('fault_domain'))}</dd>
        <dt>Alignment quality</dt><dd>{_e(finding.get('alignment_quality'))}</dd>
        <dt>Detector</dt><dd>{_e(finding.get('detector'))} {_e(finding.get('detector_version'))}</dd>
      </dl>
      <h4>Supporting evidence</h4>
      {f'<ul>{evidence_items}</ul>' if evidence_items else '<p>See linked observation IDs.</p>'}
      <p class="ids">Supporting observation IDs: {_e(', '.join(supporting_events))}</p>
      {f'<p class="ids">Contradicting observation IDs: {_e(", ".join(contradicting_events))}</p>' if contradicting_events else ''}
      {f'<h4>Contradicting evidence</h4><ul>{contradicting_items}</ul>' if contradicting_items else ''}
      <h4>What is still missing</h4>
      {f'<ul>{missing_items}</ul>' if missing_items else '<p>No missing evidence was recorded.</p>'}
      <h4>Suggested next test</h4>
      <p>{_e(next_test) if next_test else 'No next test was suggested.'}</p>
      {f'<h4>Related learning concepts</h4><ul>{concept_items}</ul>' if concept_items else ''}
    </article>
    """


def _render_observation(event: dict[str, Any]) -> str:
    return f"""
    <tr>
      <td><code>{_e(event.get('code'))}</code></td>
      <td>{_e(event.get('severity'))}</td>
      <td>{_e(event.get('category'))}</td>
      <td>{_e(event.get('description'))}</td>
      <td>{_e(event.get('pid'))}</td>
      <td>{_e(event.get('start_time'))} – {_e(event.get('end_time'))}</td>
      <td><code>{_e(event.get('event_id'))}</code></td>
    </tr>
    """


def _render_health(health: dict[str, Any] | None) -> str:
    if not health:
        return "<p>No health report was computed.</p>"
    categories = []
    for name, category in (health.get("category_scores") or {}).items():
        score = category.get("score")
        score_text = "not scored" if score is None else f"{score:.1f}"
        deductions = "".join(
            f"<li><code>{_e(d.get('code'))}</code> −{float(d.get('points', 0)):.1f}: {_e(d.get('reason'))}</li>"
            for d in category.get("deductions", [])
        )
        not_analyzed = "".join(
            f"<li><code>{_e(check)}</code></li>" for check in category.get("not_analyzed_checks", [])
        )
        categories.append(
            f"""
            <div class="card">
              <h3>{_e(name)}: {_e(score_text)}</h3>
              <p>Coverage: {float(category.get('coverage', 0.0)) * 100:.0f}%</p>
              {f'<h4>Deductions</h4><ul>{deductions}</ul>' if deductions else '<p>No deductions in this category.</p>'}
              {f'<h4>Not analyzed</h4><ul>{not_analyzed}</ul>' if not_analyzed else ''}
            </div>
            """
        )
    notes = "".join(f"<li>{_e(note)}</li>" for note in health.get("notes", []))
    return f"""
      <p class="score">{_e(_score_text({'summary': {'health_score': health.get('overall_score'), 'health_band': health.get('band'), 'health_provisional': health.get('provisional')}}))}</p>
      <p>Coverage: {float(health.get('coverage', 0.0)) * 100:.0f}% · Provisional: {_e(health.get('provisional'))}</p>
      {f'<h3>Scoring notes</h3><ul>{notes}</ul>' if notes else ''}
      <div class="grid">{''.join(categories)}</div>
    """


def render_report_html(report: dict[str, Any]) -> str:
    """Render a self-contained offline HTML report with no external assets."""
    summary = report.get("summary", {})
    embedded = json.dumps(report, default=_json_default).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    observations_rows = "".join(_render_observation(event) for event in report.get("observations", []))
    findings_html = "".join(_render_finding(finding) for finding in report.get("findings", []))
    session = report.get("session", {})
    stream = session.get("stream", {})
    checks_completed = "".join(f"<li><code>{_e(c)}</code></li>" for c in session.get("checks_completed", []))
    checks_missing = "".join(
        f"<li><code>{_e(k)}</code>: {_e(v)}</li>"
        for k, v in (session.get("checks_not_analyzed") or {}).items()
    )
    capture_rows = "".join(
        f"<tr><td>{_e(cp.get('capture_id'))}</td><td>{_e(cp.get('role'))}</td>"
        f"<td>{_e(cp.get('host_label'))}</td><td>{_e(cp.get('protocol'))}</td>"
        f"<td><code>{_e(cp.get('source_identifier'))}</code></td>"
        f"<td><code>{_e(cp.get('artifact_sha256'))}</code></td></tr>"
        for cp in session.get("capture_points", [])
    )
    limitations = "".join(f"<li>{_e(item)}</li>" for item in report.get("limitations", []))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Stream Diagnoser report — {_e(summary.get('session_id'))}</title>
<style>
  :root {{ color-scheme: dark; --bg: #10141c; --panel: #171d29; --text: #e7edf7; --muted: #a9b6cd; --line: #2a3447; --accent: #75b7ff; --warn: #ffc66d; }}
  body {{ margin: 0; background: var(--bg); color: var(--text); font: 15px/1.55 system-ui, -apple-system, Segoe UI, sans-serif; }}
  main {{ max-width: 1180px; margin: 0 auto; padding: 28px; }}
  h1, h2, h3, h4 {{ line-height: 1.25; }}
  h1 {{ margin-top: 0; }}
  h2 {{ margin-top: 32px; border-bottom: 1px solid var(--line); padding-bottom: 8px; }}
  code {{ color: #c7e3ff; }}
  .meta, .ids, .muted {{ color: var(--muted); }}
  .score {{ font-size: 1.6rem; font-weight: 700; color: var(--accent); }}
  .card {{ background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 16px 18px; margin: 12px 0; }}
  .hypothesis {{ border-left: 4px solid var(--warn); }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }}
  table {{ width: 100%; border-collapse: collapse; background: var(--panel); font-size: 0.93rem; }}
  th, td {{ border: 1px solid var(--line); padding: 8px; text-align: left; vertical-align: top; }}
  th {{ color: var(--muted); }}
  dl {{ display: grid; grid-template-columns: max-content 1fr; gap: 4px 12px; }}
  dt {{ color: var(--muted); }}
  details {{ margin-top: 10px; }}
  .table-wrap {{ overflow-x: auto; }}
</style>
</head>
<body>
<main>
  <h1>Stream Diagnoser session report</h1>
  <p class="meta">Session <code>{_e(summary.get('session_id'))}</code> · State: {_e(summary.get('state'))} · Mode: {_e(summary.get('mode'))} · Generated: {_e(report.get('generated_at'))}</p>
  <p class="meta">Source shown (credentials redacted): <code>{_e(stream.get('source'))}</code></p>
  <h2>Summary</h2>
  <p class="score">{_e(_score_text(report))}</p>
  <p>Coverage: {(f"{float(summary.get('coverage', 0.0)) * 100:.0f}%" if summary.get('coverage') is not None else 'unknown')}</p>
  <ul>
    <li>Raw observations: {_e(summary.get('observation_count'))}</li>
    <li>Hypothesis-type events: {_e(summary.get('event_hypothesis_count'))}</li>
    <li>Findings/hypotheses: {_e(summary.get('finding_count'))}</li>
    <li>Completed checks: {_e(summary.get('checks_completed'))} · Not analyzed: {_e(summary.get('checks_not_analyzed'))}</li>
  </ul>
  <p class="muted">{_e(summary.get('note'))}</p>

  <h2>Health score details</h2>
  {_render_health(session.get('health_report'))}

  <h2>Hypotheses (findings)</h2>
  {findings_html or '<p>No root-cause or comparison finding was produced. This does not prove the stream is fault-free.</p>'}

  <h2>Raw observations</h2>
  <details open>
    <summary>Show {len(report.get('observations', []))} observation(s)</summary>
    <div class="table-wrap">
    <table>
      <thead><tr><th>Code</th><th>Severity</th><th>Category</th><th>Description</th><th>PID</th><th>Time (s)</th><th>Event ID</th></tr></thead>
      <tbody>{observations_rows or '<tr><td colspan="7">No observations recorded.</td></tr>'}</tbody>
    </table>
    </div>
  </details>

  <h2>Capture points</h2>
  <div class="table-wrap">
  <table>
    <thead><tr><th>Capture ID</th><th>Role</th><th>Host</th><th>Protocol</th><th>Source (redacted)</th><th>Artifact SHA-256</th></tr></thead>
    <tbody>{capture_rows or '<tr><td colspan="6">No capture points recorded.</td></tr>'}</tbody>
  </table>
  </div>

  <h2>Checks and limitations</h2>
  <div class="grid">
    <div class="card"><h3>Completed checks</h3>{f'<ul>{checks_completed}</ul>' if checks_completed else '<p>None.</p>'}</div>
    <div class="card"><h3>Not analyzed (not passed)</h3>{f'<ul>{checks_missing}</ul>' if checks_missing else '<p>None.</p>'}</div>
  </div>
  <h3>Report limitations</h3>
  <ul>{limitations}</ul>

  <details>
    <summary>Embedded machine-readable report JSON</summary>
    <script id="report-data" type="application/json">{embedded}</script>
    <pre>{_e(json.dumps(report, indent=2, default=_json_default))}</pre>
  </details>
  <p class="muted">Generated offline by Stream Diagnoser {_e(report.get('tool_version'))}. No external scripts or assets are loaded.</p>
</main>
</body>
</html>
"""


def export_report_html(
    session: AnalysisSession,
    output_path: str | Path | None = None,
    *,
    redactor: Redactor | None = None,
    report: dict[str, Any] | None = None,
) -> str:
    data = report if report is not None else build_report(session, redactor=redactor)
    payload = render_report_html(data)
    if output_path is not None:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(target)
    return payload


def export_session_reports(
    session: AnalysisSession,
    *,
    json_path: str | Path | None = None,
    html_path: str | Path | None = None,
    redactor: Redactor | None = None,
) -> dict[str, str]:
    report = build_report(session, redactor=redactor)
    outputs: dict[str, str] = {}
    if json_path is not None:
        outputs["json"] = export_report_json(session, json_path, redactor=redactor)
    if html_path is not None:
        outputs["html"] = export_report_html(session, html_path, redactor=redactor, report=report)
    return outputs
