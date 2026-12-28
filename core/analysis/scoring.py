from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from core.analysis.correlation import CorrelationGroup, correlate_events, event_code
from core.models.codes import DiagnosticCategory, DiagnosticCode
from core.models.diagnostic_event import DiagnosticEvent, EventNature, Severity
from core.models.health_report import (
    CategoryScore,
    HealthBand,
    HealthReport,
    ScoreDeduction,
    band_from_score,
)

SCORER_VERSION = "1.0.0"

CATEGORY_NETWORK = "network_acquisition"
CATEGORY_TRANSPORT = "transport_integrity"
CATEGORY_TIMESTAMPS = "timestamp_consistency"
CATEGORY_AUDIO = "audio_integrity"
CATEGORY_VIDEO = "video_integrity"

DEFAULT_CATEGORY_WEIGHTS: dict[str, float] = {
    CATEGORY_NETWORK: 0.15,
    CATEGORY_TRANSPORT: 0.25,
    CATEGORY_TIMESTAMPS: 0.20,
    CATEGORY_AUDIO: 0.20,
    CATEGORY_VIDEO: 0.20,
}

DEFAULT_EXPECTED_CHECKS: dict[str, tuple[str, ...]] = {
    CATEGORY_NETWORK: (
        "network.acquisition",
        "network.throughput",
        "bitrate.window_changes",
    ),
    CATEGORY_TRANSPORT: (
        "transport.continuity",
        "transport.sync",
        "transport.psi",
    ),
    CATEGORY_TIMESTAMPS: (
        "timestamps.pts",
        "timestamps.pcr",
    ),
    CATEGORY_AUDIO: (
        "audio.frame_gaps",
        "audio.decoder_errors",
        "audio.silence",
    ),
    CATEGORY_VIDEO: (
        "video.frame_gaps",
        "video.decoder_errors",
        "video.frame_rate",
    ),
}

DEFAULT_DEDUCTIONS: dict[str, float] = {
    # Network / acquisition / protocol packaging
    DiagnosticCode.NET_CONNECTION_ERROR.value: 20.0,
    DiagnosticCode.NET_TIMEOUT.value: 15.0,
    DiagnosticCode.NET_HTTP_STATUS.value: 15.0,
    DiagnosticCode.NET_READ_STALL.value: 8.0,
    DiagnosticCode.NET_RECONNECT.value: 5.0,
    DiagnosticCode.NET_THROUGHPUT_LOW.value: 10.0,
    DiagnosticCode.NET_CAPTURE_DROPPED.value: 10.0,
    DiagnosticCode.NET_ACQUISITION_CANCELLED.value: 5.0,
    DiagnosticCode.PROTO_UNSUPPORTED.value: 10.0,
    DiagnosticCode.PROTO_PLAYLIST_MALFORMED.value: 10.0,
    DiagnosticCode.PROTO_SEGMENT_GAP.value: 5.0,
    DiagnosticCode.PROTO_MANIFEST_MALFORMED.value: 10.0,
    DiagnosticCode.MEDIA_PROBE_ERROR.value: 15.0,
    DiagnosticCode.MEDIA_BITRATE_CHANGE.value: 2.0,
    DiagnosticCode.MEDIA_BUFFER_UNDERRUN_RISK.value: 5.0,
    # MPEG-TS transport
    DiagnosticCode.TS_SYNC_LOSS.value: 8.0,
    DiagnosticCode.TS_TEI.value: 4.0,
    DiagnosticCode.TS_TRUNCATED_PACKET.value: 8.0,
    DiagnosticCode.TS_CONTINUITY_GAP.value: 3.0,
    DiagnosticCode.TS_CONTINUITY_DUPLICATE.value: 2.0,
    DiagnosticCode.TS_CONTINUITY_REPEAT.value: 1.0,
    DiagnosticCode.TS_DISCONTINUITY_INDICATOR.value: 0.0,
    DiagnosticCode.TS_PAT_MISSING.value: 6.0,
    DiagnosticCode.TS_PAT_MALFORMED.value: 6.0,
    DiagnosticCode.TS_PMT_MALFORMED.value: 6.0,
    DiagnosticCode.TS_PSI_CRC_ERROR.value: 3.0,
    DiagnosticCode.TS_PES_MALFORMED.value: 3.0,
    DiagnosticCode.TS_PID_DISAPPEARED.value: 4.0,
    # Timestamps
    DiagnosticCode.TS_PTS_GAP.value: 5.0,
    DiagnosticCode.TS_PTS_BACKWARD.value: 5.0,
    DiagnosticCode.TS_PTS_WRAP.value: 0.0,
    DiagnosticCode.TS_DTS_AFTER_PTS.value: 3.0,
    DiagnosticCode.TS_PCR_GAP.value: 4.0,
    DiagnosticCode.TS_PCR_BACKWARD.value: 5.0,
    DiagnosticCode.TS_AV_OFFSET.value: 3.0,
    DiagnosticCode.TS_TIMESTAMP_DISCONTINUITY.value: 2.0,
    # Audio
    DiagnosticCode.MEDIA_DECODE_ERROR.value: 6.0,
    DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR.value: 8.0,
    DiagnosticCode.MEDIA_AUDIO_GAP.value: 4.0,
    DiagnosticCode.MEDIA_AUDIO_SILENCE.value: 3.0,
    DiagnosticCode.MEDIA_AUDIO_BITRATE_CHANGE.value: 2.0,
    DiagnosticCode.MEDIA_TRACK_DISAPPEARED.value: 5.0,
    DiagnosticCode.MEDIA_AUDIO_TRACK_DISAPPEARED.value: 6.0,
    # Video
    DiagnosticCode.MEDIA_VIDEO_DECODE_ERROR.value: 8.0,
    DiagnosticCode.MEDIA_VIDEO_FRAME_GAP.value: 4.0,
    DiagnosticCode.MEDIA_VIDEO_FRAME_RATE_ANOMALY.value: 3.0,
    DiagnosticCode.MEDIA_VIDEO_RESOLUTION_CHANGE.value: 3.0,
    DiagnosticCode.MEDIA_VIDEO_TRACK_DISAPPEARED.value: 6.0,
    # Comparison observations are not single-stream health deductions.
    DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE.value: 0.0,
    DiagnosticCode.CMP_CLOCKS_UNSYNCHRONIZED.value: 0.0,
    DiagnosticCode.CMP_INTERVALS_NOT_OVERLAPPING.value: 0.0,
}

DEFAULT_FALLBACK_POINTS: dict[str, float] = {
    Severity.INFO.value: 0.0,
    Severity.WARNING.value: 2.0,
    Severity.ERROR.value: 5.0,
    Severity.CRITICAL.value: 8.0,
}

_CATEGORY_ORDER: tuple[str, ...] = (
    CATEGORY_NETWORK,
    CATEGORY_TRANSPORT,
    CATEGORY_TIMESTAMPS,
    CATEGORY_AUDIO,
    CATEGORY_VIDEO,
)

_MPEGTS_NOT_ANALYZED_PREFIXES: tuple[str, ...] = (
    "transport.",
    "ts.transport",
    "mpegts.transport",
)
_TIMESTAMP_PREFIXES: tuple[str, ...] = (
    "timestamp.",
    "timestamps.",
    "ts.timestamp",
    "ts_timestamp",
    "mpegts.timestamp",
)


@dataclass
class ScoringConfig:
    """Transparent, configurable product-heuristic scoring configuration."""

    category_weights: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_CATEGORY_WEIGHTS)
    )
    deductions: dict[str | DiagnosticCode, float] = field(
        default_factory=lambda: dict(DEFAULT_DEDUCTIONS)
    )
    fallback_points: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_FALLBACK_POINTS)
    )
    expected_checks: dict[str, tuple[str, ...]] = field(
        default_factory=lambda: {k: tuple(v) for k, v in DEFAULT_EXPECTED_CHECKS.items()}
    )
    correlation_tolerance_s: float = 0.5
    min_coverage_for_provisional: float = 0.7
    min_duration_s: float = 5.0

    def __post_init__(self) -> None:
        merged_weights = {**DEFAULT_CATEGORY_WEIGHTS, **self.category_weights}
        if any(weight < 0 for weight in merged_weights.values()):
            raise ValueError("Scoring category weights must be non-negative")
        if sum(merged_weights.values()) <= 0:
            raise ValueError("At least one scoring category weight must be positive")
        self.category_weights = merged_weights
        merged_expected = {**DEFAULT_EXPECTED_CHECKS, **self.expected_checks}
        self.expected_checks = {key: tuple(value) for key, value in merged_expected.items()}
        if self.correlation_tolerance_s < 0:
            raise ValueError("correlation_tolerance_s must be non-negative")
        if not (0.0 <= self.min_coverage_for_provisional <= 1.0):
            raise ValueError("min_coverage_for_provisional must be within [0, 1]")
        if self.min_duration_s < 0:
            raise ValueError("min_duration_s must be non-negative")
        if any(points < 0 for points in self.deductions.values()):
            raise ValueError("Deduction points must be non-negative")
        if any(points < 0 for points in self.fallback_points.values()):
            raise ValueError("Fallback points must be non-negative")


def _points_configured(config: ScoringConfig, code: DiagnosticCode) -> float | None:
    if code in config.deductions:
        return float(config.deductions[code])
    value = code.value
    if value in config.deductions:
        return float(config.deductions[value])
    return None


def _event_points(event: DiagnosticEvent, config: ScoringConfig) -> float:
    if event.nature != EventNature.OBSERVATION:
        return 0.0
    if event.severity == Severity.INFO:
        return 0.0
    code = event_code(event)
    configured: float | None = None
    if code is not None:
        configured = _points_configured(config, code)
    elif event.code in config.deductions:
        configured = float(config.deductions[event.code])
    if configured is not None:
        return max(0.0, configured)
    fallback = config.fallback_points.get(
        event.severity.value if isinstance(event.severity, Severity) else str(event.severity),
        0.0,
    )
    return max(0.0, float(fallback))


def event_scoring_category(event: DiagnosticEvent) -> str | None:
    code = event_code(event)
    if code in (
        DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE,
        DiagnosticCode.CMP_CLOCKS_UNSYNCHRONIZED,
        DiagnosticCode.CMP_INTERVALS_NOT_OVERLAPPING,
    ):
        return None
    if code == DiagnosticCode.MEDIA_AUDIO_BITRATE_CHANGE:
        return CATEGORY_AUDIO
    category = event.category
    if category == DiagnosticCategory.AUDIO.value:
        return CATEGORY_AUDIO
    if category == DiagnosticCategory.VIDEO.value:
        return CATEGORY_VIDEO
    if category == DiagnosticCategory.TRANSPORT.value:
        return CATEGORY_TRANSPORT
    if category == DiagnosticCategory.TIMESTAMPS.value:
        return CATEGORY_TIMESTAMPS
    if category in (
        DiagnosticCategory.NETWORK.value,
        DiagnosticCategory.PROTOCOL.value,
        DiagnosticCategory.BUFFERING.value,
        DiagnosticCategory.BITRATE.value,
    ):
        return CATEGORY_NETWORK
    return None


def check_scoring_category(name: str) -> str | None:
    lowered = name.lower()
    if lowered.startswith(("audio.", "media.audio")):
        return CATEGORY_AUDIO
    if lowered.startswith(("video.", "media.video")):
        return CATEGORY_VIDEO
    if lowered.startswith(_MPEGTS_NOT_ANALYZED_PREFIXES):
        return CATEGORY_TRANSPORT
    if lowered.startswith(_TIMESTAMP_PREFIXES):
        return CATEGORY_TIMESTAMPS
    if lowered.startswith(
        (
            "network.",
            "acquisition.",
            "protocol.",
            "bitrate.",
            "buffering.",
            "media.probe",
            "media.track",
            "http.",
            "hls.",
            "dash.",
            "rtsp.",
            "rtp.",
            "rtmp.",
            "srt.",
            "srt.",
        )
    ):
        return CATEGORY_NETWORK
    return None


def _spec_covered(spec: str, completed: list[str]) -> bool:
    spec_lower = spec.lower()
    for check_name in completed:
        lowered = check_name.lower()
        if lowered == spec_lower or lowered.startswith(spec_lower):
            return True
    return False


