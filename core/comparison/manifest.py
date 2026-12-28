from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from core.models.capture_point import CapturePoint, CaptureRole, intervals_overlap
from core.utils.time import utc_now
from core.utils.validation import Redactor, redact_text

MANIFEST_SCHEMA_VERSION = "1.0"
_SENSITIVE_PAIR_RE = re.compile(
    r"(?i)(token|access_token|auth|authorization|api_?key|key|secret|password|passwd|pwd|"
    r"sig|signature|session|sessionid|user|username|login|expires|policy|hdnts|hdnea|wmsauthsign)"
    r"\s*=\s*([^\s&\"';,]+)"
)


def _redact_manifest_string(value: str) -> str:
    return _SENSITIVE_PAIR_RE.sub(lambda match: f"{match.group(1)}=REDACTED", redact_text(value))


def _redact_manifest_value(value: Any) -> Any:
    if isinstance(value, str):
        return _redact_manifest_string(value)
    if isinstance(value, dict):
        return {key: _redact_manifest_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_manifest_value(item) for item in value]
    if isinstance(value, tuple):
        return [_redact_manifest_value(item) for item in value]
    return value


def _safe_capture(capture: CapturePoint) -> dict[str, Any]:
    raw = capture.to_dict()
    raw.pop("artifact_path", None)
    redactor = Redactor()
    safe = _redact_manifest_value(redactor.mapping(raw))
    if capture.artifact_path:
        safe["artifact_filename"] = Path(capture.artifact_path).name
    return safe


def _pair_warnings(captures: list[CapturePoint]) -> list[str]:
    warnings: list[str] = []
    for capture in captures:
        for warning in capture.timing_warnings():
            warnings.append(f"{capture.role.value}/{capture.capture_id}: {warning}")
    for i, a in enumerate(captures):
        for b in captures[i + 1 :]:
            overlap = intervals_overlap(a.start_time, a.end_time, b.start_time, b.end_time)
            if overlap is False:
                warnings.append(
                    f"Capture intervals for {a.capture_id} and {b.capture_id} do not overlap"
                )
            elif overlap is None:
                warnings.append(
                    f"Capture intervals for {a.capture_id} and {b.capture_id} cannot be checked because start/end metadata is incomplete"
                )
            if (
                a.clock_source.value != "unknown"
                and b.clock_source.value != "unknown"
                and a.clock_source.value != b.clock_source.value
            ):
                warnings.append(
                    f"Capture clocks differ ({a.capture_id}={a.clock_source.value}, "
                    f"{b.capture_id}={b.clock_source.value}); cross-host timestamps need alignment"
                )
    return warnings


def build_capture_manifest(
    captures: Iterable[CapturePoint],
    *,
    session_id: str | None = None,
    notes: list[str] | None = None,
) -> dict[str, Any]:
    """Build a shareable, credential-redacted capture manifest and reference request."""
    capture_list = list(captures)
    if not capture_list:
        raise ValueError("At least one capture point is required for a manifest")
    warnings = _pair_warnings(capture_list)
    has_source = any(c.role in (CaptureRole.SOURCE_REFERENCE, CaptureRole.LOCAL_FILE_REFERENCE) for c in capture_list)
    has_receiver = any(c.role in (CaptureRole.RECEIVER_PRIMARY, CaptureRole.RECEIVER_SECONDARY) for c in capture_list)
    request: dict[str, Any] | None = None
    if has_receiver and not has_source:
        receivers = [
            c for c in capture_list
            if c.role in (CaptureRole.RECEIVER_PRIMARY, CaptureRole.RECEIVER_SECONDARY)
        ]
        windows = [(c.start_time, c.end_time) for c in receivers if c.start_time is not None and c.end_time is not None]
        request = {
            "requested_role": CaptureRole.SOURCE_REFERENCE.value,
            "reason": (
                "A receiver-only capture cannot prove whether a defect originated at the source/upstream "
                "or between the capture points. An operator at the origin/encoder can supply a source-side "
                "reference capture covering the same interval."
            ),
            "requested_time_window": (
                {
                    "start_time": min(start for start, _ in windows),
                    "end_time": max(end for _, end in windows),
                }
                if windows
                else None
            ),
            "protocol": receivers[0].protocol,
            "required_metadata": [
                "role=source_reference",
                "capture start and end time with clock source",
                "source identifier (credentials may be redacted)",
                "capture method/version",
                "artifact SHA-256 and byte count",
                "capture-drop statistics where available",
                "protocol and stream metadata",
            ],
            "artifact_instructions": (
                "Export the capture file at the origin/encoder without transcoding or remuxing if possible. "
                "If packet-level alignment is required, preserve transport packet structure. Do not include credentials."
            ),
            "limitations": [
                "This application cannot automatically capture at a remote origin without an agent or supplied artifact.",
                "Remuxed or transcoded captures may be comparable only at media-timestamp level, not packet level.",
            ],
        }
    manifest = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "generated_at": utc_now(),
        "session_id": session_id or capture_list[0].session_id,
        "captures": [_safe_capture(c) for c in capture_list],
        "timing_warnings": warnings,
        "comparison_limitations": [
            "A single receiver-side capture cannot distinguish source/upstream faults from delivery-path faults.",
            "Packet identity is not assumed across remuxing, transcoding, PID changes, or timestamp restamping.",
            "Missing checks are not treated as passed.",
        ],
        "source_reference_request": request,
        "notes": [_redact_manifest_string(note) for note in (notes or [])],
    }
    return manifest


def single_vantage_guidance(captures: Iterable[CapturePoint]) -> dict[str, Any]:
    """Explain what can and cannot be concluded from receiver-only captures."""
    capture_list = list(captures)
    manifest = build_capture_manifest(capture_list)
    has_source = any(c.role in (CaptureRole.SOURCE_REFERENCE, CaptureRole.LOCAL_FILE_REFERENCE) for c in capture_list)
    options = [
        {
            "action": "second_receiver_or_path_comparison",
            "description": (
                "Capture the same stream at a second independent receiver or network path and compare "
                "the two captures after reliable alignment."
            ),
            "why": "Narrows whether a defect is specific to one delivery path, though a source-side origin still needs confirmation.",
        },
        {
            "action": "independent_decoder_comparison",
            "description": (
                "Decode the same saved capture with an independent decoder/player and compare results."
            ),
            "why": "If the capture is clean and one decoder fails while another succeeds, decoder/player compatibility is implicated.",
        },
        {
            "action": "request_source_reference_capture",
            "description": (
                "Share the capture manifest with an operator at the origin/encoder and request a source-side "
                "reference capture covering the same time interval."
            ),
            "why": "A trustworthy source-side capture is needed to distinguish source/upstream faults from path faults.",
        },
    ]
    if has_source:
        options = [option for option in options if option["action"] != "request_source_reference_capture"]
    return {
        "limitation": (
            "From receiver-side observation alone, source-vs-network certainty is not possible. "
            "The diagnosis can narrow the fault domain but cannot prove where a defect originated."
        ),
        "options": options,
        "manifest": manifest,
    }
