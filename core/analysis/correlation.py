from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from core.models.codes import DiagnosticCode
from core.models.diagnostic_event import DiagnosticEvent, EventNature, Severity

TRANSPORT_CORRUPTION_CODES: frozenset[DiagnosticCode] = frozenset(
    {
        DiagnosticCode.TS_SYNC_LOSS,
        DiagnosticCode.TS_TEI,
        DiagnosticCode.TS_TRUNCATED_PACKET,
        DiagnosticCode.TS_CONTINUITY_GAP,
        DiagnosticCode.TS_CONTINUITY_DUPLICATE,
        DiagnosticCode.TS_CONTINUITY_REPEAT,
        DiagnosticCode.TS_PES_MALFORMED,
        DiagnosticCode.TS_PSI_CRC_ERROR,
        DiagnosticCode.TS_PAT_MALFORMED,
        DiagnosticCode.TS_PMT_MALFORMED,
    }
)

TIMESTAMP_ISSUE_CODES: frozenset[DiagnosticCode] = frozenset(
    {
        DiagnosticCode.TS_PTS_GAP,
        DiagnosticCode.TS_PTS_BACKWARD,
        DiagnosticCode.TS_DTS_AFTER_PTS,
        DiagnosticCode.TS_PCR_GAP,
        DiagnosticCode.TS_PCR_BACKWARD,
        DiagnosticCode.TS_AV_OFFSET,
        DiagnosticCode.TS_TIMESTAMP_DISCONTINUITY,
        DiagnosticCode.MEDIA_AUDIO_GAP,
        DiagnosticCode.MEDIA_VIDEO_FRAME_GAP,
    }
)

DISCONTINUITY_FLAG_CODES: frozenset[DiagnosticCode] = frozenset(
    {
        DiagnosticCode.TS_DISCONTINUITY_INDICATOR,
        DiagnosticCode.TS_TIMESTAMP_DISCONTINUITY,
    }
)

DECODER_ERROR_CODES: frozenset[DiagnosticCode] = frozenset(
    {
        DiagnosticCode.MEDIA_DECODE_ERROR,
        DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR,
        DiagnosticCode.MEDIA_VIDEO_DECODE_ERROR,
    }
)

AUDIO_ISSUE_CODES: frozenset[DiagnosticCode] = frozenset(
    {
        DiagnosticCode.MEDIA_AUDIO_GAP,
        DiagnosticCode.MEDIA_AUDIO_SILENCE,
        DiagnosticCode.MEDIA_AUDIO_BITRATE_CHANGE,
        DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR,
        DiagnosticCode.MEDIA_AUDIO_TRACK_DISAPPEARED,
        DiagnosticCode.MEDIA_TRACK_DISAPPEARED,
    }
)

VIDEO_ISSUE_CODES: frozenset[DiagnosticCode] = frozenset(
    {
        DiagnosticCode.MEDIA_VIDEO_FRAME_GAP,
        DiagnosticCode.MEDIA_VIDEO_FRAME_RATE_ANOMALY,
        DiagnosticCode.MEDIA_VIDEO_RESOLUTION_CHANGE,
        DiagnosticCode.MEDIA_VIDEO_DECODE_ERROR,
        DiagnosticCode.MEDIA_VIDEO_TRACK_DISAPPEARED,
    }
)

SILENCE_CODES: frozenset[DiagnosticCode] = frozenset({DiagnosticCode.MEDIA_AUDIO_SILENCE})

BITRATE_CHANGE_CODES: frozenset[DiagnosticCode] = frozenset(
    {DiagnosticCode.MEDIA_BITRATE_CHANGE, DiagnosticCode.MEDIA_AUDIO_BITRATE_CHANGE}
)

DISCONTINUITY_CODES: frozenset[DiagnosticCode] = frozenset(
    {
        DiagnosticCode.TS_DISCONTINUITY_INDICATOR,
        DiagnosticCode.TS_TIMESTAMP_DISCONTINUITY,
        DiagnosticCode.TS_PTS_WRAP,
    }
)

DEFAULT_TOLERANCE_S = 0.5


def event_code(event: DiagnosticEvent) -> DiagnosticCode | None:
    if isinstance(event.code, DiagnosticCode):
        return event.code
    try:
        return DiagnosticCode(event.code)
    except (ValueError, TypeError):
        return None


