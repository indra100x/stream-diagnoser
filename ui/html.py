from __future__ import annotations

import html
from collections.abc import Iterable

_TONES = {
    "good": ("#dcfce7", "#166534"),
    "warn": ("#fef3c7", "#92400e"),
    "bad": ("#fee2e2", "#991b1b"),
    "info": ("#dbeafe", "#1e40af"),
    "neutral": ("#e2e8f0", "#334155"),
}

STYLE = """
body { font-family: "Inter", "Segoe UI", "Noto Sans", "DejaVu Sans"; color: #0f172a; font-size: 10pt; line-height: 1.5; margin: 6px; }
h1 { font-size: 19pt; font-weight: 700; color: #0f172a; margin: 2px 0 6px 0; }
h2 { font-size: 12.5pt; font-weight: 600; color: #0f172a; margin: 16px 0 6px 0; }
h3 { font-size: 10.5pt; font-weight: 600; color: #1e293b; margin: 12px 0 4px 0; }
p { margin: 6px 0; }
.muted { color: #64748b; }
.small { font-size: 8.5pt; }
.eyebrow { color: #2563eb; font-size: 8pt; font-weight: 700; }
code { background-color: #f1f5f9; color: #334155; padding: 1px 4px; }
pre { background-color: #0f172a; color: #e2e8f0; padding: 10px; white-space: pre-wrap; }
table { border-collapse: collapse; margin: 6px 0; width: 100%; }
th { text-align: left; background-color: #f8fafc; color: #475569; font-size: 8.5pt; padding: 6px 8px; border-bottom: 1px solid #e2e8f0; }
td { padding: 6px 8px; border-bottom: 1px solid #f1f5f9; vertical-align: top; }
ul { margin: 4px 0 8px 18px; }
li { margin: 3px 0; }
.callout { background-color: #f8fafc; padding: 10px 12px; border-left: 3px solid #2563eb; }
.caution { background-color: #fffbeb; padding: 10px 12px; border-left: 3px solid #f59e0b; }
.success { background-color: #f0fdf4; padding: 10px 12px; border-left: 3px solid #10b981; }
.error { background-color: #fef2f2; padding: 10px 12px; border-left: 3px solid #ef4444; }
"""


def esc(value: object) -> str:
    return html.escape("" if value is None else str(value))


def styled_html(body: str) -> str:
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        f"<style>{STYLE}</style></head><body>{body}</body></html>"
    )


def badge(text: object, tone: str = "neutral") -> str:
    background, foreground = _TONES.get(tone, _TONES["neutral"])
    return (
        f"<span style=\"background-color:{background};color:{foreground};"
        f"font-size:8.5pt;font-weight:600\">&nbsp;{esc(text)}&nbsp;</span>"
    )


def kv_table(rows: Iterable[tuple[object, object]]) -> str:
    cells = "".join(
        f"<tr><th style=\"width:34%\">{esc(key)}</th><td>{esc(value)}</td></tr>"
        for key, value in rows
    )
    return f"<table>{cells}</table>"


def bullet_list(items: Iterable[object], *, empty: str = "None recorded.") -> str:
    values = [esc(item) for item in items]
    if not values:
        return f"<p class=\"muted\">{esc(empty)}</p>"
    return "<ul>" + "".join(f"<li>{value}</li>" for value in values) + "</ul>"


def empty_state(title: str, detail: str) -> str:
    return (
        f"<h2>{esc(title)}</h2>"
        f"<p class=\"muted\">{esc(detail)}</p>"
    )