def _category_coverage(category: str, completed: list[str], config: ScoringConfig) -> float:
    specs = config.expected_checks.get(category, ())
    if not specs:
        return 1.0 if completed else 0.0
    covered = sum(1 for spec in specs if _spec_covered(spec, completed))
    return covered / len(specs)


class _DisjointSet:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))

    def find(self, value: int) -> int:
        while self.parent[value] != value:
            self.parent[value] = self.parent[self.parent[value]]
            value = self.parent[value]
        return value

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


@dataclass(frozen=True)
class _ScoreUnit:
    event_ids: tuple[str, ...]
    group_ids: tuple[str, ...]


def _correlated_units(
    groups: list[CorrelationGroup],
    events_by_id: Mapping[str, DiagnosticEvent],
) -> list[_ScoreUnit]:
    """Merge correlation groups that share events into one scoring incident.

    Correlation groups for transport loss and explicit discontinuity can share a
    timestamp observation. Scoring treats connected groups as one incident so
    the shared observation is deducted once.
    """
    if not groups:
        return []
    dsu = _DisjointSet(len(groups))
    event_to_groups: dict[str, list[int]] = {}
    for index, group in enumerate(groups):
        for event_id in group.event_ids:
            if event_id in events_by_id:
                event_to_groups.setdefault(event_id, []).append(index)
    for indices in event_to_groups.values():
        for other in indices[1:]:
            dsu.union(indices[0], other)
    clusters: dict[int, list[int]] = {}
    for index in range(len(groups)):
        clusters.setdefault(dsu.find(index), []).append(index)
    units: list[_ScoreUnit] = []
    for cluster in clusters.values():
        event_ids: list[str] = []
        group_ids: list[str] = []
        for index in cluster:
            group_ids.append(groups[index].group_id)
            for event_id in groups[index].event_ids:
                if event_id in events_by_id and event_id not in event_ids:
                    event_ids.append(event_id)
        units.append(
            _ScoreUnit(
                event_ids=tuple(sorted(event_ids, key=lambda event_id: events_by_id[event_id].sort_key())),
                group_ids=tuple(sorted(group_ids)),
            )
        )
    units.sort(key=lambda unit: unit.event_ids)
    return units


