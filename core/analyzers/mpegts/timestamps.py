from __future__ import annotations

from dataclasses import dataclass, field

from core.analyzers.mpegts.packet_parser import PCRSample
from core.analyzers.mpegts.pes import PESHeader

PTS_MAX = 1 << 33
PTS_HALF = 1 << 32
PTS_CLOCK_HZ = 90_000.0
PCR_CLOCK_HZ = 27_000_000.0
PCR_PERIOD_TICKS = (1 << 33) * 300

AUDIO_STREAM_TYPES = {0x03, 0x04, 0x0F, 0x11, 0x1C, 0x81, 0x83, 0x84, 0x87}
VIDEO_STREAM_TYPES = {0x01, 0x02, 0x10, 0x1B, 0x24, 0x42, 0x80, 0xD1, 0xEA}


def classify_stream_type(stream_type: int | None) -> str:
    if stream_type is None:
        return "unknown"
    if stream_type in VIDEO_STREAM_TYPES:
        return "video"
    if stream_type in AUDIO_STREAM_TYPES:
        return "audio"
    if stream_type in (0x06, 0x05):
        return "data_or_private"
    return "unknown"


@dataclass
class TimestampConfig:
    pts_gap_seconds: float = 0.5
    pcr_gap_seconds: float = 1.0
    av_offset_tolerance_seconds: float = 0.5
    dts_after_pts_tolerance_seconds: float = 0.1
    av_offset_cooldown_seconds: float = 2.0
    max_issues: int = 2000
    max_samples_per_pid: int = 2000
    max_pcr_samples: int = 2000


@dataclass
class TimestampIssue:
    kind: str  # pts_gap | pts_backward | pts_wrap | dts_after_pts | pcr_gap | pcr_backward | av_offset
    pid: int
    offset: int | None
    packet_index: int | None
    previous_raw: int | None
    current_raw: int | None
    previous_seconds: float | None
    current_seconds: float | None
    delta_seconds: float | None
    detail: str
    stream_kind: str = "unknown"
    extra: dict = field(default_factory=dict)


@dataclass
class TimestampSample:
    pts_raw: int | None
    pts_seconds: float | None
    dts_raw: int | None
    dts_seconds: float | None
    offset: int
    packet_index: int

    def to_dict(self) -> dict:
        return {
            "pts_raw": self.pts_raw,
            "pts_seconds": self.pts_seconds,
            "dts_raw": self.dts_raw,
            "dts_seconds": self.dts_seconds,
            "offset": self.offset,
            "packet_index": self.packet_index,
        }


class _Unwrapper:
    """Unwraps 33-bit PTS/DTS or 42-bit PCR values while detecting backward jumps."""

    def __init__(self, modulus: int, half: int, ticks_per_second: float) -> None:
        self.modulus = modulus
        self.half = half
        self.ticks_per_second = ticks_per_second
        self.wrap_count = 0
        self.last_raw: int | None = None
        self.last_unwrapped: int | None = None

    def reset(self) -> None:
        self.wrap_count = 0
        self.last_raw = None
        self.last_unwrapped = None

    def update(self, raw: int) -> tuple[float, str | None]:
        """Returns (delta_seconds relative to previous, kind of transition or None)."""
        if self.last_raw is None:
            self.last_raw = raw
            self.last_unwrapped = raw
            return 0.0, None
        if raw < self.last_raw:
            backward = self.last_raw - raw
            if backward > self.half:
                self.wrap_count += 1
                new_unwrapped = raw + self.wrap_count * self.modulus
                self.last_raw = raw
                self.last_unwrapped = new_unwrapped
                delta = (new_unwrapped - (new_unwrapped - (self.modulus - backward))) / self.ticks_per_second
                return delta, "wrap"
            # Backward jump without wrap.
            delta = (raw - self.last_raw) / self.ticks_per_second
            self.last_raw = raw
            new_unwrapped = raw + self.wrap_count * self.modulus
            self.last_unwrapped = new_unwrapped
            return delta, "backward"
        new_unwrapped = raw + self.wrap_count * self.modulus
        delta = (new_unwrapped - self.last_unwrapped) / self.ticks_per_second
        self.last_raw = raw
        self.last_unwrapped = new_unwrapped
        return delta, None

    @property
    def current_seconds(self) -> float | None:
        if self.last_unwrapped is None:
            return None
        return self.last_unwrapped / self.ticks_per_second


