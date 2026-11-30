"""Core telemetry data model.

This is the object that crosses the adapter/analysis boundary (audit §5.2).
Adapters build it from files or live sources; analysis reads it and never
touches a file. Nothing is ever zero-filled: an absent channel is simply absent
from ``channels`` and recorded in ``coverage.missing``.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

# Channel quality states (audit §5.2).
OK = "ok"
RESAMPLED = "resampled"
INTERPOLATED = "interpolated"
SUSPECT = "suspect"


@dataclass(frozen=True, eq=False)
class Channel:
    """One telemetry channel: a 1-D time-ordered array plus its metadata.

    ``data`` is float64, time-ordered, and converted to the canonical unit named
    by ``unit``. ``source_name`` is the name in the file, kept for provenance
    and for debugging a sim update that renames a channel.
    """

    data: np.ndarray
    freq: float
    unit: str
    source_name: str
    quality: str = OK


@dataclass
class Coverage:
    """What the session has, is missing, or can only partially use.

    All three maps are keyed by canonical channel name. ``present`` maps to the
    source channel name; ``missing`` and ``partial`` map to a machine-readable
    reason string.
    """

    present: dict[str, str] = field(default_factory=dict)
    missing: dict[str, str] = field(default_factory=dict)
    partial: dict[str, str] = field(default_factory=dict)

    def has(self, name: str) -> bool:
        return name in self.present

    def require(self, *names: str) -> list[str]:
        """Return the names that are absent, for a non-vetoing requirement check."""
        return [n for n in names if n not in self.present]

    def score(self) -> float:
        """0..1 fraction of known channels that are usable, for brief confidence."""
        total = len(self.present) + len(self.missing) + len(self.partial)
        return len(self.present) / total if total else 0.0


@dataclass
class Lap:
    """A lap boundary. ``duration`` is None when the boundary is inferred."""

    number: int
    t_start: float
    t_end: float
    duration: float | None = None
    sectors: list[float] | None = None
    complete: bool = True


@dataclass
class SessionMeta:
    """Recoverable facts about the session (track, car, driver, timing)."""

    track: str = ""
    car: str = ""
    driver: str = ""
    event_vehicle: str = ""  # raw header string, kept for parity with the old brief
    started_at: str = ""
    duration_s: float | None = None
    lap_count: int | None = None
    sample_rates: dict[str, float] = field(default_factory=dict)


@dataclass
class TelemetrySession:
    """A session: the data, its provenance, coverage, laps, and warnings."""

    sim: str
    source: str
    meta: SessionMeta
    channels: dict[str, Channel]
    coverage: Coverage
    laps: list[Lap] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
