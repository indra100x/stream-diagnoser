from __future__ import annotations

from dataclasses import dataclass, field

PID_PAT = 0x0000
PID_NIT = 0x0010
PAT_TABLE_ID = 0x00
PMT_TABLE_ID = 0x02


def crc32_mpeg2(data: bytes) -> int:
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte << 24
        for _ in range(8):
            if crc & 0x80000000:
                crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF
            else:
                crc = (crc << 1) & 0xFFFFFFFF
    return crc


@dataclass
class PSIError:
    kind: str  # crc_error | pat_malformed | pmt_malformed | section_malformed
    pid: int
    offset: int | None
    packet_index: int | None
    detail: str
    table_id: int | None = None


@dataclass
class ElementaryStream:
    stream_type: int
    pid: int
    descriptors: bytes = b""

    def to_dict(self) -> dict:
        return {"stream_type": self.stream_type, "pid": self.pid, "descriptor_bytes": len(self.descriptors)}


@dataclass
class PATInfo:
    transport_stream_id: int
    version_number: int
    programs: dict[int, int]  # program_number -> PMT PID
    offset: int
    packet_index: int
    network_pid: int | None = None

    def to_dict(self) -> dict:
        return {
            "transport_stream_id": self.transport_stream_id,
            "version_number": self.version_number,
            "programs": dict(self.programs),
            "offset": self.offset,
            "packet_index": self.packet_index,
            "network_pid": self.network_pid,
        }


@dataclass
class PMTInfo:
    program_number: int
    version_number: int
    pcr_pid: int
    streams: list[ElementaryStream]
    offset: int
    packet_index: int
    program_descriptors: bytes = b""

    def to_dict(self) -> dict:
        return {
            "program_number": self.program_number,
            "version_number": self.version_number,
            "pcr_pid": self.pcr_pid,
            "streams": [s.to_dict() for s in self.streams],
            "offset": self.offset,
            "packet_index": self.packet_index,
            "program_descriptor_bytes": len(self.program_descriptors),
        }


@dataclass
class _SectionAssembler:
    pid: int
    buffer: bytearray = field(default_factory=bytearray)
    expected_length: int | None = None
    last_offset: int | None = None

    def feed(self, payload: bytes, pusi: bool, offset: int, packet_index: int) -> list[tuple[bytes, int | None]]:
        sections: list[tuple[bytes, int | None]] = []
        if not payload:
            return sections
        pos = 0
        if pusi:
            pointer = payload[0]
            if pointer > len(payload) - 1:
                self.buffer.clear()
                self.expected_length = None
                return sections
            if pointer > 0 and self.buffer:
                self.buffer.extend(payload[1 : 1 + pointer])
                self._drain(sections, offset, packet_index)
            self.buffer.clear()
            self.expected_length = None
            pos = 1 + pointer
        elif not self.buffer:
            # Continuation without a started section: wait for PUSI.
            return sections
        self.last_offset = offset
        self.buffer.extend(payload[pos:])
        self._drain(sections, offset, packet_index)
        return sections

    def _drain(self, sections: list[tuple[bytes, int | None]], offset: int, packet_index: int) -> None:
        while True:
            if len(self.buffer) < 3:
                return
            if self.buffer[0] == 0xFF:
                self.buffer.clear()
                return
            section_length = ((self.buffer[1] & 0x0F) << 8) | self.buffer[2]
            total = 3 + section_length
            if total > 4096 or total < 4:
                self.buffer.clear()
                return
            if len(self.buffer) < total:
                return
            section = bytes(self.buffer[:total])
            del self.buffer[:total]
            sections.append((section, self.last_offset))


