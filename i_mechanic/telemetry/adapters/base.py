"""Adapter contract for turning simulation exports into telemetry sessions."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from ..model import TelemetrySession


class SimAdapter(Protocol):
    """A file adapter maps source channels but does not calculate metrics."""

    def load(self, path: str | Path) -> TelemetrySession:
        """Load a telemetry file into canonical channels and metadata."""