"""Synthetic MPEG-TS fixture builder used by tests and learning labs."""
from __future__ import annotations

from dataclasses import dataclass, field

from core.analyzers.mpegts.packet_parser import TS_PACKET_SIZE, TS_SYNC_BYTE
from core.analyzers.mpegts.psi import crc32_mpeg2


def encode_timestamp(value: int, prefix: int) -> bytes:
    value &= (1 << 33) - 1
    b0 = ((prefix & 0x0F) << 4) | (((value >> 30) & 0x07) << 1) | 0x01
    b1 = (value >> 22) & 0xFF
    b2 = (((value >> 15) & 0x7F) << 1) | 0x01
    b3 = (value >> 7) & 0xFF
    b4 = ((value & 0x7F) << 1) | 0x01
    return bytes([b0, b1, b2, b3, b4])


def encode_pcr(raw_27mhz: int) -> bytes:
    base = raw_27mhz // 300
    ext = raw_27mhz % 300
    base &= (1 << 33) - 1
    return bytes(
        [
            (base >> 25) & 0xFF,
            (base >> 17) & 0xFF,
            (base >> 9) & 0xFF,
            (base >> 1) & 0xFF,
            ((base & 0x01) << 7) | 0x7E | ((ext >> 8) & 0x01),
            ext & 0xFF,
        ]
    )


def build_pat_section(programs: dict[int, int], *, tsid: int = 1, version: int = 0) -> bytes:
    entries = b"".join(
        bytes([(prog >> 8) & 0xFF, prog & 0xFF, 0xE0 | ((pmt_pid >> 8) & 0x1F), pmt_pid & 0xFF])
        for prog, pmt_pid in programs.items()
    )
    body = bytes([(tsid >> 8) & 0xFF, tsid & 0xFF, 0xC1 | ((version & 0x1F) << 1), 0, 0]) + entries
    section_length = len(body) + 4
    header = bytes([0x00, 0xB0 | ((section_length >> 8) & 0x0F), section_length & 0xFF])
    without_crc = header + body
    return without_crc + crc32_mpeg2(without_crc).to_bytes(4, "big")


def build_pmt_section(
    program_number: int,
    pcr_pid: int,
    streams: list[tuple[int, int]],
    *,
    version: int = 0,
    program_descriptors: bytes = b"",
) -> bytes:
    body = bytearray(
        [
            (program_number >> 8) & 0xFF,
            program_number & 0xFF,
            0xC1 | ((version & 0x1F) << 1),
            0,
            0,
            0xE0 | ((pcr_pid >> 8) & 0x1F),
            pcr_pid & 0xFF,
            0xF0 | ((len(program_descriptors) >> 8) & 0x0F),
            len(program_descriptors) & 0xFF,
        ]
    )
    body.extend(program_descriptors)
    for stream_type, pid in streams:
        body.extend(
            [
                stream_type & 0xFF,
                0xE0 | ((pid >> 8) & 0x1F),
                pid & 0xFF,
                0xF0,
                0x00,
            ]
        )
    section_length = len(body) + 4
    header = bytes([0x02, 0xB0 | ((section_length >> 8) & 0x0F), section_length & 0xFF])
    without_crc = header + bytes(body)
    return without_crc + crc32_mpeg2(without_crc).to_bytes(4, "big")


def build_pes(
    stream_id: int,
    payload: bytes,
    *,
    pts: int | None = None,
    dts: int | None = None,
    pes_packet_length: int | None = None,
) -> bytes:
    no_optional = stream_id in {0xBC, 0xBE, 0xBF, 0xF0, 0xF1, 0xF2, 0xF8, 0xFF}
    if no_optional:
        header = bytes([0, 0, 1, stream_id]) + (len(payload) if pes_packet_length is None else pes_packet_length).to_bytes(2, "big")
        return header + payload
    if pts is not None and dts is not None:
        flags = 0xC0
        timestamp_bytes = encode_timestamp(pts, 0x3) + encode_timestamp(dts, 0x1)
    elif pts is not None:
        flags = 0x80
        timestamp_bytes = encode_timestamp(pts, 0x2)
    else:
        flags = 0x00
        timestamp_bytes = b""
    optional = bytes([0x84, flags, len(timestamp_bytes)]) + timestamp_bytes
    if pes_packet_length is None:
        pes_packet_length = len(optional) + len(payload)
    header = bytes([0, 0, 1, stream_id]) + pes_packet_length.to_bytes(2, "big") + optional
    return header + payload


