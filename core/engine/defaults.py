from __future__ import annotations

import logging

from core.diagnostics.audio import AudioDiagnosticsModule
from core.diagnostics.base import DiagnosticModule
from core.diagnostics.bitrate import BitrateDiagnosticsModule
from core.diagnostics.media import MediaProbeModule
from core.diagnostics.timestamps import TimestampDiagnosticsModule
from core.diagnostics.transport import TransportDiagnosticsModule
from core.diagnostics.video import VideoDiagnosticsModule
from core.engine.event_bus import EventBus
from core.engine.orchestrator import Orchestrator
from core.engine.session_manager import SessionManager
from core.protocols.registry import AdapterRegistry, create_default_registry


def default_modules() -> list[DiagnosticModule]:
    """Return a fresh ordered list of built-in diagnostic modules."""
    return [
        MediaProbeModule(),
        TransportDiagnosticsModule(),
        TimestampDiagnosticsModule(),
        BitrateDiagnosticsModule(),
        AudioDiagnosticsModule(),
        VideoDiagnosticsModule(),
    ]


def register_default_modules(orchestrator: Orchestrator) -> Orchestrator:
    for module in default_modules():
        orchestrator.register_module(module)
    return orchestrator


def create_default_orchestrator(
    session_manager: SessionManager,
    event_bus: EventBus,
    *,
    logger: logging.Logger | None = None,
    registry: AdapterRegistry | None = None,
) -> Orchestrator:
    orchestrator = Orchestrator(session_manager, event_bus, logger=logger)
    for adapter in (registry or create_default_registry()).adapters:
        orchestrator.register_adapter(adapter)
    register_default_modules(orchestrator)
    return orchestrator
