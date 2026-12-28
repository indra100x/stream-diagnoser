from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urljoin


class HLSPlaylistError(ValueError):
    """Raised when a playlist is not a valid HLS playlist at all."""


@dataclass
class HLSSegment:
    sequence: int
    uri: str
    resolved_uri: str
    duration: float | None = None
    title: str | None = None
    discontinuity: bool = False
    byte_range: tuple[int, int] | None = None
    encryption_method: str | None = None

    def to_dict(self) -> dict:
        return {
            "sequence": self.sequence,
            "uri": self.uri,
            "resolved_uri": self.resolved_uri,
            "duration": self.duration,
            "title": self.title,
            "discontinuity": self.discontinuity,
            "byte_range": list(self.byte_range) if self.byte_range else None,
            "encryption_method": self.encryption_method,
        }


@dataclass
class HLSVariant:
    uri: str
    resolved_uri: str
    bandwidth: int | None = None
    average_bandwidth: int | None = None
    resolution: str | None = None
    codecs: str | None = None
    frame_rate: float | None = None

    def to_dict(self) -> dict:
        return {
            "uri": self.uri,
            "resolved_uri": self.resolved_uri,
            "bandwidth": self.bandwidth,
            "average_bandwidth": self.average_bandwidth,
            "resolution": self.resolution,
            "codecs": self.codecs,
            "frame_rate": self.frame_rate,
        }


@dataclass
class HLSPlaylist:
    is_master: bool = False
    version: int | None = None
    target_duration: float | None = None
    media_sequence: int = 0
    playlist_type: str | None = None
    endlist: bool = False
    segments: list[HLSSegment] = field(default_factory=list)
    variants: list[HLSVariant] = field(default_factory=list)
    encryption_methods: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    raw_line_count: int = 0

    def to_dict(self) -> dict:
        return {
            "is_master": self.is_master,
            "version": self.version,
            "target_duration": self.target_duration,
            "media_sequence": self.media_sequence,
            "playlist_type": self.playlist_type,
            "endlist": self.endlist,
            "segments": [s.to_dict() for s in self.segments],
            "variants": [v.to_dict() for v in self.variants],
            "encryption_methods": list(self.encryption_methods),
            "warnings": list(self.warnings),
        }


def _parse_attributes(text: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    i = 0
    n = len(text)
    while i < n:
        while i < n and text[i] in " ,\t":
            i += 1
        if i >= n:
            break
        key_start = i
        while i < n and text[i] not in "=,":
            i += 1
        key = text[key_start:i].strip()
        if i >= n or text[i] != "=":
            break
        i += 1
        if i < n and text[i] == '"':
            i += 1
            val_start = i
            while i < n and text[i] != '"':
                i += 1
            value = text[val_start:i]
            if i < n and text[i] == '"':
                i += 1
        else:
            val_start = i
            while i < n and text[i] != ",":
                i += 1
            value = text[val_start:i].strip()
        attrs[key.upper()] = value
    return attrs


def _parse_float(value: str) -> float | None:
    try:
        return float(value.strip())
    except (ValueError, AttributeError):
        return None


def _parse_int(value: str) -> int | None:
    try:
        return int(value.strip())
    except (ValueError, AttributeError):
        return None


def parse_hls_playlist(text: str, base_url: str = "") -> HLSPlaylist:
    if text is None or not text.lstrip("\ufeff \t\r\n").startswith("#EXTM3U"):
        raise HLSPlaylistError("Playlist does not begin with #EXTM3U")
    lines = text.replace("\ufeff", "").splitlines()
    playlist = HLSPlaylist(raw_line_count=len(lines))
    pending_duration: float | None = None
    pending_title: str | None = None
    pending_discontinuity = False
    pending_encryption: str | None = None
    pending_byte_range: tuple[int, int] | None = None
    pending_stream_inf: dict[str, str] | None = None
    sequence = 0
    saw_media_sequence = False
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            val = _parse_int(line.split(":", 1)[1])
            if val is None:
                playlist.warnings.append("Invalid #EXT-X-MEDIA-SEQUENCE value")
            else:
                playlist.media_sequence = val
                if not saw_media_sequence:
                    sequence = val
                    saw_media_sequence = True
            continue
        if line.startswith("#EXT-X-TARGETDURATION:"):
            playlist.target_duration = _parse_float(line.split(":", 1)[1])
            continue
        if line.startswith("#EXT-X-VERSION:"):
            playlist.version = _parse_int(line.split(":", 1)[1])
            continue
        if line.startswith("#EXT-X-PLAYLIST-TYPE:"):
            playlist.playlist_type = line.split(":", 1)[1].strip().upper()
            continue
        if line.startswith("#EXT-X-ENDLIST"):
            playlist.endlist = True
            continue
        if line.startswith("#EXT-X-DISCONTINUITY"):
            pending_discontinuity = True
            continue
        if line.startswith("#EXT-X-KEY:"):
            attrs = _parse_attributes(line.split(":", 1)[1])
            method = attrs.get("METHOD", "NONE").upper()
            if method != "NONE":
                pending_encryption = method
                if method not in playlist.encryption_methods:
                    playlist.encryption_methods.append(method)
                if method not in ("AES-128",):
                    playlist.warnings.append(
                        f"Encryption method {method} is not supported for content analysis; bytes will be captured without decryption"
                    )
            else:
                pending_encryption = None
            continue
        if line.startswith("#EXT-X-BYTERANGE:"):
            val = line.split(":", 1)[1]
            parts = val.split("@")
            length = _parse_int(parts[0])
            offset = _parse_int(parts[1]) if len(parts) > 1 else None
            if length is not None:
                pending_byte_range = (length, offset if offset is not None else -1)
            continue
        if line.startswith("#EXT-X-STREAM-INF:"):
            pending_stream_inf = _parse_attributes(line.split(":", 1)[1])
            playlist.is_master = True
            continue
        if line.startswith("#EXTINF:"):
            payload = line.split(":", 1)[1]
            dur_part, _, title_part = payload.partition(",")
            pending_duration = _parse_float(dur_part)
            pending_title = title_part.strip() or None
            continue
        if line.startswith("#"):
            continue
        # URI line
        resolved = urljoin(base_url, line) if base_url else line
        if pending_stream_inf is not None:
            bandwidth = _parse_int(pending_stream_inf.get("BANDWIDTH", ""))
            avg_bw = _parse_int(pending_stream_inf.get("AVERAGE-BANDWIDTH", ""))
            frame_rate = _parse_float(pending_stream_inf.get("FRAME-RATE", ""))
            playlist.variants.append(
                HLSVariant(
                    uri=line,
                    resolved_uri=resolved,
                    bandwidth=bandwidth,
                    average_bandwidth=avg_bw,
                    resolution=pending_stream_inf.get("RESOLUTION"),
                    codecs=pending_stream_inf.get("CODECS"),
                    frame_rate=frame_rate,
                )
            )
            pending_stream_inf = None
            continue
        playlist.segments.append(
            HLSSegment(
                sequence=sequence,
                uri=line,
                resolved_uri=resolved,
                duration=pending_duration,
                title=pending_title,
                discontinuity=pending_discontinuity,
                byte_range=pending_byte_range,
                encryption_method=pending_encryption,
            )
        )
        sequence += 1
        pending_duration = None
        pending_title = None
        pending_discontinuity = False
        pending_byte_range = None
    if not playlist.is_master:
        if not playlist.segments and "#EXTM3U" in text:
            playlist.warnings.append("Media playlist contains no segments")
        if playlist.target_duration is None:
            playlist.warnings.append("Missing #EXT-X-TARGETDURATION")
    return playlist


def detect_segment_sequence_gaps(segments: list[HLSSegment]) -> list[dict]:
    gaps: list[dict] = []
    ordered = sorted(segments, key=lambda s: s.sequence)
    for prev, cur in zip(ordered, ordered[1:], strict=False):
        if cur.sequence > prev.sequence + 1:
            gaps.append(
                {
                    "previous_sequence": prev.sequence,
                    "next_sequence": cur.sequence,
                    "missing_count": cur.sequence - prev.sequence - 1,
                }
            )
    return gaps