def is_defect_event(event: DiagnosticEvent) -> bool:
    return event.nature == EventNature.OBSERVATION and event.severity in (
        Severity.WARNING,
        Severity.ERROR,
        Severity.CRITICAL,
    )


def is_transport_corruption(event: DiagnosticEvent) -> bool:
    code = event_code(event)
    return code in TRANSPORT_CORRUPTION_CODES and is_defect_event(event)


def is_timestamp_issue(event: DiagnosticEvent) -> bool:
    code = event_code(event)
    if code not in TIMESTAMP_ISSUE_CODES:
        return False
    if code == DiagnosticCode.MEDIA_AUDIO_GAP or code == DiagnosticCode.MEDIA_VIDEO_FRAME_GAP:
        return is_defect_event(event)
    return is_defect_event(event)


def is_discontinuity_flag(event: DiagnosticEvent) -> bool:
    code = event_code(event)
    return code in DISCONTINUITY_FLAG_CODES and event.nature == EventNature.OBSERVATION


def is_decoder_error(event: DiagnosticEvent) -> bool:
    code = event_code(event)
    return code in DECODER_ERROR_CODES and is_defect_event(event)


def is_audio_silence(event: DiagnosticEvent) -> bool:
    return event_code(event) in SILENCE_CODES and is_defect_event(event)


def is_bitrate_change(event: DiagnosticEvent) -> bool:
    return event_code(event) in BITRATE_CHANGE_CODES and is_defect_event(event)


def event_interval(event: DiagnosticEvent) -> tuple[float | None, float | None]:
    if event.start_time is None and event.end_time is None:
        return None, None
    if event.start_time is None:
        return event.end_time, event.end_time
    if event.end_time is None:
        return event.start_time, event.start_time
    return event.start_time, event.end_time


def _family_label(event: DiagnosticEvent) -> str:
    code = event_code(event)
    if event.track:
        lowered = event.track.lower()
        if lowered.startswith("audio"):
            return "audio"
        if lowered.startswith("video"):
            return "video"
    if code in AUDIO_ISSUE_CODES:
        return "audio"
    if code in VIDEO_ISSUE_CODES:
        return "video"
    if code in DECODER_ERROR_CODES and code == DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR:
        return "audio"
    if code in DECODER_ERROR_CODES and code == DiagnosticCode.MEDIA_VIDEO_DECODE_ERROR:
        return "video"
    category = event.category
    if category in ("audio", "video"):
        return category
    return "transport"


def event_family_label(event: DiagnosticEvent) -> str:
    return _family_label(event)


def same_scope(a: DiagnosticEvent, b: DiagnosticEvent) -> bool:
    """Whether two observations describe the same media/transport identity.

    Unknown identities never match each other: absence of track/PID data is not
    evidence that two observations belong to the same stream.
    """
    family_a = _family_label(a)
    family_b = _family_label(b)
    if family_a in ("audio", "video") and family_b in ("audio", "video") and family_a != family_b:
        return False
    if a.track and b.track:
        return a.track == b.track
    if a.pid is not None and b.pid is not None:
        return a.pid == b.pid
    if a.track and b.track is None and b.pid is None:
        return False
    if b.track and a.track is None and a.pid is None:
        return False
    if a.pid is not None and b.pid is not None and a.pid != b.pid:
        return False
    return False


def time_match(
    a: DiagnosticEvent,
    b: DiagnosticEvent,
    *,
    tolerance_s: float = DEFAULT_TOLERANCE_S,
    allow_unknown: bool = False,
) -> bool:
    start_a, end_a = event_interval(a)
    start_b, end_b = event_interval(b)
    if start_a is None or start_b is None:
        return allow_unknown
    assert end_a is not None and end_b is not None
    return start_a <= end_b + tolerance_s and start_b <= end_a + tolerance_s


@dataclass(frozen=True)
class CorrelationGroup:
    """A deterministic grouping of related raw observations.

    Groups are analysis annotations, not hypotheses: they preserve raw event IDs
    and record why the events were grouped, but never replace the observations.
    """

    group_id: str
    kind: str
    title: str
    event_ids: tuple[str, ...]
    event_codes: tuple[str, ...]
    families: tuple[str, ...]
    tracks: tuple[str, ...] = ()
    pids: tuple[int, ...] = ()
    start_time: float | None = None
    end_time: float | None = None
    confidence: float = 0.0
    description: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "kind": self.kind,
            "title": self.title,
            "event_ids": list(self.event_ids),
            "event_codes": list(self.event_codes),
            "families": list(self.families),
            "tracks": list(self.tracks),
            "pids": list(self.pids),
            "start_time": self.start_time,
            "end_time": self.end_time,
            "confidence": self.confidence,
            "description": self.description,
            "evidence": dict(self.evidence),
        }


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