@dataclass
class TSBuilder:
    """Builds MPEG-TS packets with per-PID continuity counters."""

    cc: dict[int, int] = field(default_factory=dict)
    out: bytearray = field(default_factory=bytearray)
    packet_count: int = 0
    _last_cc: dict[int, int] = field(default_factory=dict)
    _programs: dict[int, int] = field(default_factory=dict)

    def reset_cc(self, pid: int, value: int = 0) -> None:
        self.cc[pid] = value & 0x0F

    def _next_cc(self, pid: int) -> int:
        current = self.cc.get(pid, 0) & 0x0F
        self.cc[pid] = (current + 1) & 0x0F
        return current

    def raw_packet(
        self,
        pid: int,
        payload: bytes = b"",
        *,
        pusi: bool = False,
        cc: int | None = None,
        tei: bool = False,
        pcr_raw: int | None = None,
        discontinuity: bool = False,
        adaptation_only: bool = False,
        sync: int = TS_SYNC_BYTE,
        scrambling: int = 0,
    ) -> None:
        if cc is None:
            if adaptation_only:
                cc = self._last_cc.get(pid, 0) & 0x0F
            else:
                cc = self.cc.get(pid, 0) & 0x0F
        if not adaptation_only:
            self.cc[pid] = (cc + 1) & 0x0F
            self._last_cc[pid] = cc
        adaptation_bytes = b""
        if adaptation_only:
            afc = 0b10
            flags = 0x80 if discontinuity else 0x00
            if pcr_raw is not None:
                flags |= 0x10
                body = bytes([flags]) + encode_pcr(pcr_raw)
            else:
                body = bytes([flags])
            body = body + b"\xFF" * (183 - len(body))
            adaptation_bytes = bytes([183]) + body
            payload = b""
        elif pcr_raw is not None or discontinuity:
            afc = 0b11
            flags = 0x80 if discontinuity else 0x00
            body = bytes([flags])
            if pcr_raw is not None:
                flags |= 0x10
                body = bytes([flags]) + encode_pcr(pcr_raw)
            body += b"\xFF" * (7 - len(body))
            adaptation_bytes = bytes([len(body)]) + body
        elif payload:
            afc = 0b01
        else:
            raise ValueError("Packet needs payload, adaptation-only flag, or PCR/discontinuity")
        available_payload = TS_PACKET_SIZE - 4 - len(adaptation_bytes)
        if afc == 0b01:
            payload = payload[:184]
        else:
            payload = payload[:available_payload]
        packet = bytearray(TS_PACKET_SIZE)
        packet[0] = sync & 0xFF
        b1 = (0x80 if tei else 0) | (0x40 if pusi else 0) | ((pid >> 8) & 0x1F)
        packet[1] = b1
        packet[2] = pid & 0xFF
        packet[3] = ((scrambling & 0x03) << 6) | ((afc & 0x03) << 4) | (cc & 0x0F)
        pos = 4
        if adaptation_bytes:
            packet[pos : pos + len(adaptation_bytes)] = adaptation_bytes
            pos += len(adaptation_bytes)
        packet[pos : pos + len(payload)] = payload
        if afc == 0b01:
            remaining = TS_PACKET_SIZE - pos - len(payload)
            if remaining > 0:
                # Payload-only packets are always full; pad deterministically.
                packet[pos + len(payload) :] = bytes([0xFF]) * remaining
        self.out.extend(packet)
        self.packet_count += 1

    def add_pat(self, programs: dict[int, int], *, version: int = 0) -> None:
        section = build_pat_section(programs, version=version)
        self._programs = dict(programs)
        self.add_section(0, section)

    def add_pmt(self, program_number: int, pcr_pid: int, streams: list[tuple[int, int]], *, version: int = 0) -> None:
        section = build_pmt_section(program_number, pcr_pid, streams, version=version)
        self.add_section(self._pmt_pid_for(program_number), section)

    def _pmt_pid_for(self, program_number: int) -> int:
        mapping = getattr(self, "_programs", None)
        if not mapping:
            raise ValueError("Call PAT mapping helper or use add_section with an explicit PMT PID")
        return mapping[program_number]

    def add_program_tables(
        self,
        programs: dict[int, int],
        pmts: dict[int, tuple[int, list[tuple[int, int]]]],
        *,
        version: int = 0,
    ) -> None:
        self.add_pat(programs, version=version)
        for program_number, (pcr_pid, streams) in pmts.items():
            pmt_pid = programs[program_number]
            section = build_pmt_section(program_number, pcr_pid, streams, version=version)
            self.add_section(pmt_pid, section)

    def add_section(self, pid: int, section: bytes) -> None:
        first = True
        payload_bytes = bytes([0]) + section if first else section
        offset = 0
        while offset < len(payload_bytes):
            chunk = payload_bytes[offset : offset + 184]
            is_first = offset == 0
            if is_first:
                self.raw_packet(pid, chunk, pusi=True)
            else:
                self.raw_packet(pid, chunk, pusi=False)
            offset += 184
            first = False

    def add_pes(
        self,
        pid: int,
        stream_id: int,
        *,
        pts: int | None = None,
        dts: int | None = None,
        payload: bytes | None = None,
        payload_size: int = 300,
        pcr_raw: int | None = None,
        discontinuity: bool = False,
        corrupt_cc: tuple[int, int] | None = None,
        max_payload_per_packet: int = 184,
    ) -> None:
        if payload is None:
            payload = bytes([(offset * 31 + pid) & 0xFF for offset in range(payload_size)])
        pes_bytes = build_pes(stream_id, payload, pts=pts, dts=dts)
        offset = 0
        first = True
        while offset < len(pes_bytes) or first:
            chunk = pes_bytes[offset : offset + max_payload_per_packet]
            pusi = first
            pcr = pcr_raw if first else None
            disc = discontinuity if first else False
            cc_override = None
            if corrupt_cc is not None and first:
                cc_override = corrupt_cc[0]
            self.raw_packet(
                pid,
                chunk,
                pusi=pusi,
                cc=cc_override,
                pcr_raw=pcr,
                discontinuity=disc,
            )
            if corrupt_cc is not None and first:
                self.cc[pid] = (corrupt_cc[1] + 1) & 0x0F
            offset += max_payload_per_packet if max_payload_per_packet < 184 else 184
            first = False
            if not pes_bytes[offset:] and not first:
                break
        # If full payload fits the first packet with custom packet size, one packet is enough.

    def add_adaptation_only(self, pid: int, *, pcr_raw: int | None = None, discontinuity: bool = False) -> None:
        self.raw_packet(pid, b"", adaptation_only=True, pcr_raw=pcr_raw, discontinuity=discontinuity)

    def add_null(self, count: int = 1) -> None:
        for _ in range(count):
            self.raw_packet(0x1FFF, b"\xFF" * 184, pusi=False, cc=self.cc.get(0x1FFF, 0) & 0x0F, tei=False)

    def add_tei_packet(self, pid: int, payload: bytes = b"\x00" * 184) -> None:
        self.raw_packet(pid, payload, tei=True)

    def bytes(self) -> bytes:
        return bytes(self.out)


