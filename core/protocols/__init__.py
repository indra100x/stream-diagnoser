from core.protocols.base import (
    AcquisitionOptions,
    AcquisitionResult,
    AcquisitionStats,
    AdapterCapabilities,
    ChunkCallback,
    ProtocolAdapter,
)
from core.protocols.registry import AdapterRegistry, create_default_registry

__all__ = [
    "AcquisitionOptions",
    "AcquisitionResult",
    "AcquisitionStats",
    "AdapterCapabilities",
    "ChunkCallback",
    "ProtocolAdapter",
    "AdapterRegistry",
    "create_default_registry",
]