_KIND_TITLES = {
    "audio_transport_corruption": "Audio transport corruption correlation",
    "video_transport_corruption": "Video transport corruption correlation",
    "multi_track_transport_corruption": "Multi-track transport corruption correlation",
    "transport_timestamp_corruption": "Transport and timestamp issue correlation",
    "timestamp_discontinuity": "Timestamp discontinuity correlation",
    "audio_timestamp_issue": "Audio timestamp issue correlation",
    "video_timestamp_issue": "Video timestamp issue correlation",
    "timestamp_issue": "Timestamp issue correlation",
}


def _group_kind(
    members: list[DiagnosticEvent],
    *,
    has_transport: bool,
    has_discontinuity: bool,
) -> str:
    scopes = {_family_label(event) for event in members if _family_label(event) in ("audio", "video")}
    if has_transport:
        if scopes == {"audio"}:
            return "audio_transport_corruption"
        if scopes == {"video"}:
            return "video_transport_corruption"
        if len(scopes) > 1:
            return "multi_track_transport_corruption"
        return "transport_timestamp_corruption"
    if has_discontinuity:
        return "timestamp_discontinuity"
    if scopes == {"audio"}:
        return "audio_timestamp_issue"
    if scopes == {"video"}:
        return "video_timestamp_issue"
    return "timestamp_issue"


