"""Unit declaration, cross-checking, and plausibility validation.

The rule that governs this module (audit §L3 / §R1): a unit is trustworthy only
when three layers agree — (1) the adapter's declared map, (2) the file's own
label when it is meaningful, and (3) numerical plausibility. ACC is the first
proof that labels cannot be trusted on their own: ``G_LAT``/``G_LON`` are
labelled ``m/s2`` but are really g, and ``TYRE_PRESS_*`` is labelled ``..`` but
is really psi.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Unit:
    """A unit declaration: dimension plus the factor to convert to canonical."""

    dimension: str
    factor: float  # value_in_canonical = value * factor
    label: str  # canonical unit label, e.g. "m/s", "degC", "Pa", "rad"
    source_label: str | None = None  # adapter's interpretation of source values


# Canonical unit per dimension (audit §5.2). Temperature canonical is degC (not
# Kelvin) to match the domain; this is the "SI-ish" choice the audit already made.
_CANONICAL: dict[str, Unit] = {
    "speed": Unit("speed", 1.0, "m/s"),
    "temperature": Unit("temperature", 1.0, "degC"),
    "pressure": Unit("pressure", 1.0, "Pa"),
    "length": Unit("length", 1.0, "m"),
    "acceleration": Unit("acceleration", 1.0, "m/s2"),
    "angular_rate": Unit("angular_rate", 1.0, "rad/s"),
    "angle": Unit("angle", 1.0, "rad"),
    "rotational_speed": Unit("rotational_speed", 1.0, "rpm"),
    "force": Unit("force", 1.0, "N"),
    "percent": Unit("percent", 1.0, "%"),
    "flag": Unit("flag", 1.0, "1"),
    "count": Unit("count", 1.0, "1"),
    "time": Unit("time", 1.0, "s"),
}

# Recognised file labels -> (dimension, factor to canonical). Keys are lower-cased
# and stripped. Labels that carry no unit information map to None.
_UNITS: dict[str, tuple[str, float] | None] = {
    "m/s": ("speed", 1.0),
    "km/h": ("speed", 1.0 / 3.6),
    "mph": ("speed", 0.44704),
    "degc": ("temperature", 1.0),
    "c": ("temperature", 1.0),
    "pa": ("pressure", 1.0),
    "kpa": ("pressure", 1000.0),
    "bar": ("pressure", 100_000.0),
    "psi": ("pressure", 6894.757),
    "mm": ("length", 0.001),
    "cm": ("length", 0.01),
    "m": ("length", 1.0),
    "g": ("acceleration", 9.80665),
    "m/s2": ("acceleration", 1.0),
    "rad/s": ("angular_rate", 1.0),
    "deg/s": ("angular_rate", 3.141592653589793 / 180.0),
    "deg": ("angle", 3.141592653589793 / 180.0),
    "rad": ("angle", 1.0),
    "rpm": ("rotational_speed", 1.0),
    "1/min": ("rotational_speed", 1.0),
    "n": ("force", 1.0),
    "%": ("percent", 1.0),
    "s": ("time", 1.0),
    "1": ("count", 1.0),
    "..": None,
    "": None,
    "no": None,
}

# Inclusive plausibility ranges in *canonical* units. Values outside these are
# `suspect` rather than silently reported (audit §L3).
_PLAUSIBLE: dict[str, tuple[float, float]] = {
    "speed": (-120.0, 120.0),  # m/s (allow reverse and signed wheel speed)
    "temperature": (-60.0, 1000.0),  # degC
    "pressure": (50_000.0, 400_000.0),  # Pa (~7..58 psi)
    "length": (-1.0, 1.0),  # m (suspension channels may use a signed datum)
    "acceleration": (-100.0, 100.0),  # m/s2 (~10 g)
    "angular_rate": (-20.0, 20.0),  # rad/s
    "angle": (-6.2832, 6.2832),  # rad
    "rotational_speed": (0.0, 20_000.0),  # rpm
    "force": (-50_000.0, 50_000.0),  # N
    "percent": (0.0, 100.0),
    "flag": (0.0, 1.0),
    "count": (0.0, 1e9),
    "time": (0.0, 1e9),
}

# Labels that legitimately carry no unit in ACC/MoTeC exports and therefore must
# not trigger a mismatch when the adapter declares a unit.
_UNLABELED = {"..", "", "no", None}


def canonical(dimension: str) -> Unit:
    """Return the canonical unit spec for a dimension, raising on unknown ones."""
    try:
        return _CANONICAL[dimension]
    except KeyError as exc:
        raise ValueError(f"Unknown unit dimension: {dimension}") from exc


def convert(values: np.ndarray, unit: Unit) -> np.ndarray:
    """Convert source values to the canonical unit declared by ``unit``."""
    return np.asarray(values, dtype=np.float64) * unit.factor


def parse_label(label: str | None) -> tuple[str, float] | None:
    """Return (dimension, factor) for a file unit label, or None if meaningless."""
    if label is None:
        return None
    return _UNITS.get(str(label).strip().lower())


def cross_check(unit: Unit, file_label: str | None) -> tuple[str, str]:
    """Compare a declared Unit against the file's own label.

    Returns ``(status, message)`` where status is ``ok``, ``override`` (the file
    label disagrees on the specific unit or dimension and the adapter's
    declaration wins), or ``mismatch`` (the label is unrecognised). Comparing the
    factor, not just the dimension, is what catches ACC's ``G_LAT`` labelled
    ``m/s2`` while the values are really g.
    """
    if file_label in _UNLABELED:
        declared = unit.source_label or unit.label
        return "ok", f"file label carries no unit; adapter source unit {declared!r} used"
    parsed = parse_label(file_label)
    if parsed is None:
        return "mismatch", f"unrecognised file unit {file_label!r}"
    dim, factor = parsed
    if dim == unit.dimension and abs(factor - unit.factor) < 1e-9:
        return "ok", "file label agrees with adapter declaration"
    if dim == unit.dimension:
        declared = unit.source_label or unit.label
        return "override", f"file says {file_label!r}, adapter interprets source as {declared!r}"
    declared = unit.source_label or unit.label
    return "override", f"file says {dim!r}, adapter interprets source as {declared!r}"


def plausible(unit: Unit, values: np.ndarray) -> tuple[bool, str]:
    """Return (ok, reason) checking values against the dimension's plausible range."""
    arr = np.asarray(values, dtype=float)
    if arr.size == 0:
        return False, "no samples"
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        return False, "all samples non-finite"
    lo, hi = _PLAUSIBLE[unit.dimension]
    canonical_vals = finite * unit.factor
    out = int(np.sum((canonical_vals < lo) | (canonical_vals > hi)))
    if out == 0:
        return True, "ok"
    pct = 100.0 * out / finite.size
    return False, f"{out} of {finite.size} samples ({pct:.1f}%) outside {lo}..{hi} {canonical(unit.dimension).label}"
