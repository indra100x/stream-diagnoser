from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


class SettingsError(Exception):
    """Raised when persisted settings cannot be read or validated."""


@dataclass
class AppSettings:
    allow_local: bool = False
    media_enabled: bool = True
    retention_days: int = 30
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    database_path: str = ""
    default_mode: str = "auto"
    live_capture_seconds: int = 10

    def __post_init__(self) -> None:
        if self.retention_days < 0:
            raise SettingsError("retention_days must be non-negative")
        if self.default_mode not in {"auto", "offline", "live"}:
            raise SettingsError("default_mode must be auto, offline, or live")
        if not self.ffmpeg_path or not self.ffprobe_path:
            raise SettingsError("ffmpeg_path and ffprobe_path must not be empty")
        if self.live_capture_seconds <= 0:
            raise SettingsError("live_capture_seconds must be positive")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        if not isinstance(data, dict):
            raise SettingsError("Settings JSON must be an object")
        defaults = AppSettings()
        return cls(
            allow_local=bool(data.get("allow_local", defaults.allow_local)),
            media_enabled=bool(data.get("media_enabled", defaults.media_enabled)),
            retention_days=int(data.get("retention_days", defaults.retention_days)),
            ffmpeg_path=str(data.get("ffmpeg_path", defaults.ffmpeg_path)),
            ffprobe_path=str(data.get("ffprobe_path", defaults.ffprobe_path)),
            database_path=str(data.get("database_path", defaults.database_path)),
            default_mode=str(data.get("default_mode", defaults.default_mode)),
            live_capture_seconds=int(
                data.get("live_capture_seconds", defaults.live_capture_seconds)
            ),
        )


class SettingsStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def load(self) -> AppSettings:
        if not self.path.exists():
            return AppSettings()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SettingsError(f"Could not read settings: {exc}") from exc
        return AppSettings.from_dict(data)

    def save(self, settings: AppSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(settings.to_dict(), indent=2, sort_keys=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.path)
        finally:
            if tmp.exists():
                tmp.unlink()
