from __future__ import annotations

from dataclasses import dataclass

from core.analyzers.mpegts.packet_parser import TSPacket

PES_START_CODE = b"\x00\x00\x01"

_STREAM_IDS_WITHOUT_OPTIONAL_HEADER = {
    0xBC,  # program_stream_map
    0xBE,  # padding_stream
    0xBF,  # private_stream_2
    0xF0,  # ECM
    0xF1,  # EMM
    0xF2,  # DSMCC_stream
    0xF8,  # ITU-T H.222.1 type E
    0xFF,  # program_stream_directory
}


@dataclass
class PESHeader:
    pid: int
    stream_id: int
    offset: int
    packet_index: int
    pes_packet_length: int
    pts: int | None = None
    dts: int | None = None
    header_bytes: int = 9
    scrambled: bool = False

    def to_dict(self) -> dict:
        return {
            "pid": self.pid,
            "stream_id": self.stream_id,
            "offset": self.offset,
            "packet_index": self.packet_index,
            "pes_packet_length": self.pes_packet_length,
            "pts": self.pts,
            "dts": self.dts,
            "header_bytes": self.header_bytes,
            "scrambled": self.scrambled,
        }


@dataclass
class PESMalformed:
    pid: int
    offset: int
    packet_index: int
    detail: str


def _decode_timestamp(data: bytes) -> tuple[int, bool]:
    """Decode a 5-byte PTS/DTS value; returns (value, marker_bits_ok)."""
    b0, b1, b2, b3, b4 = data[:5]
    value = ((b0 >> 1) & 0x07) << 30
    value |= b1 << 22
    value |= ((b2 >> 1) & 0x7F) << 15
    value |= b3 << 7
    value |= (b4 >> 1) & 0x7F
    markers_ok = bool(b0 & 0x01) and bool(b2 & 0x01) and bool(b4 & 0x01)
    return value, markers_ok


class _PendingPES:
    __slots__ = ("pid", "start_offset", "packet_index", "buffer", "needed_prefix", "parsed", "payload_packets")

    def __init__(self, pid: int, start_offset: int, packet_index: int) -> None:
        self.pid = pid
        self.start_offset = start_offset
        self.packet_index = packet_index
        self.buffer = bytearray()
        self.needed_prefix = 9
        self.parsed = False
        self.payload_packets = 0