def correlate_events(
    events: Iterable[DiagnosticEvent],
    *,
    tolerance_s: float = DEFAULT_TOLERANCE_S,
) -> list[CorrelationGroup]:
    """Deterministically group raw observations that overlap in time and identity.

    Transport/timestamp correlations and explicit-discontinuity correlations use
    separate clustering so an explicit discontinuity observation is not silently
    folded into a packet-loss/corruption cluster; the root-cause engine can then
    report both and evaluate the contradiction. Groups require shared timing
    evidence; untimed decoder errors may only attach to an already
    time-correlated transport group on the same audio/video track.
    """
    if tolerance_s < 0:
        raise ValueError("tolerance_s must be non-negative")
    ordered = sorted(
        (event for event in events if event.nature == EventNature.OBSERVATION),
        key=lambda event: event.sort_key(),
    )
    if not ordered:
        return []

    transport_indices = [i for i, event in enumerate(ordered) if is_transport_corruption(event)]
    timestamp_indices = [i for i, event in enumerate(ordered) if is_timestamp_issue(event)]
    discontinuity_indices = [
        i for i, event in enumerate(ordered) if is_discontinuity_flag(event)
    ]
    jump_indices = [
        i
        for i in timestamp_indices
        if not is_discontinuity_flag(ordered[i])
    ]

    def build_clusters(
        *,
        include_transport_pairs: bool,
        include_discontinuity_pairs: bool,
    ) -> list[list[int]]:
        dsu = _DisjointSet(len(ordered))
        touched: set[int] = set()
        transport_set = set(transport_indices)
        if include_transport_pairs:
            pair_indices = sorted(transport_set | set(jump_indices))
            for pos, i in enumerate(pair_indices):
                left = ordered[i]
                for j in pair_indices[pos + 1 :]:
                    right = ordered[j]
                    if not same_scope(left, right):
                        continue
                    if not time_match(left, right, tolerance_s=tolerance_s):
                        continue
                    if i in transport_set or j in transport_set:
                        # Transport events correlate with timestamp jumps/gaps
                        # and with repeated transport corruption episodes.
                        if i in transport_set and j in transport_set:
                            dsu.union(i, j)
                            touched.update((i, j))
                        elif (i in transport_set and j in jump_indices) or (
                            j in transport_set and i in jump_indices
                        ):
                            dsu.union(i, j)
                            touched.update((i, j))
                    else:
                        # Timestamp/timestamp observations on the same track in
                        # the same interval belong to one timestamp episode.
                        dsu.union(i, j)
                        touched.update((i, j))
        if include_discontinuity_pairs:
            for i in discontinuity_indices:
                left = ordered[i]
                for j in jump_indices:
                    right = ordered[j]
                    if not same_scope(left, right):
                        continue
                    if time_match(left, right, tolerance_s=tolerance_s):
                        dsu.union(i, j)
                        touched.update((i, j))
        clusters: dict[int, list[int]] = {}
        for index in sorted(touched):
            clusters.setdefault(dsu.find(index), []).append(index)
        return [indices for indices in clusters.values() if len(indices) >= 2]

    def build_groups(indices_list: list[list[int]]) -> list[CorrelationGroup]:
        groups: list[CorrelationGroup] = []
        for indices in indices_list:
            members = [ordered[i] for i in sorted(set(indices))]
            has_transport = any(is_transport_corruption(event) for event in members)
            has_discontinuity = any(is_discontinuity_flag(event) for event in members)
            kind = _group_kind(
                members,
                has_transport=has_transport,
                has_discontinuity=has_discontinuity,
            )
            families: list[str] = []
            for event in members:
                if is_transport_corruption(event):
                    families.append("transport")
                if is_timestamp_issue(event):
                    families.append("timestamp")
                if is_decoder_error(event):
                    families.append("decoder")
                if is_discontinuity_flag(event):
                    families.append("discontinuity")
            family_tuple = tuple(dict.fromkeys(families))
            starts = [
                event_interval(event)[0]
                for event in members
                if event_interval(event)[0] is not None
            ]
            ends = [
                event_interval(event)[1]
                for event in members
                if event_interval(event)[1] is not None
            ]
            start_time = min(starts) if starts else None
            end_time = max(ends) if ends else None
            event_ids = tuple(event.event_id for event in members)
            event_codes = tuple(event.code for event in members)
            digest = hashlib.sha1(",".join(sorted(event_ids)).encode("utf-8")).hexdigest()[:12]
            group_id = f"correlation.{kind}.{digest}"
            confidence = min(0.85, 0.55 + 0.08 * len(family_tuple))
            span_text = (
                f" spanning {start_time:.3f}-{end_time:.3f} s"
                if start_time is not None and end_time is not None
                else " with incomplete timing"
            )
            tracks = tuple(sorted({event.track for event in members if event.track}))
            pids = tuple(sorted({event.pid for event in members if event.pid is not None}))
            description = (
                f"{_KIND_TITLES.get(kind, kind)}: {len(members)} observation(s) with codes "
                f"{', '.join(dict.fromkeys(event_codes))}{span_text}"
            )
            groups.append(
                CorrelationGroup(
                    group_id=group_id,
                    kind=kind,
                    title=_KIND_TITLES.get(kind, kind),
                    event_ids=event_ids,
                    event_codes=event_codes,
                    families=family_tuple,
                    tracks=tracks,
                    pids=pids,
                    start_time=start_time,
                    end_time=end_time,
                    confidence=confidence,
                    description=description,
                    evidence={
                        "event_ids": list(event_ids),
                        "codes": list(event_codes),
                        "families": list(family_tuple),
                        "tolerance_s": tolerance_s,
                        "timing_complete": start_time is not None and end_time is not None,
                        "untimed_decoder_evidence": any(
                            is_decoder_error(event)
                            and event.start_time is None
                            and event.end_time is None
                            for event in members
                        ),
                    },
                )
            )
        return groups

    groups = build_groups(
        build_clusters(include_transport_pairs=True, include_discontinuity_pairs=False)
    )

    # Attach decoder error observations that share a transport group's track and
    # either overlap the group interval or have unknown timing.
    decoder_candidates = [
        i for i, event in enumerate(ordered) if is_decoder_error(event)
    ]
    claimed_decoder_indices: set[int] = set()
    for group in groups:
        if not any(is_transport_corruption(ordered[i]) for i in range(len(ordered)) if ordered[i].event_id in group.event_ids):
            continue
        members = [ordered[i] for i in range(len(ordered)) if ordered[i].event_id in group.event_ids]
        group_start = group.start_time
        group_end = group.end_time
        attached: list[DiagnosticEvent] = []
        for index in decoder_candidates:
            if index in claimed_decoder_indices:
                continue
            candidate = ordered[index]
            if not any(same_scope(candidate, member) for member in members):
                continue
            if candidate.start_time is None and candidate.end_time is None:
                if _family_label(candidate) not in ("audio", "video"):
                    continue
                attached.append(candidate)
                claimed_decoder_indices.add(index)
            elif group_start is not None and group_end is not None:
                candidate_start, candidate_end = event_interval(candidate)
                if candidate_start is None or candidate_end is None:
                    continue
                if candidate_start <= group_end + tolerance_s and group_start <= candidate_end + tolerance_s:
                    attached.append(candidate)
                    claimed_decoder_indices.add(index)
        if not attached:
            continue
        # Rebuild this group with attached decoder evidence.
        original_members = [ordered[i] for i in range(len(ordered)) if ordered[i].event_id in group.event_ids]
        combined = sorted(original_members + attached, key=lambda e: e.sort_key())
        replacement = _make_group(combined, tolerance_s=tolerance_s)
        groups[groups.index(group)] = replacement

    groups.extend(
        build_groups(
            build_clusters(include_transport_pairs=False, include_discontinuity_pairs=True)
        )
    )
    groups.sort(
        key=lambda group: (
            group.start_time if group.start_time is not None else -1.0,
            group.kind,
            group.event_ids,
        )
    )
    return groups


