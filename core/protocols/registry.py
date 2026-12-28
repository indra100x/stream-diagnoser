from __future__ import annotations

from core.protocols.base import AdapterCapabilities, ProtocolAdapter
from core.protocols.dash import DASHAdapter
from core.protocols.file import FileAdapter
from core.protocols.hls import HLSAdapter
from core.protocols.http import HTTPAdapter, MpegTsHttpAdapter
from core.protocols.rtmp import RTMPAdapter
from core.protocols.rtp import RTPAdapter
from core.protocols.rtsp import RTSPAdapter
from core.protocols.srt import SRTAdapter


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: list[ProtocolAdapter] = []

    def register(self, adapter: ProtocolAdapter) -> None:
        self._adapters.append(adapter)

    @property
    def adapters(self) -> list[ProtocolAdapter]:
        return list(self._adapters)

    def find(self, source: str) -> ProtocolAdapter | None:
        if not source:
            return None
        for adapter in self._adapters:
            try:
                if adapter.can_handle(source):
                    return adapter
            except Exception:
                continue
        return None

    def capabilities(self) -> list[AdapterCapabilities]:
        return [a.capabilities() for a in self._adapters]

    def unsupported_reason(self, source: str) -> str:
        known = ", ".join(sorted({s for a in self._adapters for s in a.capabilities().supported_schemes}))
        return f"No adapter can handle this source in the current build. Known schemes: {known or 'none'}"


def create_default_registry() -> AdapterRegistry:
    registry = AdapterRegistry()
    for adapter in (
        HLSAdapter(),
        DASHAdapter(),
        RTSPAdapter(),
        RTPAdapter(),
        RTMPAdapter(),
        SRTAdapter(),
        MpegTsHttpAdapter(),
        HTTPAdapter(),
        FileAdapter(),
    ):
        registry.register(adapter)
    return registry