class HealthScorer:
    """Transparent 0-100 product-heuristic health scoring with coverage.

    - Every deduction is explicit and cites event IDs.
    - Correlated observations are deducted once using the largest single member
      deduction, with the correlation group recorded on the deduction.
    - Missing checks reduce coverage and leave categories unscored/not analyzed;
      they are never treated as passed.
    - Categories with no analysis are excluded from the overall score and
      weights are explicitly renormalized over analyzed categories.
    - Scores are marked provisional when coverage or observation duration is
      insufficient, with notes explaining why.
    """

    version = SCORER_VERSION

    def __init__(self, config: ScoringConfig | None = None) -> None:
        self.config = config or ScoringConfig()

    def score(
        self,
        session_id: str,
        events: Iterable[DiagnosticEvent],
        *,
        checks_completed: Iterable[str] = (),
        checks_not_analyzed: Mapping[str, str] | None = None,
        correlation_groups: Iterable[CorrelationGroup] | None = None,
        duration_seconds: float | None = None,
    ) -> HealthReport:
        event_list = sorted(
            (event for event in events if event.nature == EventNature.OBSERVATION),
            key=lambda event: event.sort_key(),
        )
        checks = list(dict.fromkeys(str(check) for check in checks_completed))
        not_analyzed_map = dict(checks_not_analyzed or {})
        events_by_id = {event.event_id: event for event in event_list}
        groups = (
            list(correlation_groups)
            if correlation_groups is not None
            else correlate_events(event_list, tolerance_s=self.config.correlation_tolerance_s)
        )

        available_by_category: dict[str, list[str]] = {name: [] for name in _CATEGORY_ORDER}
        missing_by_category: dict[str, list[str]] = {name: [] for name in _CATEGORY_ORDER}
        unmapped_checks: list[str] = []
        unmapped_not_analyzed: list[str] = []
        for check in checks:
            category = check_scoring_category(check)
            if category is None:
                unmapped_checks.append(check)
            else:
                available_by_category[category].append(check)
        for key in sorted(not_analyzed_map):
            category = check_scoring_category(key)
            if category is None:
                unmapped_not_analyzed.append(key)
            else:
                missing_by_category[category].append(key)

        deductions_by_category: dict[str, list[ScoreDeduction]] = {
            name: [] for name in _CATEGORY_ORDER
        }
        claimed: set[str] = set()

        def add_deduction(
            *,
            category: str | None,
            code: str,
            points: float,
            event_ids: list[str],
            reason: str,
            correlated_group: str | None,
        ) -> None:
            if category is None or points <= 0:
                return
            deductions_by_category[category].append(
                ScoreDeduction(
                    category=category,
                    code=code,
                    points=points,
                    reason=reason,
                    event_ids=event_ids,
                    correlated_group=correlated_group,
                )
            )

        for unit in _correlated_units(groups, events_by_id):
            unit_events = [events_by_id[event_id] for event_id in unit.event_ids]
            claimed.update(unit.event_ids)
            scored_members = [
                (event, _event_points(event, self.config), event_scoring_category(event))
                for event in unit_events
            ]
            scored_members = [item for item in scored_members if item[1] > 0 and item[2] is not None]
            if not scored_members:
                continue
            category_order = {name: index for index, name in enumerate(_CATEGORY_ORDER)}
            scored_members.sort(
                key=lambda item: (
                    -item[1],
                    category_order.get(item[2] or "", 99),
                    item[0].event_id,
                )
            )
            chosen_event, chosen_points, chosen_category = scored_members[0]
            codes = list(dict.fromkeys(event.code for event in unit_events))
            reason = (
                f"Correlated observations deducted once ({', '.join(codes)}); "
                "largest single member deduction applied to avoid double counting"
            )
            add_deduction(
                category=chosen_category,
                code=chosen_event.code,
                points=chosen_points,
                event_ids=list(unit.event_ids),
                reason=reason,
                correlated_group="|".join(unit.group_ids) or None,
            )

        for event in event_list:
            if event.event_id in claimed:
                continue
            points = _event_points(event, self.config)
            category = event_scoring_category(event)
            if points <= 0 or category is None:
                continue
            reason = event.description[:240] if len(event.description) > 240 else event.description
            add_deduction(
                category=category,
                code=event.code,
                points=points,
                event_ids=[event.event_id],
                reason=reason,
                correlated_group=None,
            )

        category_scores: dict[str, CategoryScore] = {}
        notes: list[str] = [
            "Health scores are product heuristics, not broadcast standards.",
            "Missing checks are reported as not analyzed, not as passed.",
            (
                "Correlated observation groups are deducted once using the largest single member "
                "deduction to avoid double counting."
            ),
        ]
        all_deductions: list[ScoreDeduction] = []
        for category in _CATEGORY_ORDER:
            deductions = sorted(
                deductions_by_category[category],
                key=lambda deduction: (
                    -deduction.points,
                    deduction.code,
                    tuple(deduction.event_ids),
                ),
            )
            all_deductions.extend(deductions)
            total_points = sum(deduction.points for deduction in deductions)
            available = list(dict.fromkeys(available_by_category[category]))
            missing = list(dict.fromkeys(missing_by_category[category]))
            coverage = _category_coverage(category, checks, self.config)
            if total_points > 100.0:
                notes.append(
                    f"Category {category} deductions ({total_points:.2f}) exceeded 100 points; score floored at 0."
                )
            if deductions or coverage > 0:
                score_value = max(0.0, 100.0 - total_points)
            else:
                score_value = None
            category_scores[category] = CategoryScore(
                category=category,
                score=score_value,
                coverage=coverage,
                available_checks=available,
                not_analyzed_checks=missing,
                deductions=deductions,
            )

        weights = self.config.category_weights
        total_weight_all = sum(weights.get(category, 0.0) for category in _CATEGORY_ORDER)
        weighted_coverage_numerator = sum(
            weights.get(category, 0.0) * category_scores[category].coverage
            for category in _CATEGORY_ORDER
        )
        overall_coverage = (
            weighted_coverage_numerator / total_weight_all if total_weight_all > 0 else 0.0
        )
        scored_categories = [
            category
            for category in _CATEGORY_ORDER
            if category_scores[category].score is not None
            and weights.get(category, 0.0) > 0
        ]
        available_weight = sum(weights.get(category, 0.0) for category in scored_categories)
        if scored_categories and available_weight > 0:
            overall_score = sum(
                (category_scores[category].score or 0.0) * weights.get(category, 0.0)
                for category in scored_categories
            ) / available_weight
            overall_score = round(min(100.0, max(0.0, overall_score)), 2)
            band = band_from_score(overall_score)
            notes.append(
                "Overall score uses only categories with available analysis; weights were renormalized "
                "over analyzed categories."
            )
        else:
            overall_score = None
            band = HealthBand.UNKNOWN
            notes.append("No scoring category had completed checks or observations; overall score is unknown.")

        if overall_coverage < 1.0:
            missing_categories = [
                category for category in _CATEGORY_ORDER if category_scores[category].score is None
            ]
            if missing_categories:
                notes.append(
                    "Categories not analyzed (excluded from overall score): "
                    + ", ".join(missing_categories)
                )

        active_categories = [
            category for category in _CATEGORY_ORDER if weights.get(category, 0.0) > 0
        ]
        provisional = bool(
            overall_score is None
            or overall_coverage < self.config.min_coverage_for_provisional
            or any(category_scores[category].score is None for category in active_categories)
            or duration_seconds is None
            or duration_seconds < self.config.min_duration_s
        )
        if overall_score is not None and overall_coverage < self.config.min_coverage_for_provisional:
            notes.append(
                f"Score is provisional because weighted check coverage {overall_coverage:.2f} is below "
                f"{self.config.min_coverage_for_provisional:.2f}."
            )
        if duration_seconds is None:
            notes.append(
                "Score is provisional because the monitoring/observation duration was not supplied."
            )
        elif duration_seconds < self.config.min_duration_s:
            notes.append(
                f"Score is provisional because the observation duration {duration_seconds:.3f} s is shorter "
                f"than {self.config.min_duration_s:.3f} s."
            )
        if unmapped_checks:
            notes.append(
                "Completed checks not mapped to a score category: " + ", ".join(sorted(unmapped_checks))
            )
        if unmapped_not_analyzed:
            notes.append(
                "Not-analyzed entries not mapped to a score category: "
                + ", ".join(sorted(unmapped_not_analyzed))
            )
        if any(
            code == DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE.value
            for code in [event.code for event in event_list]
        ):
            notes.append("Comparison observations do not deduct from the single-stream health score.")

        available_checks_top = list(dict.fromkeys(checks))
        not_analyzed_top = sorted(not_analyzed_map)
        return HealthReport(
            session_id=session_id,
            overall_score=overall_score,
            band=band,
            coverage=round(overall_coverage, 4),
            category_scores=category_scores,
            deductions=all_deductions,
            available_checks=available_checks_top,
            not_analyzed_checks=not_analyzed_top,
            provisional=provisional,
            duration_seconds=duration_seconds,
            analyzer_version=SCORER_VERSION,
            notes=list(dict.fromkeys(notes)),
        )


def score_session(
    session_id: str,
    events: Iterable[DiagnosticEvent],
    **kwargs: Any,
) -> HealthReport:
    return HealthScorer().score(session_id, events, **kwargs)


__all__ = [
    "CATEGORY_AUDIO",
    "CATEGORY_NETWORK",
    "CATEGORY_TIMESTAMPS",
    "CATEGORY_TRANSPORT",
    "CATEGORY_VIDEO",
    "DEFAULT_CATEGORY_WEIGHTS",
    "DEFAULT_DEDUCTIONS",
    "DEFAULT_EXPECTED_CHECKS",
    "SCORER_VERSION",
    "HealthScorer",
    "ScoringConfig",
    "check_scoring_category",
    "event_scoring_category",
    "score_session",
]
