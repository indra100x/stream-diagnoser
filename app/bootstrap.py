from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from core.engine import EventBus, Orchestrator, SessionManager
from core.engine.defaults import default_modules
from core.models.capture_point import CapturePoint, CaptureRole
from core.models.session import AnalysisSession
from core.protocols.registry import create_default_registry
from core.utils.validation import ValidationError, redact_url, validate_source

APP_NAME = "stream-diagnoser"
MEDIA_MODULE_NAMES = {"media.probe", "media.audio", "media.video", "media.bitrate"}


def default_data_dir() -> Path:
    override = os.environ.get("STREAM_DIAGNOSER_HOME")
    if override:
        return Path(override).expanduser()
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / APP_NAME
    return Path.home() / ".local" / "share" / APP_NAME


def default_database_path() -> Path:
    return default_data_dir() / "history.sqlite3"


def default_settings_path() -> Path:
    return default_data_dir() / "settings.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def build_orchestrator(
    manager: SessionManager,
    bus: EventBus,
    *,
    media_enabled: bool = True,
) -> Orchestrator:
    orchestrator = Orchestrator(manager, bus)
    for adapter in create_default_registry().adapters:
        orchestrator.register_adapter(adapter)
    for module in default_modules():
        if not media_enabled and module.name in MEDIA_MODULE_NAMES:
            continue
        orchestrator.register_module(module)
    return orchestrator


def classify_source(raw: str, *, allow_local: bool = False) -> tuple[str, dict[str, Any]]:
    """Validate user input and return (redacted source, creation options)."""
    text = raw.strip()
    if not text:
        raise ValidationError("Source must not be empty")
    parts = urlsplit(text)
    scheme = parts.scheme.lower()
    is_file_uri = scheme == "file"
    is_url = bool(scheme) and not is_file_uri and len(scheme) > 1
    if is_url:
        validated = redact_url(validate_source(text, allow_local=allow_local))
        display = parts.hostname or ""
        if parts.port:
            display = f"{display}:{parts.port}"
        return validated, {
            "mode": "live",
            "protocol": scheme,
            "scheme": scheme,
            "is_local": False,
            "display_name": display or None,
            "artifact_path": None,
            "capture_method": "gui_acquisition",
        }
    path_text = unquote(parts.path) if is_file_uri else text
    path = Path(path_text).expanduser()
    if not path.exists():
        raise ValidationError(f"Capture not found: {path.name}")
    if not path.is_file():
        raise ValidationError(f"Capture is not a regular file: {path.name}")
    resolved = path.resolve()
    validate_source(str(resolved), allow_local=True)
    return str(resolved), {
        "mode": "offline",
        "protocol": "file",
        "scheme": "file",
        "is_local": True,
        "display_name": resolved.name,
        "artifact_path": str(resolved),
        "capture_method": "offline_file_analysis",
    }


def prepare_session(
    manager: SessionManager,
    source: str,
    *,
    allow_local: bool = False,
    session_id: str | None = None,
    config: dict[str, Any] | None = None,
) -> AnalysisSession:
    redacted_source, info = classify_source(source, allow_local=allow_local)
    session_config: dict[str, Any] = {
        "acquisition": {"allow_local": bool(allow_local or info["is_local"])},
        "media": {"probe_timeout_s": 30.0},
    }
    if config:
        session_config.update(config)
    session = manager.create_session(
        source=redacted_source,
        mode=info["mode"],
        protocol=info["protocol"],
        scheme=info["scheme"],
        is_local=info["is_local"],
        display_name=info["display_name"],
        config=session_config,
        session_id=session_id,
    )
    artifact = info["artifact_path"]
    capture_point = CapturePoint(
        session_id=session.session_id,
        role=CaptureRole.RECEIVER_PRIMARY,
        host_label="local",
        capture_method=info["capture_method"],
        source_identifier=redacted_source,
        artifact_path=artifact,
        artifact_sha256=sha256_file(Path(artifact)) if artifact else None,
        byte_count=Path(artifact).stat().st_size if artifact else 0,
        protocol=info["protocol"],
    )
    manager.attach_capture_point(session.session_id, capture_point)
    return session
