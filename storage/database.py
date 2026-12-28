from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 1
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    created_at REAL,
    source_redacted TEXT NOT NULL,
    protocol TEXT,
    mode TEXT,
    state TEXT,
    tool_version TEXT,
    health_score REAL,
    health_band TEXT,
    health_provisional INTEGER,
    observation_count INTEGER NOT NULL DEFAULT 0,
    finding_count INTEGER NOT NULL DEFAULT 0,
    report_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    code TEXT NOT NULL,
    category TEXT,
    severity TEXT,
    nature TEXT,
    start_time REAL,
    end_time REAL,
    pid INTEGER,
    track TEXT,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);
CREATE INDEX IF NOT EXISTS idx_events_code ON events(code);
CREATE INDEX IF NOT EXISTS idx_events_severity ON events(severity);
CREATE TABLE IF NOT EXISTS findings (
    finding_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    hypothesis_code TEXT NOT NULL,
    hypothesis TEXT NOT NULL,
    fault_domain TEXT,
    confidence REAL,
    confidence_band TEXT,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_findings_session ON findings(session_id);
CREATE TABLE IF NOT EXISTS capture_points (
    capture_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    source_redacted TEXT,
    host_label TEXT,
    capture_method TEXT,
    artifact_sha256 TEXT,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_capture_points_session ON capture_points(session_id);
"""


class DatabaseError(Exception):
    """Raised when the local SQLite store cannot be opened or migrated."""


class Database:
    """Small SQLite wrapper using short-lived connections for thread safety."""

    def __init__(self, path: str | Path = "stream_diagnoser.sqlite3"):
        self._memory = str(path) == ":memory:"
        self.path = path if self._memory else Path(path)
        self._memory_connection: sqlite3.Connection | None = None

    def _new_connection(self) -> sqlite3.Connection:
        if self._memory:
            if self._memory_connection is None:
                self._memory_connection = sqlite3.connect(":memory:")
                self._memory_connection.row_factory = sqlite3.Row
                self._memory_connection.execute("PRAGMA foreign_keys = ON")
            return self._memory_connection
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.path), timeout=10.0)
        except (OSError, sqlite3.Error) as exc:
            raise DatabaseError(f"Could not open SQLite database at {self.path}: {exc}") from exc
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = self._new_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            if not self._memory:
                conn.close()

    def initialize(self) -> None:
        try:
            with self.connect() as conn:
                conn.executescript(SCHEMA_SQL)
                row = conn.execute(
                    "SELECT value FROM schema_meta WHERE key = 'schema_version'"
                ).fetchone()
                current = int(row["value"]) if row is not None else None
                if current is not None and current > SCHEMA_VERSION:
                    raise DatabaseError(
                        f"Database schema version {current} is newer than supported {SCHEMA_VERSION}"
                    )
                conn.execute(
                    "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (str(SCHEMA_VERSION),),
                )
        except sqlite3.Error as exc:
            raise DatabaseError(f"Could not initialize SQLite database: {exc}") from exc

    def schema_version(self) -> int:
        try:
            with self.connect() as conn:
                row = conn.execute(
                    "SELECT value FROM schema_meta WHERE key = 'schema_version'"
                ).fetchone()
        except sqlite3.Error as exc:
            raise DatabaseError(f"Could not read schema version: {exc}") from exc
        if row is None:
            raise DatabaseError("Database is not initialized")
        return int(row["value"])

    def close(self) -> None:
        if self._memory_connection is not None:
            self._memory_connection.close()
            self._memory_connection = None

    def __enter__(self) -> Database:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
