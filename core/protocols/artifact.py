from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from core.detection.container_detector import detect_container


@dataclass
class ArtifactSinkResult:
    path: Path | None
    sha256: str
    bytes_written: int
    ephemeral: bool
    write_errors: int = 0
    truncated: bool = False
    container_hint: str | None = None


class ArtifactSink:
    """Writes a capture artifact (or temp artifact) while hashing incrementally."""

    def __init__(
        self,
        requested_path: str | None,
        *,
        suffix: str = ".bin",
        max_bytes: int | None = None,
        write_enabled: bool = True,
    ) -> None:
        self._hasher = hashlib.sha256()
        self._max_bytes = max_bytes
        self._write_enabled = write_enabled
        self._bytes_written = 0
        self._write_errors = 0
        self._truncated = False
        self._ephemeral = False
        self._container_probe = bytearray()
        self._fh = None
        self.path: Path | None = None
        if not write_enabled:
            return
        if requested_path:
            self.path = Path(requested_path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = open(self.path, "wb")
        else:
            fd, tmp = tempfile.mkstemp(prefix="stream_diagnoser_capture_", suffix=suffix)
            self._fh = os.fdopen(fd, "wb")
            self.path = Path(tmp)
            self._ephemeral = True

    def write(self, chunk: bytes) -> bool:
        """Write bytes. Returns False when max_bytes was exceeded (chunk truncated)."""
        if not chunk:
            return True
        if self._max_bytes is not None and self._bytes_written + len(chunk) > self._max_bytes:
            remaining = max(0, self._max_bytes - self._bytes_written)
            chunk = chunk[:remaining]
            self._truncated = True
        self._hasher.update(chunk)
        self._bytes_written += len(chunk)
        if len(self._container_probe) < 4096:
            self._container_probe.extend(chunk[: 4096 - len(self._container_probe)])
        if self._fh is not None:
            try:
                self._fh.write(chunk)
            except OSError:
                self._write_errors += 1
            try:
                self._fh.flush()
            except OSError:
                self._write_errors += 1
        return not self._truncated

    def close(self) -> ArtifactSinkResult:
        if self._fh is not None:
            try:
                self._fh.close()
            except OSError:
                self._write_errors += 1
            self._fh = None
        container_hint = None
        info = detect_container(bytes(self._container_probe))
        if info is not None:
            container_hint = info.name
        return ArtifactSinkResult(
            path=self.path,
            sha256=self._hasher.hexdigest(),
            bytes_written=self._bytes_written,
            ephemeral=self._ephemeral,
            write_errors=self._write_errors,
            truncated=self._truncated,
            container_hint=container_hint,
        )

    def abort(self) -> None:
        if self._fh is not None:
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None
        if self._ephemeral and self.path is not None:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass
