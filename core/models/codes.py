from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class DiagnosticCategory(StrEnum):
    NETWORK = "network"
    TRANSPORT = "transport"
    TIMESTAMPS = "timestamps"
    AUDIO = "audio"
    VIDEO = "video"
    BUFFERING = "buffering"
    BITRATE = "bitrate"
    PROTOCOL = "protocol"
    COMPARISON = "comparison"


class DiagnosticCode(StrEnum):
    # Network / acquisition
    NET_CONNECTION_ERROR = "NET_CONNECTION_ERROR"
    NET_TIMEOUT = "NET_TIMEOUT"
    NET_HTTP_STATUS = "NET_HTTP_STATUS"
    NET_READ_STALL = "NET_READ_STALL"
    NET_RECONNECT = "NET_RECONNECT"
    NET_THROUGHPUT_LOW = "NET_THROUGHPUT_LOW"
    NET_CAPTURE_DROPPED = "NET_CAPTURE_DROPPED"
    NET_ACQUISITION_CANCELLED = "NET_ACQUISITION_CANCELLED"

    # Protocol / packaging
    PROTO_UNSUPPORTED = "PROTO_UNSUPPORTED"
    PROTO_PLAYLIST_MALFORMED = "PROTO_PLAYLIST_MALFORMED"
    PROTO_SEGMENT_GAP = "PROTO_SEGMENT_GAP"
    PROTO_MANIFEST_MALFORMED = "PROTO_MANIFEST_MALFORMED"

    # MPEG-TS transport
    TS_SYNC_LOSS = "TS_SYNC_LOSS"
    TS_TEI = "TS_TEI"
    TS_TRUNCATED_PACKET = "TS_TRUNCATED_PACKET"
    TS_CONTINUITY_GAP = "TS_CONTINUITY_GAP"
    TS_CONTINUITY_DUPLICATE = "TS_CONTINUITY_DUPLICATE"
    TS_CONTINUITY_REPEAT = "TS_CONTINUITY_REPEAT"
    TS_DISCONTINUITY_INDICATOR = "TS_DISCONTINUITY_INDICATOR"
    TS_PAT_MISSING = "TS_PAT_MISSING"
    TS_PAT_MALFORMED = "TS_PAT_MALFORMED"
    TS_PMT_MALFORMED = "TS_PMT_MALFORMED"
    TS_PSI_CRC_ERROR = "TS_PSI_CRC_ERROR"
    TS_PES_MALFORMED = "TS_PES_MALFORMED"
    TS_PID_DISAPPEARED = "TS_PID_DISAPPEARED"

    # Timestamps
    TS_PTS_GAP = "TS_PTS_GAP"
    TS_PTS_BACKWARD = "TS_PTS_BACKWARD"
    TS_PTS_WRAP = "TS_PTS_WRAP"
    TS_DTS_AFTER_PTS = "TS_DTS_AFTER_PTS"
    TS_PCR_GAP = "TS_PCR_GAP"
    TS_PCR_BACKWARD = "TS_PCR_BACKWARD"
    TS_AV_OFFSET = "TS_AV_OFFSET"
    TS_TIMESTAMP_DISCONTINUITY = "TS_TIMESTAMP_DISCONTINUITY"

    # Media
    MEDIA_PROBE_ERROR = "MEDIA_PROBE_ERROR"
    MEDIA_DECODE_ERROR = "MEDIA_DECODE_ERROR"
    MEDIA_AUDIO_DECODE_ERROR = "MEDIA_AUDIO_DECODE_ERROR"
    MEDIA_VIDEO_DECODE_ERROR = "MEDIA_VIDEO_DECODE_ERROR"
    MEDIA_TRACK_DISCOVERY = "MEDIA_TRACK_DISCOVERY"
    MEDIA_AUDIO_GAP = "MEDIA_AUDIO_GAP"
    MEDIA_AUDIO_SILENCE = "MEDIA_AUDIO_SILENCE"
    MEDIA_AUDIO_BITRATE_CHANGE = "MEDIA_AUDIO_BITRATE_CHANGE"
    MEDIA_VIDEO_FRAME_GAP = "MEDIA_VIDEO_FRAME_GAP"
    MEDIA_VIDEO_FRAME_RATE_ANOMALY = "MEDIA_VIDEO_FRAME_RATE_ANOMALY"
    MEDIA_VIDEO_RESOLUTION_CHANGE = "MEDIA_VIDEO_RESOLUTION_CHANGE"
    MEDIA_TRACK_DISAPPEARED = "MEDIA_TRACK_DISAPPEARED"
    MEDIA_AUDIO_TRACK_DISAPPEARED = "MEDIA_AUDIO_TRACK_DISAPPEARED"
    MEDIA_VIDEO_TRACK_DISAPPEARED = "MEDIA_VIDEO_TRACK_DISAPPEARED"

    # Buffering / bitrate
    MEDIA_BITRATE_CHANGE = "MEDIA_BITRATE_CHANGE"
    MEDIA_BUFFER_UNDERRUN_RISK = "MEDIA_BUFFER_UNDERRUN_RISK"

    # Comparison
    CMP_ALIGNMENT_INCONCLUSIVE = "CMP_ALIGNMENT_INCONCLUSIVE"
    CMP_CLOCKS_UNSYNCHRONIZED = "CMP_CLOCKS_UNSYNCHRONIZED"
    CMP_INTERVALS_NOT_OVERLAPPING = "CMP_INTERVALS_NOT_OVERLAPPING"


@dataclass(frozen=True)
class CodeInfo:
    code: DiagnosticCode
    category: DiagnosticCategory
    title: str
    summary: str
    related_concepts: tuple[str, ...] = ()


_CODE_ROWS: list[tuple[DiagnosticCode, DiagnosticCategory, str, str, tuple[str, ...]]] = [
    (DiagnosticCode.NET_CONNECTION_ERROR, DiagnosticCategory.NETWORK, "Connection error",
     "The stream could not be reached or the connection failed.", ("network.throughput",)),
    (DiagnosticCode.NET_TIMEOUT, DiagnosticCategory.NETWORK, "Connection or read timeout",
     "The acquisition did not complete or produce data within the configured timeout.", ("network.latency",)),
    (DiagnosticCode.NET_HTTP_STATUS, DiagnosticCategory.NETWORK, "Unexpected HTTP status",
     "The server returned a non-success HTTP status code.", ("protocols.http",)),
    (DiagnosticCode.NET_READ_STALL, DiagnosticCategory.NETWORK, "Read stall",
     "No bytes arrived from the source for longer than the configured stall threshold.", ("network.throughput", "buffering.underrun")),
    (DiagnosticCode.NET_RECONNECT, DiagnosticCategory.NETWORK, "Reconnect attempt",
     "The adapter reconnected after an interruption while acquiring the stream.", ("network.packet_loss",)),
    (DiagnosticCode.NET_THROUGHPUT_LOW, DiagnosticCategory.NETWORK, "Low throughput",
     "The average delivery rate was below the configured minimum.", ("network.throughput",)),
    (DiagnosticCode.NET_CAPTURE_DROPPED, DiagnosticCategory.NETWORK, "Capture data dropped",
     "The acquisition pipeline dropped or truncated data, so analysis coverage is reduced.", ("network.throughput",)),
    (DiagnosticCode.NET_ACQUISITION_CANCELLED, DiagnosticCategory.NETWORK, "Acquisition cancelled",
     "Acquisition stopped because the session was cancelled.", ("diagnosis.uncertainty",)),
    (DiagnosticCode.PROTO_UNSUPPORTED, DiagnosticCategory.PROTOCOL, "Unsupported protocol",
     "No adapter supports the requested scheme or input type in this build.", ("protocols.packaging",)),
    (DiagnosticCode.PROTO_PLAYLIST_MALFORMED, DiagnosticCategory.PROTOCOL, "Malformed HLS playlist",
     "An HLS playlist could not be parsed or contained invalid entries.", ("protocols.hls",)),
    (DiagnosticCode.PROTO_SEGMENT_GAP, DiagnosticCategory.PROTOCOL, "Segment gap",
     "Segment sequence numbers or media sequence numbers have a gap.", ("protocols.hls",)),
    (DiagnosticCode.PROTO_MANIFEST_MALFORMED, DiagnosticCategory.PROTOCOL, "Malformed DASH manifest",
     "A DASH manifest could not be parsed or lacked required timing information.", ("protocols.dash",)),
    (DiagnosticCode.TS_SYNC_LOSS, DiagnosticCategory.TRANSPORT, "MPEG-TS sync loss",
     "A packet did not begin with the required 0x47 sync byte; the parser resynchronized.", ("mpegts.packets", "mpegts.sync")),
    (DiagnosticCode.TS_TEI, DiagnosticCategory.TRANSPORT, "Transport error indicator set",
     "A packet had the transport_error_indicator bit set, marking it as errored.", ("mpegts.packets",)),
    (DiagnosticCode.TS_TRUNCATED_PACKET, DiagnosticCategory.TRANSPORT, "Truncated MPEG-TS packet",
     "The capture ended with bytes that do not form a complete 188-byte packet.", ("mpegts.packets",)),
    (DiagnosticCode.TS_CONTINUITY_GAP, DiagnosticCategory.TRANSPORT, "Continuity counter gap",
     "A payload-bearing packet on a PID skipped one or more continuity counter values.", ("mpegts.continuity",)),
    (DiagnosticCode.TS_CONTINUITY_DUPLICATE, DiagnosticCategory.TRANSPORT, "Duplicate packet",
     "Two consecutive payload-bearing packets on a PID used the same continuity counter.", ("mpegts.continuity",)),
    (DiagnosticCode.TS_CONTINUITY_REPEAT, DiagnosticCategory.TRANSPORT, "Non-incrementing continuity counter",
     "A payload-bearing packet repeated the previous continuity counter without being an allowed duplicate.", ("mpegts.continuity",)),
    (DiagnosticCode.TS_DISCONTINUITY_INDICATOR, DiagnosticCategory.TRANSPORT, "Discontinuity indicator set",
     "The adaptation field discontinuity_indicator was set, which explicitly signals a discontinuity.", ("mpegts.continuity",)),
    (DiagnosticCode.TS_PAT_MISSING, DiagnosticCategory.TRANSPORT, "PAT missing",
     "No Program Association Table was observed, so program and PMT mapping is unavailable.", ("mpegts.psi",)),
    (DiagnosticCode.TS_PAT_MALFORMED, DiagnosticCategory.TRANSPORT, "Malformed PAT",
     "A Program Association Table section could not be parsed correctly.", ("mpegts.psi",)),
    (DiagnosticCode.TS_PMT_MALFORMED, DiagnosticCategory.TRANSPORT, "Malformed PMT",
     "A Program Map Table section could not be parsed correctly.", ("mpegts.psi",)),
    (DiagnosticCode.TS_PSI_CRC_ERROR, DiagnosticCategory.TRANSPORT, "PSI CRC mismatch",
     "A PSI section failed its CRC-32 check.", ("mpegts.psi",)),
    (DiagnosticCode.TS_PES_MALFORMED, DiagnosticCategory.TRANSPORT, "Malformed PES header",
     "A payload unit start packet contained a PES header that did not match the expected structure.", ("mpegts.pes",)),
    (DiagnosticCode.TS_PID_DISAPPEARED, DiagnosticCategory.TRANSPORT, "PID disappeared",
     "A previously active PID stopped appearing for longer than the configured threshold.", ("mpegts.pid",)),
    (DiagnosticCode.TS_PTS_GAP, DiagnosticCategory.TIMESTAMPS, "PTS gap",
     "Presentation timestamps on a PID advanced by more than the configured tolerance.", ("timestamps.pts", "timestamps.wraparound")),
    (DiagnosticCode.TS_PTS_BACKWARD, DiagnosticCategory.TIMESTAMPS, "PTS moved backward",
     "A presentation timestamp went backward without a matching wraparound or discontinuity.", ("timestamps.pts",)),
    (DiagnosticCode.TS_PTS_WRAP, DiagnosticCategory.TIMESTAMPS, "PTS wraparound",
     "A 33-bit presentation timestamp wrapped around its maximum value.", ("timestamps.wraparound",)),
    (DiagnosticCode.TS_DTS_AFTER_PTS, DiagnosticCategory.TIMESTAMPS, "DTS after PTS",
     "A decoding timestamp was later than its corresponding presentation timestamp beyond tolerance.", ("timestamps.dts",)),
    (DiagnosticCode.TS_PCR_GAP, DiagnosticCategory.TIMESTAMPS, "PCR gap",
     "Program Clock Reference values on the PCR PID advanced by more than the configured tolerance.", ("timestamps.pcr",)),
    (DiagnosticCode.TS_PCR_BACKWARD, DiagnosticCategory.TIMESTAMPS, "PCR moved backward",
     "A Program Clock Reference went backward without a discontinuity.", ("timestamps.pcr",)),
    (DiagnosticCode.TS_AV_OFFSET, DiagnosticCategory.TIMESTAMPS, "Audio/video timestamp offset",
     "Audio and video presentation timelines diverged beyond the configured offset tolerance.", ("timestamps.sync",)),
    (DiagnosticCode.TS_TIMESTAMP_DISCONTINUITY, DiagnosticCategory.TIMESTAMPS, "Timestamp discontinuity",
     "Timestamps on a PID were explicitly or implicitly discontinuous and were not treated as loss.", ("timestamps.discontinuity",)),
    (DiagnosticCode.MEDIA_PROBE_ERROR, DiagnosticCategory.PROTOCOL, "Media probe failed",
     "FFprobe could not inspect the capture or reported an error.", ("media.containers",)),
    (DiagnosticCode.MEDIA_DECODE_ERROR, DiagnosticCategory.AUDIO, "Decoder error",
     "A media decoder reported errors while decoding the capture.", ("audio.decoding", "video.decoding")),
    (DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR, DiagnosticCategory.AUDIO, "Audio decoder error",
     "An audio decoder reported errors while decoding the capture.", ("audio.decoding", "audio.aac")),
    (DiagnosticCode.MEDIA_VIDEO_DECODE_ERROR, DiagnosticCategory.VIDEO, "Video decoder error",
     "A video decoder reported errors while decoding the capture.", ("video.decoding", "video.frames")),
    (DiagnosticCode.MEDIA_TRACK_DISCOVERY, DiagnosticCategory.PROTOCOL, "Tracks discovered",
     "Stream metadata and track list were discovered by probing.", ("media.tracks",)),
    (DiagnosticCode.MEDIA_AUDIO_GAP, DiagnosticCategory.AUDIO, "Decoded audio gap",
     "Decoded audio timestamps contain a gap longer than the configured threshold.", ("audio.gaps",)),
    (DiagnosticCode.MEDIA_AUDIO_SILENCE, DiagnosticCategory.AUDIO, "Unexpected audio silence",
     "Decoded PCM audio was near-silent for longer than the configured threshold.", ("audio.silence",)),
    (DiagnosticCode.MEDIA_AUDIO_BITRATE_CHANGE, DiagnosticCategory.AUDIO, "Audio bitrate change",
     "Audio stream bitrate changed significantly between measurement windows.", ("audio.decoding",)),
    (DiagnosticCode.MEDIA_VIDEO_FRAME_GAP, DiagnosticCategory.VIDEO, "Video frame gap",
     "Video frame timestamps contain a gap larger than the configured threshold.", ("video.frames",)),
    (DiagnosticCode.MEDIA_VIDEO_FRAME_RATE_ANOMALY, DiagnosticCategory.VIDEO, "Frame rate anomaly",
     "The observed video frame rate deviated from the expected or nominal rate.", ("video.frames",)),
    (DiagnosticCode.MEDIA_VIDEO_RESOLUTION_CHANGE, DiagnosticCategory.VIDEO, "Resolution change",
     "The decoded video resolution changed during the capture.", ("video.frames",)),
    (DiagnosticCode.MEDIA_TRACK_DISAPPEARED, DiagnosticCategory.AUDIO, "Track disappeared",
     "A media track stopped producing decoded frames or packets during the capture.", ("media.tracks",)),
    (DiagnosticCode.MEDIA_AUDIO_TRACK_DISAPPEARED, DiagnosticCategory.AUDIO, "Audio track disappeared",
     "An audio track stopped producing decoded frames before the expected end of the capture.", ("media.tracks", "audio.frames")),
    (DiagnosticCode.MEDIA_VIDEO_TRACK_DISAPPEARED, DiagnosticCategory.VIDEO, "Video track disappeared",
     "A video track stopped producing decoded frames before the expected end of the capture.", ("media.tracks", "video.frames")),
    (DiagnosticCode.MEDIA_BITRATE_CHANGE, DiagnosticCategory.BITRATE, "Bitrate change",
     "Overall stream bitrate changed significantly between measurement windows.", ("network.throughput", "buffering.rate")),
    (DiagnosticCode.MEDIA_BUFFER_UNDERRUN_RISK, DiagnosticCategory.BUFFERING, "Buffer underrun risk",
     "Delivery rate was intermittently below the stream consumption rate, risking buffer exhaustion.", ("buffering.underrun",)),
    (DiagnosticCode.CMP_ALIGNMENT_INCONCLUSIVE, DiagnosticCategory.COMPARISON, "Comparison inconclusive",
     "Capture points could not be aligned reliably enough for a definitive comparison.", ("diagnosis.comparison", "diagnosis.uncertainty")),
    (DiagnosticCode.CMP_CLOCKS_UNSYNCHRONIZED, DiagnosticCategory.COMPARISON, "Clocks unsynchronized",
     "Capture clock sources or offsets are not sufficiently synchronized for a comparison.", ("diagnosis.comparison",)),
    (DiagnosticCode.CMP_INTERVALS_NOT_OVERLAPPING, DiagnosticCategory.COMPARISON, "Capture intervals do not overlap",
     "Capture intervals do not overlap, so matched comparison is not possible.", ("diagnosis.comparison",)),
]

CODE_REGISTRY: dict[DiagnosticCode, CodeInfo] = {
    code: CodeInfo(code=code, category=category, title=title, summary=summary, related_concepts=concepts)
    for code, category, title, summary, concepts in _CODE_ROWS
}


def code_info(code: DiagnosticCode | str) -> CodeInfo:
    if isinstance(code, str):
        code = DiagnosticCode(code)
    return CODE_REGISTRY[code]


def all_codes() -> list[DiagnosticCode]:
    return list(CODE_REGISTRY.keys())