def _make_group(members: list[DiagnosticEvent], *, tolerance_s: float) -> CorrelationGroup:
    has_transport = any(is_transport_corruption(event) for event in members)
    has_discontinuity = any(is_discontinuity_flag(event) for event in members)
    kind = _group_kind(members, has_transport=has_transport, has_discontinuity=has_discontinuity)
    families: list[str] = []
    for event in members:
        if is_transport_corruption(event):
            families.append("transport")
        if is_timestamp_issue(event):
            families.append("timestamp")
        if is_decoder_error(event):
            families.append("decoder")
        if is_discontinuity_flag(event):
            families.append("discontinuity")
    family_tuple = tuple(dict.fromkeys(families))
    starts = [
        event_interval(event)[0]
        for event in members
        if event_interval(event)[0] is not None
    ]
    ends = [
        event_interval(event)[1]
        for event in members
        if event_interval(event)[1] is not None
    ]
    start_time = min(starts) if starts else None
    end_time = max(ends) if ends else None
    event_ids = tuple(event.event_id for event in members)
    event_codes = tuple(event.code for event in members)
    digest = hashlib.sha1(",".join(sorted(event_ids)).encode("utf-8")).hexdigest()[:12]
    group_id = f"correlation.{kind}.{digest}"
    confidence = min(0.85, 0.55 + 0.08 * len(family_tuple))
    span_text = (
        f" spanning {start_time:.3f}-{end_time:.3f} s"
        if start_time is not None and end_time is not None
        else " with incomplete timing"
    )
    tracks = tuple(sorted({event.track for event in members if event.track}))
    pids = tuple(sorted({event.pid for event in members if event.pid is not None}))
    description = (
        f"{_KIND_TITLES.get(kind, kind)}: {len(members)} observation(s) with codes "
        f"{', '.join(dict.fromkeys(event_codes))}{span_text}"
    )
    return CorrelationGroup(
        group_id=group_id,
        kind=kind,
        title=_KIND_TITLES.get(kind, kind),
        event_ids=event_ids,
        event_codes=event_codes,
        families=family_tuple,
        tracks=tracks,
        pids=pids,
        start_time=start_time,
        end_time=end_time,
        confidence=confidence,
        description=description,
        evidence={
            "event_ids": list(event_ids),
            "codes": list(event_codes),
            "families": list(family_tuple),
            "tolerance_s": tolerance_s,
            "timing_complete": start_time is not None and end_time is not None,
            "untimed_decoder_evidence": any(
                is_decoder_error(event) and event.start_time is None and event.end_time is None
                for event in members
            ),
        },
    )

def group_by_event_id(groups: Iterable[CorrelationGroup]) -> dict[str, CorrelationGroup]:
    mapping: dict[str, CorrelationGroup] = {}
    for group in groups:
        for event_id in group.event_ids:
            mapping.setdefault(event_id, group)
    return mapping


__all__ = [
    "CorrelationGroup",
    "correlate_events",
    "event_code",
    "event_interval",
    "event_family_label",
    "same_scope",
    "time_match",
    "is_defect_event",
    "is_transport_corruption",
    "is_timestamp_issue",
    "is_discontinuity_flag",
    "is_decoder_error",
    "is_audio_silence",
    "is_bitrate_change",
    "group_by_event_id",
]