class PSIAnalyzer:
    """Incremental PAT/PMT section parser with CRC verification."""

    def __init__(self, max_errors: int = 500) -> None:
        self._assemblers: dict[int, _SectionAssembler] = {}
        self._pmt_pids: dict[int, int] = {}  # pmt pid -> program_number
        self.pat: PATInfo | None = None
        self.pmts: dict[int, PMTInfo] = {}
        self.errors: list[PSIError] = []
        self.pat_versions_seen: list[int] = []
        self.errors_dropped = 0
        self._max_errors = max_errors
        self.pmt_pids_seen: list[int] = []

    def _record_error(self, err: PSIError) -> None:
        if len(self.errors) < self._max_errors:
            self.errors.append(err)
        else:
            self.errors_dropped += 1

    def feed(self, packet) -> None:
        pid = packet.pid
        if not packet.has_payload:
            return
        if pid == PID_PAT or pid in self._pmt_pids:
            assembler = self._assemblers.get(pid)
            if assembler is None:
                assembler = _SectionAssembler(pid=pid)
                self._assemblers[pid] = assembler
            sections = assembler.feed(packet.payload, packet.payload_unit_start_indicator, packet.offset, packet.packet_index)
            for section, offset in sections:
                self._handle_section(pid, section, offset or packet.offset, packet.packet_index)

    def _handle_section(self, pid: int, section: bytes, offset: int, packet_index: int) -> None:
        if len(section) < 4:
            self._record_error(PSIError("section_malformed", pid, offset, packet_index, "section too short"))
            return
        table_id = section[0]
        section_syntax = bool(section[1] & 0x80)
        section_length = ((section[1] & 0x0F) << 8) | section[2]
        if not section_syntax:
            return
        if len(section) != 3 + section_length or section_length < 9:
            self._record_error(PSIError("section_malformed", pid, offset, packet_index, "section length field inconsistent", table_id))
            return
        crc = crc32_mpeg2(section)
        if crc != 0:
            self._record_error(
                PSIError("crc_error", pid, offset, packet_index, f"CRC-32 mismatch (expected remainder 0, got 0x{crc:08x})", table_id)
            )
            return
        body = section[3:-4]
        if pid == PID_PAT and table_id == PAT_TABLE_ID:
            self._parse_pat(body, offset, packet_index)
        elif table_id == PMT_TABLE_ID:
            self._parse_pmt(body, offset, packet_index, pid)

    def _parse_pat(self, body: bytes, offset: int, packet_index: int) -> None:
        if len(body) < 5:
            self._record_error(PSIError("pat_malformed", PID_PAT, offset, packet_index, "PAT body too short"))
            return
        tsid = (body[0] << 8) | body[1]
        version = (body[2] >> 1) & 0x1F
        if version not in self.pat_versions_seen:
            self.pat_versions_seen.append(version)
        programs: dict[int, int] = {}
        network_pid: int | None = None
        cursor = 5
        if (len(body) - cursor) % 4 != 0:
            self._record_error(PSIError("pat_malformed", PID_PAT, offset, packet_index, "PAT program loop is not a multiple of 4 bytes"))
            return
        while cursor + 4 <= len(body):
            program_number = (body[cursor] << 8) | body[cursor + 1]
            pid = ((body[cursor + 2] & 0x1F) << 8) | body[cursor + 3]
            cursor += 4
            if program_number == 0:
                network_pid = pid
            else:
                programs[program_number] = pid
                if pid in self._pmt_pids:
                    self._pmt_pids[pid] = program_number
                elif pid not in self._pmt_pids:
                    self._pmt_pids[pid] = program_number
                    self.pmt_pids_seen.append(pid)
        self.pat = PATInfo(
            transport_stream_id=tsid,
            version_number=version,
            programs=programs,
            offset=offset,
            packet_index=packet_index,
            network_pid=network_pid,
        )

    def _parse_pmt(self, body: bytes, offset: int, packet_index: int, pid: int) -> None:
        if len(body) < 9:
            self._record_error(PSIError("pmt_malformed", pid, offset, packet_index, "PMT body too short"))
            return
        program_number = (body[0] << 8) | body[1]
        version = (body[2] >> 1) & 0x1F
        pcr_pid = ((body[5] & 0x1F) << 8) | body[6]
        program_info_length = ((body[7] & 0x0F) << 8) | body[8]
        cursor = 9 + program_info_length
        if cursor > len(body):
            self._record_error(PSIError("pmt_malformed", pid, offset, packet_index, "program_info_length exceeds section"))
            return
        program_descriptors = body[9:cursor]
        streams: list[ElementaryStream] = []
        while cursor < len(body):
            if cursor + 5 > len(body):
                self._record_error(PSIError("pmt_malformed", pid, offset, packet_index, "truncated elementary stream entry"))
                return
            stream_type = body[cursor]
            elementary_pid = ((body[cursor + 1] & 0x1F) << 8) | body[cursor + 2]
            es_info_length = ((body[cursor + 3] & 0x0F) << 8) | body[cursor + 4]
            cursor += 5
            if cursor + es_info_length > len(body):
                self._record_error(PSIError("pmt_malformed", pid, offset, packet_index, "es_info_length exceeds section"))
                return
            descriptors = body[cursor : cursor + es_info_length]
            cursor += es_info_length
            streams.append(ElementaryStream(stream_type=stream_type, pid=elementary_pid, descriptors=descriptors))
        self.pmts[program_number] = PMTInfo(
            program_number=program_number,
            version_number=version,
            pcr_pid=pcr_pid,
            streams=streams,
            offset=offset,
            packet_index=packet_index,
            program_descriptors=program_descriptors,
        )
        if pid not in self._pmt_pids:
            self._pmt_pids[pid] = program_number

    def is_pmt_pid(self, pid: int) -> bool:
        return pid in self._pmt_pids

    def stream_types_by_pid(self) -> dict[int, int]:
        mapping: dict[int, int] = {}
        for pmt in self.pmts.values():
            for stream in pmt.streams:
                mapping[stream.pid] = stream.stream_type
        return mapping

    def summary(self) -> dict:
        return {
            "pat_present": self.pat is not None,
            "programs": self.pat.programs if self.pat else {},
            "pmt_count": len(self.pmts),
            "pmt_pids": sorted(self._pmt_pids.keys()),
            "psi_errors": len(self.errors),
            "psi_errors_dropped": self.errors_dropped,
        }
