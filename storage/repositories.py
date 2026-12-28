from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from core.models.session import AnalysisSession
from reports.export import build_report
from storage.database import Database, DatabaseError


def _json_default(value: Any) -> Any:
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return str(value)


@dataclass(frozen=True)
class SessionSummary:
    session_id: str
    created_at: float | None
    source_redacted: str
    protocol: str | None
    mode: str | None
    state: str | None
    health_score: float | None
    health_band: str | None
    health_provisional: bool
    observation_count: int
    finding_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "created_at": self.created_at,
            "source_redacted": self.source_redacted,
            "protocol": self.protocol,
            "mode": self.mode,
            "state": self.state,
            "health_score": self.health_score,
            "health_band": self.health_band,
            "health_provisional": self.health_provisional,
            "observation_count": self.observation_count,
            "finding_count": self.finding_count,
        }


class SessionRepository:
    """Stores redacted diagnostic sessions/reports for local history."""

    def __init__(self, database: Database):
        self.database = database

    def save_session(
        self,
        session: AnalysisSession,
        *,
        report: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data = report if report is not None else build_report(session)
        summary = data["summary"]
        session_data = data["session"]
        events = list(data.get("observations", [])) + list(data.get("event_hypotheses", []))
        findings = list(data.get("findings", []))
        report_json = json.dumps(data, default=_json_default, sort_keys=False)
        try:
            with self.database.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO sessions(
                        session_id, created_at, source_redacted, protocol, mode, state, tool_version,
                        health_score, health_band, health_provisional, observation_count, finding_count,
                        report_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        created_at=excluded.created_at,
                        source_redacted=excluded.source_redacted,
                        protocol=excluded.protocol,
                        mode=excluded.mode,
                        state=excluded.state,
                        tool_version=excluded.tool_version,
                        health_score=excluded.health_score,
                        health_band=excluded.health_band,
                        health_provisional=excluded.health_provisional,
                        observation_count=excluded.observation_count,
                        finding_count=excluded.finding_count,
                        report_json=excluded.report_json
                    """,
                    (
                        summary["session_id"],
                        session.created_at,
                        str(session_data.get("stream", {}).get("source", "")),
                        session.stream.protocol,
                        summary.get("mode"),
                        summary.get("state"),
                        data.get("tool_version"),
                        summary.get("health_score"),
                        summary.get("health_band"),
                        None if summary.get("health_provisional") is None else int(bool(summary.get("health_provisional"))),
                        summary.get("observation_count", 0),
                        summary.get("finding_count", 0),
                        report_json,
                    ),
                )
                conn.execute("DELETE FROM events WHERE session_id = ?", (summary["session_id"],))
                conn.execute("DELETE FROM findings WHERE session_id = ?", (summary["session_id"],))
                conn.execute("DELETE FROM capture_points WHERE session_id = ?", (summary["session_id"],))
                for event in events:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO events(
                            event_id, session_id, code, category, severity, nature, start_time, end_time,
                            pid, track, payload_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            event["event_id"],
                            summary["session_id"],
                            event["code"],
                            event.get("category"),
                            event.get("severity"),
                            event.get("nature"),
                            event.get("start_time"),
                            event.get("end_time"),
                            event.get("pid"),
                            event.get("track"),
                            json.dumps(event, default=_json_default),
                        ),
                    )
                for finding in findings:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO findings(
                            finding_id, session_id, hypothesis_code, hypothesis, fault_domain,
                            confidence, confidence_band, payload_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            finding["finding_id"],
                            summary["session_id"],
                            finding["hypothesis_code"],
                            finding["hypothesis"],
                            finding.get("fault_domain"),
                            finding.get("confidence"),
                            finding.get("confidence_band"),
                            json.dumps(finding, default=_json_default),
                        ),
                    )
                for capture_point in session_data.get("capture_points", []):
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO capture_points(
                            capture_id, session_id, role, source_redacted, host_label, capture_method,
                            artifact_sha256, payload_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            capture_point["capture_id"],
                            summary["session_id"],
                            capture_point["role"],
                            capture_point.get("source_identifier"),
                            capture_point.get("host_label"),
                            capture_point.get("capture_method"),
                            capture_point.get("artifact_sha256"),
                            json.dumps(capture_point, default=_json_default),
                        ),
                    )
        except (KeyError, TypeError, ValueError, DatabaseError) as exc:
            raise DatabaseError(f"Could not save session {session.session_id}: {exc}") from exc
        return data

    def get_report(self, session_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT report_json FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        if row is None:
            return None
        try:
            data = json.loads(row["report_json"])
        except json.JSONDecodeError as exc:
            raise DatabaseError(f"Stored report for {session_id} is corrupt") from exc
        return data if isinstance(data, dict) else None

    def get_session(self, session_id: str) -> AnalysisSession | None:
        report = self.get_report(session_id)
        if report is None:
            return None
        try:
            return AnalysisSession.from_dict(report["session"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DatabaseError(f"Stored session {session_id} is invalid: {exc}") from exc

    def list_sessions(self, *, limit: int = 50, query: str | None = None) -> list[SessionSummary]:
        if limit <= 0:
            return []
        sql = (
            "SELECT session_id, created_at, source_redacted, protocol, mode, state, health_score, "
            "health_band, health_provisional, observation_count, finding_count FROM sessions"
        )
        params: list[Any] = []
        if query:
            sql += " WHERE session_id LIKE ? OR source_redacted LIKE ? OR protocol LIKE ?"
            needle = f"%{query}%"
            params.extend([needle, needle, needle])
        sql += " ORDER BY created_at DESC, session_id DESC LIMIT ?"
        params.append(limit)
        with self.database.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            SessionSummary(
                session_id=row["session_id"],
                created_at=row["created_at"],
                source_redacted=row["source_redacted"],
                protocol=row["protocol"],
                mode=row["mode"],
                state=row["state"],
                health_score=row["health_score"],
                health_band=row["health_band"],
                health_provisional=bool(row["health_provisional"]),
                observation_count=row["observation_count"],
                finding_count=row["finding_count"],
            )
            for row in rows
        ]

    def delete(self, session_id: str) -> bool:
        with self.database.connect() as conn:
            cursor = conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
        return cursor.rowcount > 0

    def prune_older_than(self, cutoff: float) -> int:
        """Delete sessions created strictly before ``cutoff`` (Unix timestamp)."""
        with self.database.connect() as conn:
            cursor = conn.execute("DELETE FROM sessions WHERE created_at < ?", (cutoff,))
        return cursor.rowcount


class EventRepository:
    def __init__(self, database: Database):
        self.database = database

    def list_events(
        self,
        session_id: str,
        *,
        code: str | None = None,
        severity: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        sql = "SELECT payload_json FROM events WHERE session_id = ?"
        params: list[Any] = [session_id]
        if code:
            sql += " AND code = ?"
            params.append(code)
        if severity:
            sql += " AND severity = ?"
            params.append(severity)
        sql += " ORDER BY COALESCE(start_time, -1), event_id LIMIT ?"
        params.append(limit)
        with self.database.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]


class FindingRepository:
    def __init__(self, database: Database):
        self.database = database

    def list_findings(self, session_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        with self.database.connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM findings WHERE session_id = ? LIMIT ?",
                (session_id, limit),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]
