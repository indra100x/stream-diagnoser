from __future__ import annotations

from dataclasses import dataclass

TS_PACKET_SIZE = 188
TS_SYNC_BYTE = 0x47
PID_NULL = 0x1FFF

AFC_RESERVED = 0b00
AFC_PAYLOAD_ONLY = 0b01
AFC_ADAPTATION_ONLY = 0b10
AFC_ADAPTATION_AND_PAYLOAD = 0b11


@dataclass
class PCRSample:
    base: int
    extension: int
    raw: int

    @property
    def seconds(self) -> float:
        return self.raw / 27_000_000.0

    def to_dict(self) -> dict:
        return {"base": self.base, "extension": self.extension, "raw": self.raw}


@dataclass
class AdaptationField:
    length: int
    discontinuity_indicator: bool = False
    random_access_indicator: bool = False
    es_priority_indicator: bool = False
    pcr_flag: bool = False
    pcr: PCRSample | None = None
    opcr_flag: bool = False
    splicing_point_flag: bool = False
    transport_private_data_flag: bool = False
    adaptation_field_extension_flag: bool = False
    malformed: bool = False
    raw: bytes = b""

    @property
    def has_pcr(self) -> bool:
        return self.pcr_flag and self.pcr is not None


@dataclass
class TSPacket:
    offset: int
    packet_index: int
    sync_byte: int
    transport_error_indicator: bool
    payload_unit_start_indicator: bool
    transport_priority: bool
    pid: int
    scrambling_control: int
    adaptation_field_control: int
    continuity_counter: int
    adaptation: AdaptationField | None = None
    payload: bytes = b""

    @property
    def has_payload(self) -> bool:
        return self.adaptation_field_control in (AFC_PAYLOAD_ONLY, AFC_ADAPTATION_AND_PAYLOAD)

    @property
    def has_adaptation(self) -> bool:
        return self.adaptation_field_control in (AFC_ADAPTATION_ONLY, AFC_ADAPTATION_AND_PAYLOAD)

    @property
    def is_null(self) -> bool:
        return self.pid == PID_NULL


@dataclass
class SyncLossIssue:
    offset: int
    skipped_bytes: int
    resync_offset: int
    packet_index: int
    reason: str = "sync byte missing"


@dataclass
class TruncatedPacketIssue:
    offset: int
    remaining_bytes: int
    packet_index: int


@dataclass
class PacketParseIssue:
    offset: int
    packet_index: int
    pid: int
    detail: str


def parse_packet(raw: bytes | bytearray | memoryview, offset: int, packet_index: int) -> tuple[TSPacket, list[PacketParseIssue]]:
    """Parse one 188-byte TS packet. Returns packet and any structural issues."""
    if len(raw) != TS_PACKET_SIZE:
        raise ValueError(f"TS packet must be {TS_PACKET_SIZE} bytes, got {len(raw)}")
    data = bytes(raw)
    issues: list[PacketParseIssue] = []
    sync = data[0]
    tei = bool(data[1] & 0x80)
    pusi = bool(data[1] & 0x40)
    priority = bool(data[1] & 0x20)
    pid = ((data[1] & 0x1F) << 8) | data[2]
    scrambling = (data[3] >> 6) & 0x03
    afc = (data[3] >> 4) & 0x03
    cc = data[3] & 0x0F

    adaptation: AdaptationField | None = None
    payload = b""
    if afc == AFC_RESERVED:
        issues.append(PacketParseIssue(offset, packet_index, pid, "adaptation_field_control=00 (reserved)"))
    elif afc == AFC_PAYLOAD_ONLY:
        payload = data[4:]
    elif afc == AFC_ADAPTATION_ONLY:
        adaptation = _parse_adaptation(data, offset, packet_index, pid, issues)
    elif afc == AFC_ADAPTATION_AND_PAYLOAD:
        adaptation = _parse_adaptation(data, offset, packet_index, pid, issues)
        if adaptation is not None:
            start = 4 + 1 + adaptation.length
            if start <= TS_PACKET_SIZE:
                payload = data[start:]
            else:
                issues.append(
                    PacketParseIssue(offset, packet_index, pid, f"adaptation field length {adaptation.length} overruns packet")
                )
                adaptation.malformed = True

    packet = TSPacket(
        offset=offset,
        packet_index=packet_index,
        sync_byte=sync,
        transport_error_indicator=tei,
        payload_unit_start_indicator=pusi,
        transport_priority=priority,
        pid=pid,
        scrambling_control=scrambling,
        adaptation_field_control=afc,
        continuity_counter=cc,
        adaptation=adaptation,
        payload=payload,
    )
    return packet, issues


def _parse_adaptation(
    data: bytes,
    offset: int,
    packet_index: int,
    pid: int,
    issues: list[PacketParseIssue],
) -> AdaptationField:
    length = data[4]
    if length > 183:
        issues.append(PacketParseIssue(offset, packet_index, pid, f"adaptation_field_length {length} > 183"))
        return AdaptationField(length=length, malformed=True, raw=data[5:])
    raw = data[5 : 5 + length]
    af = AdaptationField(length=length, raw=raw)
    if length == 0:
        return af
    flags = raw[0]
    af.discontinuity_indicator = bool(flags & 0x80)
    af.random_access_indicator = bool(flags & 0x40)
    af.es_priority_indicator = bool(flags & 0x20)
    af.pcr_flag = bool(flags & 0x10)
    af.opcr_flag = bool(flags & 0x08)
    af.splicing_point_flag = bool(flags & 0x04)
    af.transport_private_data_flag = bool(flags & 0x02)
    af.adaptation_field_extension_flag = bool(flags & 0x01)
    cursor = 1
    if af.pcr_flag:
        if len(raw) < cursor + 6:
            issues.append(PacketParseIssue(offset, packet_index, pid, "PCR flag set but adaptation field too short"))
            af.malformed = True
        else:
            b = raw[cursor : cursor + 6]
            base = (b[0] << 25) | (b[1] << 17) | (b[2] << 9) | (b[3] << 1) | (b[4] >> 7)
            ext = ((b[4] & 0x01) << 8) | b[5]
            af.pcr = PCRSample(base=base, extension=ext, raw=base * 300 + ext)
            cursor += 6
    if af.opcr_flag:
        cursor += 6
    if af.splicing_point_flag:
        cursor += 1
    if af.transport_private_data_flag:
        if len(raw) >= cursor + 1:
            private_len = raw[cursor]
            cursor += 1 + private_len
    if af.adaptation_field_extension_flag:
        if len(raw) >= cursor + 1:
            ext_len = raw[cursor]
            cursor += 1 + ext_len
    if cursor > len(raw):
        af.malformed = True
        issues.append(PacketParseIssue(offset, packet_index, pid, "adaptation field flags reference bytes beyond field length"))
    return af


class TSFramer:
    """Incremental 188-byte MPEG-TS packet framer with resynchronization."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._base_offset = 0
        self._aligned = False
        self._ever_synced = False
        self._skipped = 0
        self._loss_start: int | None = None
        self._packet_index = 0
        self.sync_losses: list[SyncLossIssue] = []
        self.truncated_packets: list[TruncatedPacketIssue] = []
        self.packet_parse_issues: list[PacketParseIssue] = []
        self._sync_losses_dropped = 0
        self._max_issues = 1000

    @property
    def absolute_offset(self) -> int:
        return self._base_offset

    @property
    def packet_index(self) -> int:
        return self._packet_index

    def feed(self, data: bytes) -> list[TSPacket]:
        if not data:
            return []
        self._buffer.extend(data)
        packets: list[TSPacket] = []
        while True:
            if not self._aligned:
                if not self._try_resync():
                    break
            if len(self._buffer) < TS_PACKET_SIZE:
                break
            if self._buffer[0] != TS_SYNC_BYTE:
                self._enter_loss(self._base_offset)
                continue
            raw = bytes(self._buffer[:TS_PACKET_SIZE])
            offset = self._base_offset
            idx = self._packet_index
            del self._buffer[:TS_PACKET_SIZE]
            self._base_offset += TS_PACKET_SIZE
            self._packet_index += 1
            packet, issues = parse_packet(raw, offset, idx)
            packets.append(packet)
            self._record_parse_issues(issues)
        return packets

    def _enter_loss(self, offset: int) -> None:
        self._aligned = False
        if self._loss_start is None:
            self._loss_start = offset

    def _try_resync(self) -> bool:
        buf = self._buffer
        n = len(buf)
        if n == 0:
            return False
        # Search for a verified packet alignment (sync byte at packet start and
        # at the next packet boundary), or accept byte 0 when starting a stream.
        verified = -1
        for i in range(n):
            if buf[i] != TS_SYNC_BYTE:
                continue
            nxt = i + TS_PACKET_SIZE
            if not self._ever_synced and i == 0:
                verified = 0
                break
            if nxt < n:
                if buf[nxt] == TS_SYNC_BYTE:
                    verified = i
                    break
            elif n == TS_PACKET_SIZE and i == 0:
                verified = 0
                break
        if verified >= 0:
            if verified > 0:
                if self._loss_start is None:
                    self._loss_start = self._base_offset
                self._skipped += verified
                del buf[:verified]
                self._base_offset += verified
            if self._skipped > 0:
                loss_start = self._loss_start if self._loss_start is not None else self._base_offset
                issue = SyncLossIssue(
                    offset=loss_start,
                    skipped_bytes=self._skipped,
                    resync_offset=self._base_offset,
                    packet_index=self._packet_index,
                    reason="expected 0x47 sync byte at packet boundary; resynchronized",
                )
                self._record_sync_loss(issue)
            self._loss_start = None
            self._skipped = 0
            self._aligned = True
            self._ever_synced = True
            return True
        # No verified alignment yet. Find the earliest byte that could start one.
        first = -1
        for i in range(n):
            if buf[i] == TS_SYNC_BYTE:
                first = i
                break
        if first < 0:
            if self._loss_start is None:
                self._loss_start = self._base_offset
            self._skipped += n
            del buf[:n]
            self._base_offset += n
            return False
        if first > 0:
            if self._loss_start is None:
                self._loss_start = self._base_offset
            self._skipped += first
            del buf[:first]
            self._base_offset += first
            return self._try_resync()
        # first == 0 but not yet verifiable. If enough data exists and the next
        # packet boundary is not a sync byte, this was a false sync; skip it.
        if n >= TS_PACKET_SIZE + 1:
            if self._loss_start is None:
                self._loss_start = self._base_offset
            self._skipped += 1
            del buf[:1]
            self._base_offset += 1
            return self._try_resync()
        return False

    def _record_sync_loss(self, issue: SyncLossIssue) -> None:
        if len(self.sync_losses) < self._max_issues:
            self.sync_losses.append(issue)
        else:
            self._sync_losses_dropped += 1

    def _record_parse_issues(self, issues: list[PacketParseIssue]) -> None:
        for issue in issues:
            if len(self.packet_parse_issues) < self._max_issues:
                self.packet_parse_issues.append(issue)

    def finalize(self) -> None:
        if not self._buffer:
            return
        if self._aligned and len(self._buffer) < TS_PACKET_SIZE:
            self.truncated_packets.append(
                TruncatedPacketIssue(
                    offset=self._base_offset,
                    remaining_bytes=len(self._buffer),
                    packet_index=self._packet_index,
                )
            )
        elif not self._aligned:
            # Remaining bytes never synchronized.
            loss_start = self._loss_start if self._loss_start is not None else self._base_offset
            skipped = self._skipped + len(self._buffer)
            if skipped > 0:
                self._record_sync_loss(
                    SyncLossIssue(
                        offset=loss_start,
                        skipped_bytes=skipped,
                        resync_offset=loss_start + skipped,
                        packet_index=self._packet_index,
                        reason="trailing bytes without valid sync byte",
                    )
                )
        elif len(self._buffer) >= TS_PACKET_SIZE:
            # Full packet(s) left only when finalize called after feed; shouldn't normally happen.
            pass
        self._buffer.clear()
        self._aligned = False
        self._loss_start = None
        self._skipped = 0

    def stats(self) -> dict:
        return {
            "packets_framed": self._packet_index,
            "bytes_framed": self._packet_index * TS_PACKET_SIZE,
            "unframed_bytes": len(self._buffer),
            "sync_losses": len(self.sync_losses),
            "sync_losses_dropped": self._sync_losses_dropped,
        }