class TimestampAnalyzer:
    """Analyzes PTS/DTS/PCR progression, wraparound, gaps, backward movement and A/V offset."""

    def __init__(self, config: TimestampConfig | None = None) -> None:
        self.config = config or TimestampConfig()
        self._pts_unwrappers: dict[int, _Unwrapper] = {}
        self._dts_unwrappers: dict[int, _Unwrapper] = {}
        self._pcr_unwrappers: dict[int, _Unwrapper] = {}
        self._pid_kind: dict[int, str] = {}
        self._last_av_offset: float | None = None
        self._last_av_offset_emit_seconds: float | None = None
        self.issues: list[TimestampIssue] = []
        self.issues_dropped = 0
        self.samples: dict[int, list[TimestampSample]] = {}
        self.pcr_samples: dict[int, list[dict]] = {}
        self.pts_seen: dict[int, int] = {}
        self.pcr_seen: dict[int, int] = {}
        self.wrap_counts: dict[int, int] = {}
        self.stats = {
            "pts_gap_events": 0,
            "pts_backward_events": 0,
            "pts_wrap_events": 0,
            "dts_after_pts_events": 0,
            "pcr_gap_events": 0,
            "pcr_backward_events": 0,
            "av_offset_events": 0,
            "max_pts_gap_seconds": 0.0,
            "max_pcr_gap_seconds": 0.0,
            "max_abs_av_offset_seconds": 0.0,
        }

    def _record(self, issue: TimestampIssue) -> None:
        if len(self.issues) < self.config.max_issues:
            self.issues.append(issue)
        else:
            self.issues_dropped += 1
        stats_map = {
            "pts_gap": "pts_gap_events",
            "pts_backward": "pts_backward_events",
            "pts_wrap": "pts_wrap_events",
            "dts_after_pts": "dts_after_pts_events",
            "pcr_gap": "pcr_gap_events",
            "pcr_backward": "pcr_backward_events",
            "av_offset": "av_offset_events",
        }
        key = stats_map.get(issue.kind)
        if key:
            self.stats[key] += 1
        if issue.kind == "pts_gap" and issue.delta_seconds is not None:
            self.stats["max_pts_gap_seconds"] = max(self.stats["max_pts_gap_seconds"], issue.delta_seconds)
        if issue.kind == "pcr_gap" and issue.delta_seconds is not None:
            self.stats["max_pcr_gap_seconds"] = max(self.stats["max_pcr_gap_seconds"], issue.delta_seconds)
        if issue.kind == "av_offset" and issue.delta_seconds is not None:
            self.stats["max_abs_av_offset_seconds"] = max(self.stats["max_abs_av_offset_seconds"], abs(issue.delta_seconds))

    def set_stream_types(self, stream_type_by_pid: dict[int, int]) -> None:
        for pid, stream_type in stream_type_by_pid.items():
            self._pid_kind[pid] = classify_stream_type(stream_type)

    def reset_pid(self, pid: int) -> None:
        self._pts_unwrappers.pop(pid, None)
        self._dts_unwrappers.pop(pid, None)
        self._pcr_unwrappers.pop(pid, None)

    def feed_pcr(self, pid: int, pcr: PCRSample, offset: int | None = None, packet_index: int | None = None) -> None:
        self.pcr_seen[pid] = self.pcr_seen.get(pid, 0) + 1
        unwrapper = self._pcr_unwrappers.get(pid)
        if unwrapper is None:
            unwrapper = _Unwrapper(PCR_PERIOD_TICKS, PCR_PERIOD_TICKS // 2, PCR_CLOCK_HZ)
            self._pcr_unwrappers[pid] = unwrapper
        prev_raw = unwrapper.last_raw
        prev_seconds = unwrapper.current_seconds
        delta, transition = unwrapper.update(pcr.raw)
        if transition == "backward":
            self._record(
                TimestampIssue(
                    kind="pcr_backward",
                    pid=pid,
                    offset=offset,
                    packet_index=packet_index,
                    previous_raw=prev_raw,
                    current_raw=pcr.raw,
                    previous_seconds=prev_seconds,
                    current_seconds=unwrapper.current_seconds,
                    delta_seconds=delta,
                    detail=f"PCR moved backward by {abs(delta):.4f}s without wraparound",
                    stream_kind=self._pid_kind.get(pid, "unknown"),
                )
            )
            unwrapper.reset()
            unwrapper.update(pcr.raw)
        elif prev_raw is not None and delta > self.config.pcr_gap_seconds:
            self._record(
                TimestampIssue(
                    kind="pcr_gap",
                    pid=pid,
                    offset=offset,
                    packet_index=packet_index,
                    previous_raw=prev_raw,
                    current_raw=pcr.raw,
                    previous_seconds=prev_seconds,
                    current_seconds=unwrapper.current_seconds,
                    delta_seconds=delta,
                    detail=f"PCR advanced by {delta:.3f}s (> {self.config.pcr_gap_seconds:.3f}s threshold)",
                    stream_kind=self._pid_kind.get(pid, "unknown"),
                )
            )
        samples = self.pcr_samples.setdefault(pid, [])
        if len(samples) < self.config.max_pcr_samples:
            samples.append(
                {
                    "raw": pcr.raw,
                    "base": pcr.base,
                    "extension": pcr.extension,
                    "unwrapped_seconds": unwrapper.current_seconds,
                    "offset": offset,
                    "packet_index": packet_index,
                }
            )

    def feed_pes(self, header: PESHeader) -> None:
        pid = header.pid
        if header.pts is not None:
            kind = self._pid_kind.get(pid, "unknown")
            if kind == "unknown":
                # Fall back to stream_id hints for common MPEG audio / private.
                if header.stream_id in (0xC0, 0xC1, 0xC2):
                    kind = "audio"
                elif header.stream_id in (0xE0, 0xE1, 0xE2, 0xFD):
                    kind = "video"
                if kind != "unknown":
                    self._pid_kind[pid] = kind
            self.pts_seen[pid] = self.pts_seen.get(pid, 0) + 1
            unwrapper = self._pts_unwrappers.get(pid)
            if unwrapper is None:
                unwrapper = _Unwrapper(PTS_MAX, PTS_HALF, PTS_CLOCK_HZ)
                self._pts_unwrappers[pid] = unwrapper
            prev_raw = unwrapper.last_raw
            prev_seconds = unwrapper.current_seconds
            delta, transition = unwrapper.update(header.pts)
            if transition == "wrap":
                self.wrap_counts[pid] = self.wrap_counts.get(pid, 0) + 1
                self._record(
                    TimestampIssue(
                        kind="pts_wrap",
                        pid=pid,
                        offset=header.offset,
                        packet_index=header.packet_index,
                        previous_raw=prev_raw,
                        current_raw=header.pts,
                        previous_seconds=prev_seconds,
                        current_seconds=unwrapper.current_seconds,
                        delta_seconds=delta,
                        detail="33-bit PTS wrapped past 2^33 (expected wraparound; not packet loss)",
                        stream_kind=kind,
                    )
                )
            elif transition == "backward":
                self._record(
                    TimestampIssue(
                        kind="pts_backward",
                        pid=pid,
                        offset=header.offset,
                        packet_index=header.packet_index,
                        previous_raw=prev_raw,
                        current_raw=header.pts,
                        previous_seconds=prev_seconds,
                        current_seconds=unwrapper.current_seconds,
                        delta_seconds=delta,
                        detail=f"PTS moved backward by {abs(delta):.4f}s without wraparound",
                        stream_kind=kind,
                    )
                )
                # Re-baseline to avoid cascading gaps.
                unwrapper.reset()
                unwrapper.update(header.pts)
            elif prev_raw is not None and delta > self.config.pts_gap_seconds:
                self._record(
                    TimestampIssue(
                        kind="pts_gap",
                        pid=pid,
                        offset=header.offset,
                        packet_index=header.packet_index,
                        previous_raw=prev_raw,
                        current_raw=header.pts,
                        previous_seconds=prev_seconds,
                        current_seconds=unwrapper.current_seconds,
                        delta_seconds=delta,
                        detail=f"PTS advanced by {delta:.3f}s (> {self.config.pts_gap_seconds:.3f}s threshold)",
                        stream_kind=kind,
                    )
                )
            self._store_sample(pid, header, unwrapper, kind)

        if header.dts is not None:
            dts_unwrapper = self._dts_unwrappers.get(pid)
            if dts_unwrapper is None:
                dts_unwrapper = _Unwrapper(PTS_MAX, PTS_HALF, PTS_CLOCK_HZ)
                self._dts_unwrappers[pid] = dts_unwrapper
            dts_unwrapper.update(header.dts)
            if header.pts is not None:
                # Compare in the same 33-bit modular space to avoid wrap artifacts.
                diff_ticks = (header.pts - header.dts) % PTS_MAX
                if diff_ticks > PTS_HALF:
                    diff_ticks -= PTS_MAX
                diff_seconds = diff_ticks / PTS_CLOCK_HZ
                if diff_seconds < -self.config.dts_after_pts_tolerance_seconds:
                    self._record(
                        TimestampIssue(
                            kind="dts_after_pts",
                            pid=pid,
                            offset=header.offset,
                            packet_index=header.packet_index,
                            previous_raw=header.dts,
                            current_raw=header.pts,
                            previous_seconds=header.dts / PTS_CLOCK_HZ,
                            current_seconds=header.pts / PTS_CLOCK_HZ,
                            delta_seconds=diff_seconds,
                            detail=f"DTS is {-diff_seconds:.3f}s after PTS (> {self.config.dts_after_pts_tolerance_seconds:.3f}s tolerance)",
                            stream_kind=self._pid_kind.get(pid, "unknown"),
                        )
                    )
        self._check_av_offset()

    def _store_sample(self, pid: int, header: PESHeader, unwrapper: _Unwrapper, kind: str) -> None:
        samples = self.samples.setdefault(pid, [])
        if len(samples) >= self.config.max_samples_per_pid:
            return
        dts_seconds = None
        if header.dts is not None:
            du = self._dts_unwrappers.get(pid)
            dts_seconds = du.current_seconds if du is not None else header.dts / PTS_CLOCK_HZ
        samples.append(
            TimestampSample(
                pts_raw=header.pts,
                pts_seconds=unwrapper.current_seconds,
                dts_raw=header.dts,
                dts_seconds=dts_seconds,
                offset=header.offset,
                packet_index=header.packet_index,
            )
        )

    def _latest_pts_seconds(self, want_kind: str) -> tuple[int, float] | None:
        latest: tuple[int, float] | None = None
        for pid, unwrapper in self._pts_unwrappers.items():
            if self._pid_kind.get(pid) != want_kind:
                continue
            seconds = unwrapper.current_seconds
            if seconds is None:
                continue
            if latest is None or seconds > latest[1]:
                latest = (pid, seconds)
        return latest

    def _check_av_offset(self) -> None:
        audio = self._latest_pts_seconds("audio")
        video = self._latest_pts_seconds("video")
        if audio is None or video is None:
            return
        if abs(audio[1] - video[1]) > 10.0:
            # Far apart media timelines are not comparable yet.
            return
        offset = audio[1] - video[1]
        self._last_av_offset = offset
        last_emit = self._last_av_offset_emit_seconds
        now_media = max(audio[1], video[1])
        if abs(offset) > self.config.av_offset_tolerance_seconds:
            if last_emit is None or now_media - last_emit >= self.config.av_offset_cooldown_seconds:
                self._last_av_offset_emit_seconds = now_media
                self._record(
                    TimestampIssue(
                        kind="av_offset",
                        pid=audio[0],
                        offset=None,
                        packet_index=None,
                        previous_raw=None,
                        current_raw=None,
                        previous_seconds=video[1],
                        current_seconds=audio[1],
                        delta_seconds=offset,
                        detail=f"audio PTS - video PTS = {offset:+.3f}s (tolerance ±{self.config.av_offset_tolerance_seconds:.3f}s)",
                        stream_kind="audio_video",
                        extra={"audio_pid": audio[0], "video_pid": video[0]},
                    )
                )

    def summary(self) -> dict:
        return {
            **{k: v for k, v in self.stats.items()},
            "issues_dropped": self.issues_dropped,
            "pts_seen": dict(self.pts_seen),
            "pcr_seen": dict(self.pcr_seen),
            "wrap_counts": dict(self.wrap_counts),
            "last_av_offset_seconds": self._last_av_offset,
        }
