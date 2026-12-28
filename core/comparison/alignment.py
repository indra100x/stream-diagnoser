from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from core.analyzers.mpegts.analyzer import TSAnalysisResult
from core.models.finding import AlignmentQuality, ConfidenceBand, band_from_confidence

COMPARISON_VERSION = "1.0.0"
DEFAULT_TIMESTAMP_TOLERANCE_S = 0.1
DEFAULT_PACKET_MATCH_RATIO = 0.25
DEFAULT_PACKET_MIN_ANCHORS = 8
DEFAULT_TIMESTAMP_MIN_ANCHORS = 6
DEFAULT_TIMESTAMP_MATCH_RATIO = 0.35
DEFAULT_SEGMENT_MIN_ANCHORS = 2
DEFAULT_RTP_MIN_ANCHORS = 4


@dataclass
class AlignmentResult:
    capture_a_id: str
    capture_b_id: str
    method: str
    quality: AlignmentQuality = AlignmentQuality.INCONCLUSIVE
    time_offset_s: float | None = None
    packet_offset: int | None = None
    matched_anchors: int = 0
    compared_anchors: int = 0
    confidence: float = 0.0
    max_residual_s: float | None = None
    drift_ratio: float | None = None
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def conclusive(self) -> bool:
        return self.quality != AlignmentQuality.INCONCLUSIVE and self.confidence >= 0.45

    @property
    def confidence_band(self) -> ConfidenceBand:
        return band_from_confidence(self.confidence)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["quality"] = self.quality.value
        data["confidence_band"] = self.confidence_band.value
        data["conclusive"] = self.conclusive
        return data


def _ratio(matched: int, compared: int) -> float:
    if compared <= 0:
        return 0.0
    return max(0.0, min(1.0, matched / compared))


def _sample(items: Sequence[Any], limit: int) -> list[Any]:
    if len(items) <= limit:
        return list(items)
    step = len(items) / float(limit)
    return [items[int(i * step)] for i in range(limit)]


def _collect_timestamp_anchors(result: TSAnalysisResult) -> dict[str, list[float]]:
    anchors: dict[str, list[float]] = {}
    for pid, samples in result.timestamp_samples.items():
        stats = result.pid_stats.get(pid)
        kind = stats.stream_kind if stats is not None and stats.stream_kind in ("audio", "video") else "unknown"
        values = anchors.setdefault(kind, [])
        for sample in samples:
            if sample.pts_seconds is not None:
                values.append(float(sample.pts_seconds))
    if not any(anchors.values()):
        for pcr_list in result.pcr_samples.values():
            values = anchors.setdefault("pcr", [])
            for sample in pcr_list:
                seconds = sample.get("unwrapped_seconds")
                if seconds is not None:
                    values.append(float(seconds))
    return {kind: sorted(set(round(v, 6) for v in values)) for kind, values in anchors.items()}


def _linear_fit(xs: Sequence[float], ys: Sequence[float]) -> tuple[float, float] | None:
    n = len(xs)
    if n < 2:
        return None
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom <= 1e-12:
        return None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=False)) / denom
    intercept = mean_y - slope * mean_x
    return slope, intercept