# Helpers to damage a built stream.

def drop_packet_bytes(data: bytes, packet_index: int) -> bytes:
    start = packet_index * TS_PACKET_SIZE
    return data[:start] + data[start + TS_PACKET_SIZE :]


def corrupt_byte(data: bytes, index: int, value: int) -> bytes:
    buf = bytearray(data)
    buf[index] = value & 0xFF
    return bytes(buf)


def insert_bytes(data: bytes, index: int, garbage: bytes) -> bytes:
    return data[:index] + garbage + data[index:]


def set_packet_cc(data: bytes, packet_index: int, cc: int) -> bytes:
    buf = bytearray(data)
    buf[packet_index * TS_PACKET_SIZE + 3] = (buf[packet_index * TS_PACKET_SIZE + 3] & 0xF0) | (cc & 0x0F)
    return bytes(buf)


def set_packet_tei(data: bytes, packet_index: int) -> bytes:
    buf = bytearray(data)
    buf[packet_index * TS_PACKET_SIZE + 1] |= 0x80
    return bytes(buf)


def set_packet_sync(data: bytes, packet_index: int, value: int = 0x00) -> bytes:
    return corrupt_byte(data, packet_index * TS_PACKET_SIZE, value)


def set_discontinuity_indicator(data: bytes, packet_index: int) -> bytes:
    buf = bytearray(data)
    base = packet_index * TS_PACKET_SIZE
    buf[base + 3] = (buf[base + 3] & 0xCF) | 0x30  # adaptation + payload
    buf[base + 5] |= 0x80
    return bytes(buf)


def build_basic_ts(
    *,
    video_pid: int = 0x100,
    audio_pid: int = 0x101,
    pmt_pid: int = 0x1000,
    program_number: int = 1,
    video_pts_list: list[int] | None = None,
    audio_pts_list: list[int] | None = None,
    pcr_list: list[int] | None = None,
    include_pat_pmt: bool = True,
    audio_stream_type: int = 0x0F,
    video_stream_type: int = 0x1B,
    audio_stream_id: int = 0xC0,
    video_stream_id: int = 0xE0,
) -> bytes:
    """Create a small valid TS with PAT/PMT, PCR, one video and one audio PES per tick."""
    video_pts_list = video_pts_list or [90_000 + i * 36_000 for i in range(5)]
    audio_pts_list = audio_pts_list or [90_000 + i * 36_000 for i in range(5)]
    pcr_list = pcr_list or [27_000_000 * 1 + i * 2_700_000 // 5 for i in range(10)]
    builder = TSBuilder()
    if include_pat_pmt:
        builder.add_program_tables(
            {program_number: pmt_pid},
            {program_number: (video_pid, [(video_stream_type, video_pid), (audio_stream_type, audio_pid)])},
        )
    ticks = max(len(video_pts_list), len(audio_pts_list), max(1, len(pcr_list) // 2))
    for i in range(ticks):
        if i < len(pcr_list):
            builder.add_adaptation_only(video_pid, pcr_raw=pcr_list[i])
        if i < len(video_pts_list):
            builder.add_pes(
                video_pid,
                video_stream_id,
                pts=video_pts_list[i],
                dts=video_pts_list[i] - 1_800,
                payload_size=250 + (i % 3) * 15,
            )
        if i < len(audio_pts_list):
            builder.add_pes(
                audio_pid,
                audio_stream_id,
                pts=audio_pts_list[i],
                payload_size=180 + (i % 4) * 11,
            )
    builder.add_null(2)
    return builder.bytes()