class PESParser:
    """Incremental PES boundary handling and PTS/DTS extraction."""

    def __init__(self, max_issues: int = 500, max_header_buffer: int = 64) -> None:
        self._pending: dict[int, _PendingPES] = {}
        self.headers: list[PESHeader] = []
        self.issues: list[PESMalformed] = []
        self.issues_dropped = 0
        self._max_issues = max_issues
        self._max_header_buffer = max_header_buffer
        self.pes_packet_counts: dict[int, int] = {}
        self.pes_packet_boundaries: int = 0

    def _record_issue(self, issue: PESMalformed) -> None:
        if len(self.issues) < self._max_issues:
            self.issues.append(issue)
        else:
            self.issues_dropped += 1

    def feed(self, packet: TSPacket) -> PESHeader | None:
        pid = packet.pid
        if not packet.has_payload:
            return None
        if packet.payload_unit_start_indicator:
            self._flush_pending(pid)
            self._pending[pid] = _PendingPES(pid, packet.offset, packet.packet_index)
            self.pes_packet_boundaries += 1
        pending = self._pending.get(pid)
        if pending is None:
            return None
        if pending.parsed:
            pending.payload_packets += 1
            return None
        if not packet.payload:
            return None
        need = self._max_header_buffer - len(pending.buffer)
        if need > 0:
            pending.buffer.extend(packet.payload[:need])
        return self._try_parse(pending)

    def _try_parse(self, pending: _PendingPES) -> PESHeader | None:
        buf = pending.buffer
        if len(buf) < 3:
            return None
        if bytes(buf[:3]) != PES_START_CODE:
            pending.parsed = True
            self._record_issue(
                PESMalformed(
                    pid=pending.pid,
                    offset=pending.start_offset,
                    packet_index=pending.packet_index,
                    detail=f"payload_unit_start payload does not begin with PES start code 00 00 01 (got {bytes(buf[:3]).hex()})",
                )
            )
            return None
        if len(buf) < 6:
            return None
        stream_id = buf[3]
        pes_packet_length = (buf[4] << 8) | buf[5]
        if stream_id in _STREAM_IDS_WITHOUT_OPTIONAL_HEADER:
            pending.parsed = True
            self.pes_packet_counts[pending.pid] = self.pes_packet_counts.get(pending.pid, 0) + 1
            header = PESHeader(
                pid=pending.pid,
                stream_id=stream_id,
                offset=pending.start_offset,
                packet_index=pending.packet_index,
                pes_packet_length=pes_packet_length,
                pts=None,
                dts=None,
                header_bytes=6,
            )
            self.headers.append(header)
            return header
        if len(buf) < 9:
            return None
        flags = buf[6]
        if (flags & 0xC0) != 0x80:
            pending.parsed = True
            self._record_issue(
                PESMalformed(
                    pid=pending.pid,
                    offset=pending.start_offset,
                    packet_index=pending.packet_index,
                    detail=f"PES header '10' marker bits missing (byte=0x{flags:02x})",
                )
            )
            return None
        flags2 = buf[7]
        pts_dts_flags = (flags2 >> 6) & 0x03
        scrambling_value = (flags >> 4) & 0x03
        header_data_length = buf[8]
        total_header = 9 + header_data_length
        if pts_dts_flags in (0x02, 0x03):
            required = 9 + (5 if pts_dts_flags == 0x02 else 10)
            if header_data_length < (5 if pts_dts_flags == 0x02 else 10):
                pending.parsed = True
                self._record_issue(
                    PESMalformed(
                        pid=pending.pid,
                        offset=pending.start_offset,
                        packet_index=pending.packet_index,
                        detail="PTS/DTS flag set but PES_header_data_length too small",
                    )
                )
                return None
            if len(buf) < required:
                return None
        elif len(buf) < total_header:
            # Wait until the full optional header is available or the parses.
            if len(buf) >= self._max_header_buffer:
                pending.parsed = True
            return None

        pts: int | None = None
        dts: int | None = None
        malformed_detail: str | None = None
        if pts_dts_flags == 0x02:
            pts, markers_ok = _decode_timestamp(bytes(buf[9:14]))
            if not markers_ok:
                malformed_detail = "PTS timestamp marker bits invalid"
        elif pts_dts_flags == 0x03:
            if header_data_length < 10 or len(buf) < 19:
                if len(buf) < self._max_header_buffer:
                    return None
                malformed_detail = "PTS+DTS flagged but header too short"
            else:
                pts, ok1 = _decode_timestamp(bytes(buf[9:14]))
                dts, ok2 = _decode_timestamp(bytes(buf[14:19]))
                if not (ok1 and ok2):
                    malformed_detail = "PTS/DTS timestamp marker bits invalid"
        elif pts_dts_flags == 0x01:
            malformed_detail = "pts_dts_flags=01 is forbidden"

        pending.parsed = True
        if malformed_detail:
            self._record_issue(
                PESMalformed(
                    pid=pending.pid,
                    offset=pending.start_offset,
                    packet_index=pending.packet_index,
                    detail=malformed_detail,
                )
            )
        header = PESHeader(
            pid=pending.pid,
            stream_id=stream_id,
            offset=pending.start_offset,
            packet_index=pending.packet_index,
            pes_packet_length=pes_packet_length,
            pts=pts,
            dts=dts,
            header_bytes=total_header,
            scrambled=scrambling_value in (2, 3),
        )
        self.headers.append(header)
        self.pes_packet_counts[pending.pid] = self.pes_packet_counts.get(pending.pid, 0) + 1
        return header

    def _flush_pending(self, pid: int) -> None:
        pending = self._pending.pop(pid, None)
        if pending is not None and not pending.parsed and len(pending.buffer) >= 6:
            # Attempt one last parse with what we have.
            self._try_parse(pending)

    def finalize(self) -> None:
        for pid in list(self._pending.keys()):
            self._flush_pending(pid)

    def reset_pid(self, pid: int) -> None:
        self._pending.pop(pid, None)

    def summary(self) -> dict:
        return {
            "pes_packet_boundaries": self.pes_packet_boundaries,
            "pes_headers": len(self.headers),
            "pes_malformed": len(self.issues),
            "pes_malformed_dropped": self.issues_dropped,
            "pes_packet_counts": dict(self.pes_packet_counts),
        }