def _timestamp_consensus(
    anchors_a: dict[str, list[float]],
    anchors_b: dict[str, list[float]],
    *,
    tolerance_s: float,
    min_anchors: int,
    match_ratio: float,
    max_anchor_pairs: int = 128,
) -> dict[str, Any]:
    """Find an offset (and optional linear drift) without assuming timestamp equality."""
    reasons: list[str] = []
    warnings: list[str] = []
    kinds = sorted(set(anchors_a) & set(anchors_b))
    usable_a = [(k, v) for k in kinds for v in anchors_a[k]]
    usable_b = [(k, v) for k in kinds for v in anchors_b[k]]
    if not usable_a or not usable_b:
        return {
            "conclusive": False,
            "quality": AlignmentQuality.INCONCLUSIVE,
            "time_offset_s": None,
            "matched_anchors": 0,
            "compared_anchors": max(len(usable_a), len(usable_b)),
            "confidence": 0.0,
            "max_residual_s": None,
            "drift_ratio": None,
            "reasons": ["No comparable PTS/PCR timestamp anchors were found"],
            "warnings": warnings,
            "details": {"common_kinds": kinds},
        }
    sample_a = _sample(usable_a, max_anchor_pairs)
    sample_b = _sample(usable_b, max_anchor_pairs)
    candidates: dict[int, float] = {}
    bin_width = max(1e-6, tolerance_s)
    for kind_a, time_a in sample_a:
        for kind_b, time_b in sample_b:
            if kind_a != kind_b:
                continue
            diff = time_b - time_a
            key = int(round(diff / bin_width))
            candidates[key] = candidates.get(key, 0) + 1
    if not candidates:
        return {
            "conclusive": False,
            "quality": AlignmentQuality.INCONCLUSIVE,
            "time_offset_s": None,
            "matched_anchors": 0,
            "compared_anchors": len(usable_a),
            "confidence": 0.0,
            "max_residual_s": None,
            "drift_ratio": None,
            "reasons": ["No timestamp anchors shared a common media kind"],
            "warnings": warnings,
            "details": {"common_kinds": kinds},
        }
    top_bins = sorted(candidates.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
    best: dict[str, Any] | None = None
    best_score: tuple[int, float] | None = None
    for bin_key, _count in top_bins:
        initial_offset = bin_key * bin_width
        current_offset = initial_offset
        slope = 1.0
        matched_pairs: list[tuple[float, float]] = []
        residual = tolerance_s * 2.0
        for _iteration in range(3):
            matched_pairs = []
            for kind, time_a in usable_a:
                b_values = anchors_b.get(kind, [])
                if not b_values:
                    continue
                predicted = slope * time_a + current_offset
                nearest = min(b_values, key=lambda value: abs(value - predicted))
                if abs(nearest - predicted) <= tolerance_s * 2.0:
                    matched_pairs.append((time_a, nearest))
            if not matched_pairs:
                break
            xs = [p[0] for p in matched_pairs]
            ys = [p[1] for p in matched_pairs]
            fit = _linear_fit(xs, ys)
            if fit is None:
                break
            slope, current_offset = fit
            residuals = [abs(y - (slope * x + current_offset)) for x, y in matched_pairs]
            residual = max(residuals) if residuals else 0.0
        matched = len(matched_pairs)
        result = {
            "matched_anchors": matched,
            "compared_anchors": max(len(usable_a), len(usable_b)),
            "time_offset_s": current_offset,
            "drift_ratio": slope - 1.0,
            "max_residual_s": residual,
            "pairs": matched_pairs,
        }
        score = (int(result["matched_anchors"]), -float(result["max_residual_s"] if result["max_residual_s"] is not None else 1e9))
        if best is None or best_score is None or score > best_score:
            best = result
            best_score = score
    assert best is not None
    matched = int(best["matched_anchors"])
    compared = int(best["compared_anchors"])
    ratio = _ratio(matched, compared)
    residual = float(best["max_residual_s"] or 0.0)
    drift = float(best["drift_ratio"] or 0.0)
    if matched < min_anchors:
        reasons.append(
            f"Only {matched} timestamp anchor(s) matched (minimum {min_anchors}); "
            "timestamps may be restamped, shifted, or from unrelated content"
        )
    if ratio < match_ratio:
        reasons.append(
            f"Timestamp anchor match ratio {ratio:.2f} is below {match_ratio:.2f}; "
            "the captures are not reliably comparable by timestamp"
        )
    if matched and residual > tolerance_s * 2.0:
        reasons.append(
            f"Timestamp fit residual {residual:.3f}s exceeds tolerance {tolerance_s:.3f}s; "
            "clock drift or discontinuity may be present"
        )
    if matched and abs(drift) > 0.05:
        reasons.append(
            f"Estimated timestamp rate differs by {drift * 100:.1f}%; this is too large to trust "
            "as clock drift and likely indicates unrelated or heavily restamped timelines"
        )
    conclusive = not reasons
    if abs(drift) > 0.005:
        warnings.append(
            f"Estimated linear clock drift is {drift * 100:.2f}%; event-to-event time mapping may be approximate"
        )
    if not conclusive:
        quality = AlignmentQuality.INCONCLUSIVE
        confidence = 0.0
    else:
        base = min(1.0, max(0.35, ratio * 0.75 + min(0.25, matched / 100.0)))
        if residual > tolerance_s:
            base *= 0.8
        if abs(drift) > 0.005:
            quality = AlignmentQuality.APPROXIMATE
            base *= 0.75
        else:
            quality = AlignmentQuality.TIMESTAMP_ALIGNED
        confidence = max(0.0, min(1.0, base))
    return {
        "conclusive": conclusive,
        "quality": quality if conclusive else AlignmentQuality.INCONCLUSIVE,
        "time_offset_s": best["time_offset_s"] if conclusive else None,
        "matched_anchors": matched,
        "compared_anchors": compared,
        "confidence": confidence,
        "max_residual_s": residual,
        "drift_ratio": drift if conclusive else None,
        "reasons": reasons,
        "warnings": warnings,
        "details": {"common_kinds": kinds, "match_ratio": ratio},
    }


def align_ts_timestamps(
    a: TSAnalysisResult,
    b: TSAnalysisResult,
    *,
    capture_a_id: str = "capture_a",
    capture_b_id: str = "capture_b",
    tolerance_s: float = DEFAULT_TIMESTAMP_TOLERANCE_S,
    min_anchors: int = DEFAULT_TIMESTAMP_MIN_ANCHORS,
    match_ratio: float = DEFAULT_TIMESTAMP_MATCH_RATIO,
) -> AlignmentResult:
    consensus = _timestamp_consensus(
        _collect_timestamp_anchors(a),
        _collect_timestamp_anchors(b),
        tolerance_s=tolerance_s,
        min_anchors=min_anchors,
        match_ratio=match_ratio,
    )
    quality = consensus["quality"]
    return AlignmentResult(
        capture_a_id=capture_a_id,
        capture_b_id=capture_b_id,
        method="mpegts_timestamp_anchors",
        quality=quality,
        time_offset_s=consensus["time_offset_s"],
        matched_anchors=consensus["matched_anchors"],
        compared_anchors=consensus["compared_anchors"],
        confidence=consensus["confidence"],
        max_residual_s=consensus["max_residual_s"],
        drift_ratio=consensus["drift_ratio"],
        reasons=consensus["reasons"],
        warnings=consensus["warnings"],
        details=consensus["details"],
    )


def _unique_payload_anchors(a: TSAnalysisResult) -> dict[str, int]:
    counts: dict[str, int] = {}
    first_index: dict[str, int] = {}
    for fp in a.packet_fingerprints:
        if fp.pusi or not fp.payload_hash:
            continue
        counts[fp.payload_hash] = counts.get(fp.payload_hash, 0) + 1
        first_index.setdefault(fp.payload_hash, fp.packet_index)
    return {h: first_index[h] for h, c in counts.items() if c == 1}


def align_ts_packets(
    a: TSAnalysisResult,
    b: TSAnalysisResult,
    *,
    capture_a_id: str = "capture_a",
    capture_b_id: str = "capture_b",
    min_anchors: int = DEFAULT_PACKET_MIN_ANCHORS,
    match_ratio: float = DEFAULT_PACKET_MATCH_RATIO,
) -> AlignmentResult:
    """Align TS payload packets ignoring PID and continuity-counter rewrites."""
    anchors_a = _unique_payload_anchors(a)
    anchors_b = _unique_payload_anchors(b)
    shared = sorted(set(anchors_a) & set(anchors_b))
    compared = min(len(anchors_a), len(anchors_b))
    reasons: list[str] = []
    warnings: list[str] = [
        "Packet alignment matches unique payload fingerprints only; PID changes and "
        "continuity-counter rewriting are ignored, but remuxing or transcoding can change payloads"
    ]
    if compared == 0:
        reasons.append("No unique payload-bearing continuation packets were available in both captures")
        return AlignmentResult(
            capture_a_id=capture_a_id,
            capture_b_id=capture_b_id,
            method="mpegts_payload_fingerprints",
            quality=AlignmentQuality.INCONCLUSIVE,
            compared_anchors=0,
            reasons=reasons,
            warnings=warnings,
            details={"shared_payload_hashes": 0},
        )
    votes: dict[int, int] = {}
    for payload_hash in shared:
        offset = anchors_b[payload_hash] - anchors_a[payload_hash]
        votes[offset] = votes.get(offset, 0) + 1
    if not votes:
        reasons.append(
            "No matching unique payload fingerprints were found between the captures; "
            "streams may be remuxed, transcoded, or unrelated"
        )
        return AlignmentResult(
            capture_a_id=capture_a_id,
            capture_b_id=capture_b_id,
            method="mpegts_payload_fingerprints",
            quality=AlignmentQuality.INCONCLUSIVE,
            matched_anchors=0,
            compared_anchors=compared,
            reasons=reasons,
            warnings=warnings,
            details={"shared_payload_hashes": 0},
        )
    best_offset, matched = max(votes.items(), key=lambda kv: (kv[1], -abs(kv[0])))
    ratio = _ratio(matched, compared)
    if matched < min_anchors:
        reasons.append(
            f"Only {matched} payload fingerprint pair(s) matched (minimum {min_anchors}); "
            "packet-level identity cannot be established"
        )
    if ratio < match_ratio:
        reasons.append(
            f"Payload fingerprint match ratio {ratio:.2f} is below {match_ratio:.2f}; "
            "streams may be remuxed, transcoded, or unrelated"
        )
    if reasons:
        return AlignmentResult(
            capture_a_id=capture_a_id,
            capture_b_id=capture_b_id,
            method="mpegts_payload_fingerprints",
            quality=AlignmentQuality.INCONCLUSIVE,
            packet_offset=best_offset,
            matched_anchors=matched,
            compared_anchors=compared,
            confidence=0.0,
            reasons=reasons,
            warnings=warnings,
            details={"shared_payload_hashes": len(shared), "match_ratio": ratio, "offset_votes": len(votes)},
        )
    confidence = min(0.95, 0.35 + ratio * 0.6 + min(0.1, matched / 200.0))
    return AlignmentResult(
        capture_a_id=capture_a_id,
        capture_b_id=capture_b_id,
        method="mpegts_payload_fingerprints",
        quality=AlignmentQuality.PACKET_ALIGNED,
        packet_offset=best_offset,
        matched_anchors=matched,
        compared_anchors=compared,
        confidence=max(0.0, min(1.0, confidence)),
        reasons=[],
        warnings=warnings,
        details={
            "shared_payload_hashes": len(shared),
            "match_ratio": ratio,
            "offset_votes": len(votes),
            "offset_votes_consistent": votes[best_offset],
        },
    )


def align_ts_results(
    a: TSAnalysisResult,
    b: TSAnalysisResult,
    *,
    capture_a_id: str = "capture_a",
    capture_b_id: str = "capture_b",
    timestamp_tolerance_s: float = DEFAULT_TIMESTAMP_TOLERANCE_S,
    min_packet_anchors: int = DEFAULT_PACKET_MIN_ANCHORS,
    min_timestamp_anchors: int = DEFAULT_TIMESTAMP_MIN_ANCHORS,
) -> AlignmentResult:
    """Combine payload and timestamp alignment, never assuming remuxed packets are identical."""
    packets = align_ts_packets(
        a, b, capture_a_id=capture_a_id, capture_b_id=capture_b_id,
        min_anchors=min_packet_anchors,
    )
    timestamps = align_ts_timestamps(
        a, b, capture_a_id=capture_a_id, capture_b_id=capture_b_id,
        tolerance_s=timestamp_tolerance_s, min_anchors=min_timestamp_anchors,
    )
    if packets.quality == AlignmentQuality.PACKET_ALIGNED:
        result = packets
        if timestamps.time_offset_s is not None or timestamps.quality != AlignmentQuality.INCONCLUSIVE:
            result.time_offset_s = timestamps.time_offset_s
            result.drift_ratio = timestamps.drift_ratio
            result.max_residual_s = timestamps.max_residual_s
            result.warnings.extend(timestamps.warnings)
            result.details["timestamp_alignment"] = {
                "quality": timestamps.quality.value,
                "matched_anchors": timestamps.matched_anchors,
                "time_offset_s": timestamps.time_offset_s,
                "drift_ratio": timestamps.drift_ratio,
            }
        else:
            result.warnings.append(
                "Packet payloads align, but timestamp alignment was inconclusive; "
                "media-time event windows cannot be shifted reliably"
            )
            result.warnings.extend(timestamps.reasons)
        result.method = "mpegts_payload_fingerprints+timestamp_anchors"
        return result
    if timestamps.quality != AlignmentQuality.INCONCLUSIVE:
        result = timestamps
        result.warnings.extend(packets.warnings)
        result.details["payload_alignment"] = {
            "quality": packets.quality.value,
            "matched_anchors": packets.matched_anchors,
            "reasons": packets.reasons,
        }
        if packets.matched_anchors == 0:
            result.warnings.append(
                "No payload fingerprints matched; captures are aligned by timestamp only and "
                "packet identity is not assumed"
            )
        return result
    combined = AlignmentResult(
        capture_a_id=capture_a_id,
        capture_b_id=capture_b_id,
        method="mpegts_payload_fingerprints+timestamp_anchors",
        quality=AlignmentQuality.INCONCLUSIVE,
        packet_offset=packets.packet_offset,
        matched_anchors=max(packets.matched_anchors, timestamps.matched_anchors),
        compared_anchors=max(packets.compared_anchors, timestamps.compared_anchors),
        confidence=0.0,
        reasons=[*(f"payload: {r}" for r in packets.reasons), *(f"timestamps: {r}" for r in timestamps.reasons)],
        warnings=sorted(set(packets.warnings + timestamps.warnings)),
        details={
            "payload_alignment": {
                "matched_anchors": packets.matched_anchors,
                "compared_anchors": packets.compared_anchors,
                "match_ratio": packets.details.get("match_ratio"),
            },
            "timestamp_alignment": {
                "matched_anchors": timestamps.matched_anchors,
                "compared_anchors": timestamps.compared_anchors,
                "match_ratio": timestamps.details.get("match_ratio"),
            },
        },
    )
    return combined


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def align_segment_lists(
    a: Iterable[Any],
    b: Iterable[Any],
    *,
    capture_a_id: str = "capture_a",
    capture_b_id: str = "capture_b",
    min_anchors: int = DEFAULT_SEGMENT_MIN_ANCHORS,
    tolerance_s: float = 0.25,
    require_hash_match: bool = False,
) -> AlignmentResult:
    """Align HLS/DASH segments by identity, sequence/timeline, and hashes when comparable."""
    segments_a = list(a)
    segments_b = list(b)
    warnings = [
        "Segment identity does not imply byte-identical payloads across remuxing or transcoding"
    ]
    reasons: list[str] = []
    matched_hashes: list[tuple[Any, Any]] = []
    if not require_hash_match:
        hashes_b: dict[str, list[Any]] = {}
        for seg in segments_b:
            digest = _field(seg, "sha256")
            if digest:
                hashes_b.setdefault(str(digest), []).append(seg)
        seen: set[str] = set()
        for seg in segments_a:
            digest = _field(seg, "sha256")
            if digest and str(digest) in hashes_b and str(digest) not in seen:
                seen.add(str(digest))
                matched_hashes.append((seg, hashes_b[str(digest)][0]))
    hashes_available = any(_field(s, "sha256") for s in segments_a) and any(
        _field(s, "sha256") for s in segments_b
    )
    if matched_hashes:
        offsets = []
        for seg_a, seg_b in matched_hashes:
            start_a = _field(seg_a, "start_time")
            start_b = _field(seg_b, "start_time")
            if start_a is not None and start_b is not None:
                offsets.append(float(start_b) - float(start_a))
        offset = None
        residual = None
        if offsets:
            offsets.sort()
            offset = offsets[len(offsets) // 2]
            residual = max(abs(o - offset) for o in offsets)
            if residual > tolerance_s:
                reasons.append(
                    f"Matched segment start-time offsets vary by up to {residual:.3f}s "
                    f"(tolerance {tolerance_s:.3f}s)"
                )
        if len(matched_hashes) < min_anchors:
            reasons.append(
                f"Only {len(matched_hashes)} byte-identical segment(s) matched (minimum {min_anchors})"
            )
        compared = max(len(segments_a), len(segments_b))
        if reasons:
            return AlignmentResult(
                capture_a_id=capture_a_id, capture_b_id=capture_b_id,
                method="segment_hash_identity", quality=AlignmentQuality.INCONCLUSIVE,
                matched_anchors=len(matched_hashes), compared_anchors=compared,
                confidence=0.0, reasons=reasons, warnings=warnings,
                details={"hash_matches": len(matched_hashes)},
            )
        confidence = min(1.0, 0.5 + 0.5 * _ratio(len(matched_hashes), compared))
        return AlignmentResult(
            capture_a_id=capture_a_id, capture_b_id=capture_b_id,
            method="segment_hash_identity", quality=AlignmentQuality.PACKET_ALIGNED,
            time_offset_s=offset, matched_anchors=len(matched_hashes),
            compared_anchors=compared, confidence=confidence,
            max_residual_s=residual, reasons=[], warnings=warnings,
            details={
                "hash_matches": len(matched_hashes),
                "hash_match_ratio": _ratio(len(matched_hashes), compared),
                "note": "byte-identical segments were matched by SHA-256",
            },
        )
    if require_hash_match:
        reasons.append("No matching segment SHA-256 hashes were found")
        return AlignmentResult(
            capture_a_id=capture_a_id, capture_b_id=capture_b_id,
            method="segment_hash_identity", quality=AlignmentQuality.INCONCLUSIVE,
            matched_anchors=0, compared_anchors=max(len(segments_a), len(segments_b)),
            confidence=0.0, reasons=reasons, warnings=warnings,
            details={"hash_matches": 0},
        )
    if hashes_available:
        warnings.append(
            "Segment SHA-256 hashes did not match; falling back to sequence/timeline identity "
            "without assuming byte-identical payloads"
        )
    seq_a = {int(_field(s, "sequence")): s for s in segments_a if _field(s, "sequence") is not None}
    seq_b = {int(_field(s, "sequence")): s for s in segments_b if _field(s, "sequence") is not None}
    shared = sorted(set(seq_a) & set(seq_b))
    compared = max(len(seq_a), len(seq_b))
    if not shared:
        reasons.append(
            "No shared segment sequence numbers or matching hashes were found; "
            "segment alignment is inconclusive"
        )
        return AlignmentResult(
            capture_a_id=capture_a_id, capture_b_id=capture_b_id,
            method="segment_sequence_timeline", quality=AlignmentQuality.INCONCLUSIVE,
            matched_anchors=0, compared_anchors=compared, confidence=0.0,
            reasons=reasons, warnings=warnings,
            details={"hash_matches": 0, "sequence_matches": 0},
        )
    offsets = []
    duration_diffs = []
    for seq in shared:
        seg_a, seg_b = seq_a[seq], seq_b[seq]
        start_a, start_b = _field(seg_a, "start_time"), _field(seg_b, "start_time")
        if start_a is not None and start_b is not None:
            offsets.append(float(start_b) - float(start_a))
        dur_a, dur_b = _field(seg_a, "duration"), _field(seg_b, "duration")
        if dur_a is not None and dur_b is not None:
            duration_diffs.append(abs(float(dur_b) - float(dur_a)))
    offset = residual = None
    if offsets:
        offsets.sort()
        offset = offsets[len(offsets) // 2]
        residual = max(abs(o - offset) for o in offsets)
        if residual > tolerance_s:
            reasons.append(
                f"Shared segment start-time offsets vary by up to {residual:.3f}s "
                f"(tolerance {tolerance_s:.3f}s)"
            )
    if duration_diffs and max(duration_diffs) > tolerance_s:
        warnings.append(
            f"Segment durations differ by up to {max(duration_diffs):.3f}s; timing may be approximate"
        )
    if len(shared) < min_anchors:
        reasons.append(
            f"Only {len(shared)} shared segment sequence(s) were found (minimum {min_anchors})"
        )
    ratio = _ratio(len(shared), compared)
    if ratio < 0.35:
        reasons.append(
            f"Shared segment sequence ratio {ratio:.2f} is below 0.35; playlists may not cover the same timeline"
        )
    if reasons:
        return AlignmentResult(
            capture_a_id=capture_a_id, capture_b_id=capture_b_id,
            method="segment_sequence_timeline", quality=AlignmentQuality.INCONCLUSIVE,
            time_offset_s=offset, matched_anchors=len(shared), compared_anchors=compared,
            confidence=0.0, reasons=reasons, warnings=warnings,
            details={"sequence_matches": len(shared), "match_ratio": ratio},
        )
    quality = AlignmentQuality.TIMESTAMP_ALIGNED if offset is not None else AlignmentQuality.APPROXIMATE
    confidence = min(0.85, 0.4 + 0.45 * ratio)
    if offset is None:
        confidence *= 0.8
    warnings.append(
        "Segments are aligned by sequence identity; payload identity was not verified"
    )
    return AlignmentResult(
        capture_a_id=capture_a_id, capture_b_id=capture_b_id,
        method="segment_sequence_timeline", quality=quality,
        time_offset_s=offset, matched_anchors=len(shared), compared_anchors=compared,
        confidence=confidence, max_residual_s=residual, reasons=[], warnings=warnings,
        details={"sequence_matches": len(shared), "match_ratio": ratio},
    )


def align_hls_segments(
    a: Iterable[Any],
    b: Iterable[Any],
    *,
    capture_a_id: str = "capture_a",
    capture_b_id: str = "capture_b",
    min_anchors: int = DEFAULT_SEGMENT_MIN_ANCHORS,
    tolerance_s: float = 0.25,
    require_hash_match: bool = False,
) -> AlignmentResult:
    """Convenience wrapper for HLS segment alignment (DASH uses the same descriptor shape)."""
    return align_segment_lists(
        a, b, capture_a_id=capture_a_id, capture_b_id=capture_b_id,
        min_anchors=min_anchors, tolerance_s=tolerance_s,
        require_hash_match=require_hash_match,
    )


def align_rtp_packets(
    a: Iterable[Any],
    b: Iterable[Any],
    *,
    capture_a_id: str = "capture_a",
    capture_b_id: str = "capture_b",
    min_anchors: int = DEFAULT_RTP_MIN_ANCHORS,
    match_ratio: float = DEFAULT_TIMESTAMP_MATCH_RATIO,
    tolerance_s: float = DEFAULT_TIMESTAMP_TOLERANCE_S,
) -> AlignmentResult:
    """Align RTP packet descriptors by sequence/timestamp/SSRC without assuming same SSRC."""
    packets_a = list(a)
    packets_b = list(b)
    warnings: list[str] = []
    reasons: list[str] = []
    ssrcs_a = {int(_field(p, "ssrc")) for p in packets_a if _field(p, "ssrc") is not None}
    ssrcs_b = {int(_field(p, "ssrc")) for p in packets_b if _field(p, "ssrc") is not None}
    if ssrcs_a and ssrcs_b and ssrcs_a.isdisjoint(ssrcs_b):
        warnings.append("RTP SSRC differs between captures; alignment uses sequence and timestamp patterns")
    if not packets_a or not packets_b:
        reasons.append("No RTP packet descriptors were supplied for one or both captures")
        return AlignmentResult(
            capture_a_id=capture_a_id, capture_b_id=capture_b_id,
            method="rtp_sequence_timestamp", quality=AlignmentQuality.INCONCLUSIVE,
            compared_anchors=max(len(packets_a), len(packets_b)), confidence=0.0,
            reasons=reasons, warnings=warnings,
        )
    seq_a = [int(_field(p, "sequence_number")) & 0xFFFF for p in packets_a if _field(p, "sequence_number") is not None]
    seq_b = [int(_field(p, "sequence_number")) & 0xFFFF for p in packets_b if _field(p, "sequence_number") is not None]
    compared = min(len(seq_a), len(seq_b))
    if len(seq_a) < min_anchors or len(seq_b) < min_anchors:
        reasons.append(
            f"Too few RTP sequence numbers (capture A={len(seq_a)}, B={len(seq_b)}; minimum {min_anchors})"
        )
        return AlignmentResult(
            capture_a_id=capture_a_id, capture_b_id=capture_b_id,
            method="rtp_sequence_timestamp", quality=AlignmentQuality.INCONCLUSIVE,
            compared_anchors=compared, confidence=0.0, reasons=reasons, warnings=warnings,
        )
    seq_offset = ((seq_b[0] - seq_a[0] + 0x8000) % 0x10000) - 0x8000
    # Match sequence numbers modulo 2^16 so wrap-around and a missing prefix are handled.
    index_b = {seq: idx for idx, seq in enumerate(seq_b)}
    matched_seq = []
    for idx_a, seq in enumerate(seq_a):
        mapped = (seq + seq_offset) & 0xFFFF
        idx_b = index_b.get(mapped)
        if idx_b is not None:
            matched_seq.append((idx_a, mapped, idx_b))
    ratio = _ratio(len(matched_seq), compared)
    if len(matched_seq) < min_anchors:
        reasons.append(
            f"Only {len(matched_seq)} RTP sequence anchors matched (minimum {min_anchors})"
        )
    if ratio < match_ratio:
        reasons.append(
            f"RTP sequence match ratio {ratio:.2f} is below {match_ratio:.2f}; "
            "packet order or sequence ranges may differ"
        )
    pair_times = []
    timestamp_diffs: list[int] = []
    for idx_a, _mapped, idx_b in matched_seq:
        p_a, p_b = packets_a[idx_a], packets_b[idx_b]
        ts_a = _field(p_a, "timestamp")
        ts_b = _field(p_b, "timestamp")
        if ts_a is not None and ts_b is not None:
            timestamp_diffs.append((int(ts_b) - int(ts_a)) & 0xFFFFFFFF)
        arrival_a = _field(p_a, "arrival_time")
        arrival_b = _field(p_b, "arrival_time")
        if arrival_a is not None and arrival_b is not None:
            pair_times.append((float(arrival_a), float(arrival_b)))
    if timestamp_diffs:
        baseline = timestamp_diffs[0]
        inconsistent = sum(
            1
            for diff in timestamp_diffs
            if abs(((diff - baseline + 0x80000000) & 0xFFFFFFFF) - 0x80000000) > 2
        )
        if inconsistent > max(1, len(timestamp_diffs) // 5):
            reasons.append(
                f"RTP timestamp offset was inconsistent for {inconsistent} of {len(timestamp_diffs)} "
                "sequence anchors; timestamps may be restamped or captures may not represent the same packets"
            )
    offset = residual = None
    if pair_times:
        offsets = sorted(b - a for a, b in pair_times)
        offset = offsets[len(offsets) // 2]
        residual = max(abs(o - offset) for o in offsets)
        if residual > tolerance_s:
            warnings.append(
                f"RTP arrival-time offset varies by up to {residual:.3f}s; capture clocks may be unsynchronized or packets reordered"
            )
    if reasons:
        return AlignmentResult(
            capture_a_id=capture_a_id, capture_b_id=capture_b_id,
            method="rtp_sequence_timestamp", quality=AlignmentQuality.INCONCLUSIVE,
            packet_offset=seq_offset, time_offset_s=offset,
            matched_anchors=len(matched_seq), compared_anchors=compared,
            confidence=0.0, reasons=reasons, warnings=warnings,
            details={"sequence_match_ratio": ratio, "matched_sequence_anchors": len(matched_seq)},
        )
    confidence = min(0.9, 0.4 + 0.5 * ratio)
    return AlignmentResult(
        capture_a_id=capture_a_id, capture_b_id=capture_b_id,
        method="rtp_sequence_timestamp", quality=AlignmentQuality.TIMESTAMP_ALIGNED,
        packet_offset=seq_offset, time_offset_s=offset,
        matched_anchors=len(matched_seq), compared_anchors=compared,
        confidence=confidence, max_residual_s=residual, reasons=[], warnings=warnings,
        details={"sequence_match_ratio": ratio, "matched_sequence_anchors": len(matched_seq)},
    )


def align_media_timelines(
    a: Iterable[Any],
    b: Iterable[Any],
    *,
    capture_a_id: str = "capture_a",
    capture_b_id: str = "capture_b",
    tolerance_s: float = DEFAULT_TIMESTAMP_TOLERANCE_S,
    min_anchors: int = DEFAULT_TIMESTAMP_MIN_ANCHORS,
    match_ratio: float = DEFAULT_TIMESTAMP_MATCH_RATIO,
) -> AlignmentResult:
    """Media-level fallback: align by stream-kind + presentation timestamps only."""
    def group(items: Iterable[Any]) -> dict[str, list[float]]:
        result: dict[str, list[float]] = {}
        for item in items:
            kind = str(_field(item, "kind", "media"))
            pts = _field(item, "pts_seconds")
            if pts is None:
                pts = _field(item, "pts")
            if pts is not None:
                result.setdefault(kind, []).append(float(pts))
        return {k: sorted(set(round(v, 6) for v in vals)) for k, vals in result.items()}

    consensus = _timestamp_consensus(
        group(a), group(b), tolerance_s=tolerance_s, min_anchors=min_anchors, match_ratio=match_ratio
    )
    quality = consensus["quality"]
    result = AlignmentResult(
        capture_a_id=capture_a_id,
        capture_b_id=capture_b_id,
        method="media_timeline_fallback",
        quality=quality,
        time_offset_s=consensus["time_offset_s"],
        matched_anchors=consensus["matched_anchors"],
        compared_anchors=consensus["compared_anchors"],
        confidence=consensus["confidence"],
        max_residual_s=consensus["max_residual_s"],
        drift_ratio=consensus["drift_ratio"],
        reasons=consensus["reasons"],
        warnings=[
            *consensus["warnings"],
            "Media timestamp alignment does not prove packet identity; remuxing or timestamp restamping can make captures non-comparable",
        ],
        details=consensus["details"],
    )
    return result
