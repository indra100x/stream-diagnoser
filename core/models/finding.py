from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from core.utils.time import utc_now


class FaultDomain(StrEnum):
    SOURCE_OR_UPSTREAM = "source_or_upstream"
    BETWEEN_CAPTURE_POINTS = "between_capture_points"
    DECODER_OR_PLAYER = "decoder_or_player"
    INCONCLUSIVE = "inconclusive"


class ConfidenceBand(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INCONCLUSIVE = "inconclusive"


class AlignmentQuality(StrEnum):
    PACKET_ALIGNED = "packet_aligned"
    TIMESTAMP_ALIGNED = "timestamp_aligned"
    APPROXIMATE = "approximate"
    INCONCLUSIVE = "inconclusive"


def band_from_confidence(confidence: float) -> ConfidenceBand:
    if confidence >= 0.75:
        return ConfidenceBand.HIGH
    if confidence >= 0.5:
        return ConfidenceBand.MEDIUM
    if confidence >= 0.25:
        return ConfidenceBand.LOW
    return ConfidenceBand.INCONCLUSIVE


@dataclass
class Finding:
    """An inferred hypothesis that references supporting/contradicting evidence.

    Findings are never raw observations; they link to DiagnosticEvent IDs.
    """

    session_id: str
    hypothesis_code: str
    hypothesis: str
    fault_domain: FaultDomain = FaultDomain.INCONCLUSIVE
    finding_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    supporting_event_ids: list[str] = field(default_factory=list)
    contradicting_event_ids: list[str] = field(default_factory=list)
    supporting_evidence: list[str] = field(default_factory=list)
    contradicting_evidence: list[str] = field(default_factory=list)
    confidence: float = 0.0
    confidence_band: ConfidenceBand | None = None
    missing_evidence: list[str] = field(default_factory=list)
    suggested_next_test: str | None = None
    capture_points_used: list[str] = field(default_factory=list)
    alignment_quality: AlignmentQuality | None = None
    related_concepts: list[str] = field(default_factory=list)
    detector: str = ""
    detector_version: str = "1.0.0"
    created_at: float = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if isinstance(self.fault_domain, str):
            self.fault_domain = FaultDomain(self.fault_domain)
        if isinstance(self.alignment_quality, str):
            self.alignment_quality = AlignmentQuality(self.alignment_quality)
        if isinstance(self.confidence_band, str):
            self.confidence_band = ConfidenceBand(self.confidence_band)
        if not self.session_id or not self.hypothesis_code or not self.hypothesis:
            raise ValueError("Finding requires session_id, hypothesis_code and hypothesis")
        if not (0.0 <= self.confidence <= 1.0) or math.isnan(self.confidence):
            raise ValueError("Finding.confidence must be within [0, 1]")
        if self.confidence_band is None:
            self.confidence_band = band_from_confidence(self.confidence)
        if not self.supporting_event_ids and not self.supporting_evidence:
            raise ValueError("Finding must reference at least one supporting event or evidence item")

    def to_dict(self) -> dict[str, Any]:
        return {
            "finding_id": self.finding_id,
            "session_id": self.session_id,
            "nature": "hypothesis",
            "hypothesis_code": self.hypothesis_code,
            "hypothesis": self.hypothesis,
            "fault_domain": self.fault_domain.value,
            "supporting_event_ids": list(self.supporting_event_ids),
            "contradicting_event_ids": list(self.contradicting_event_ids),
            "supporting_evidence": list(self.supporting_evidence),
            "contradicting_evidence": list(self.contradicting_evidence),
            "confidence": self.confidence,
            "confidence_band": self.confidence_band.value if self.confidence_band else None,
            "missing_evidence": list(self.missing_evidence),
            "suggested_next_test": self.suggested_next_test,
            "capture_points_used": list(self.capture_points_used),
            "alignment_quality": self.alignment_quality.value if self.alignment_quality else None,
            "related_concepts": list(self.related_concepts),
            "detector": self.detector,
            "detector_version": self.detector_version,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Finding:
        return cls(
            finding_id=data.get("finding_id", str(uuid.uuid4())),
            session_id=data["session_id"],
            hypothesis_code=data["hypothesis_code"],
            hypothesis=data["hypothesis"],
            fault_domain=FaultDomain(data.get("fault_domain", "inconclusive")),
            supporting_event_ids=list(data.get("supporting_event_ids", [])),
            contradicting_event_ids=list(data.get("contradicting_event_ids", [])),
            supporting_evidence=list(data.get("supporting_evidence", [])),
            contradicting_evidence=list(data.get("contradicting_evidence", [])),
            confidence=float(data.get("confidence", 0.0)),
            confidence_band=ConfidenceBand(data["confidence_band"]) if data.get("confidence_band") else None,
            missing_evidence=list(data.get("missing_evidence", [])),
            suggested_next_test=data.get("suggested_next_test"),
            capture_points_used=list(data.get("capture_points_used", [])),
            alignment_quality=AlignmentQuality(data["alignment_quality"]) if data.get("alignment_quality") else None,
            related_concepts=list(data.get("related_concepts", [])),
            detector=data.get("detector", ""),
            detector_version=data.get("detector_version", "1.0.0"),
            created_at=float(data.get("created_at", utc_now())),
        )
