from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from core.utils.time import utc_now


class HealthBand(StrEnum):
    HEALTHY = "healthy"
    GOOD = "good"
    DEGRADED = "degraded"
    POOR = "poor"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


def band_from_score(score: float | None) -> HealthBand:
    if score is None:
        return HealthBand.UNKNOWN
    if score >= 90:
        return HealthBand.HEALTHY
    if score >= 75:
        return HealthBand.GOOD
    if score >= 50:
        return HealthBand.DEGRADED
    if score >= 25:
        return HealthBand.POOR
    return HealthBand.CRITICAL


@dataclass
class ScoreDeduction:
    category: str
    code: str
    points: float
    reason: str
    event_ids: list[str] = field(default_factory=list)
    correlated_group: str | None = None

    def __post_init__(self) -> None:
        if self.points < 0:
            raise ValueError("ScoreDeduction.points must be non-negative")

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "code": self.code,
            "points": self.points,
            "reason": self.reason,
            "event_ids": list(self.event_ids),
            "correlated_group": self.correlated_group,
        }


@dataclass
class CategoryScore:
    category: str
    score: float | None
    coverage: float
    available_checks: list[str] = field(default_factory=list)
    not_analyzed_checks: list[str] = field(default_factory=list)
    deductions: list[ScoreDeduction] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "score": self.score,
            "coverage": self.coverage,
            "available_checks": list(self.available_checks),
            "not_analyzed_checks": list(self.not_analyzed_checks),
            "deductions": [d.to_dict() for d in self.deductions],
        }


@dataclass
class HealthReport:
    session_id: str
    overall_score: float | None
    band: HealthBand
    coverage: float
    category_scores: dict[str, CategoryScore] = field(default_factory=dict)
    deductions: list[ScoreDeduction] = field(default_factory=list)
    available_checks: list[str] = field(default_factory=list)
    not_analyzed_checks: list[str] = field(default_factory=list)
    provisional: bool = False
    duration_seconds: float | None = None
    generated_at: float = field(default_factory=utc_now)
    analyzer_version: str = "0.1.0"
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if isinstance(self.band, str):
            self.band = HealthBand(self.band)
        if self.overall_score is not None:
            if not (0.0 <= self.overall_score <= 100.0):
                raise ValueError("HealthReport.overall_score must be within [0, 100]")
        if not (0.0 <= self.coverage <= 1.0):
            raise ValueError("HealthReport.coverage must be within [0, 1]")
        if self.band == HealthBand.UNKNOWN and self.overall_score is not None:
            self.band = band_from_score(self.overall_score)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "overall_score": self.overall_score,
            "band": self.band.value,
            "coverage": self.coverage,
            "category_scores": {k: v.to_dict() for k, v in self.category_scores.items()},
            "deductions": [d.to_dict() for d in self.deductions],
            "available_checks": list(self.available_checks),
            "not_analyzed_checks": list(self.not_analyzed_checks),
            "provisional": self.provisional,
            "duration_seconds": self.duration_seconds,
            "generated_at": self.generated_at,
            "analyzer_version": self.analyzer_version,
            "notes": list(self.notes),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HealthReport:
        return cls(
            session_id=data["session_id"],
            overall_score=data.get("overall_score"),
            band=HealthBand(data.get("band", "unknown")),
            coverage=float(data.get("coverage", 0.0)),
            category_scores={
                k: CategoryScore(
                    category=v["category"],
                    score=v.get("score"),
                    coverage=float(v.get("coverage", 0.0)),
                    available_checks=list(v.get("available_checks", [])),
                    not_analyzed_checks=list(v.get("not_analyzed_checks", [])),
                    deductions=[
                        ScoreDeduction(
                            category=d["category"],
                            code=d["code"],
                            points=float(d["points"]),
                            reason=d["reason"],
                            event_ids=list(d.get("event_ids", [])),
                            correlated_group=d.get("correlated_group"),
                        )
                        for d in v.get("deductions", [])
                    ],
                )
                for k, v in data.get("category_scores", {}).items()
            },
            deductions=[
                ScoreDeduction(
                    category=d["category"],
                    code=d["code"],
                    points=float(d["points"]),
                    reason=d["reason"],
                    event_ids=list(d.get("event_ids", [])),
                    correlated_group=d.get("correlated_group"),
                )
                for d in data.get("deductions", [])
            ],
            available_checks=list(data.get("available_checks", [])),
            not_analyzed_checks=list(data.get("not_analyzed_checks", [])),
            provisional=bool(data.get("provisional", False)),
            duration_seconds=data.get("duration_seconds"),
            generated_at=float(data.get("generated_at", utc_now())),
            analyzer_version=data.get("analyzer_version", "0.1.0"),
            notes=list(data.get("notes", [])),
        )
