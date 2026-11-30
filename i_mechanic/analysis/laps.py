"""Lap segmentation for canonical telemetry sessions."""
from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree

import numpy as np

from ..telemetry.model import Lap, TelemetrySession

_LDX_MARKER_SCALE = 1_000_000.0


def read_ldx_beacons(source: str | Path) -> list[float]:
    """Read recorded lap-beacon times from a sibling ACC .ldx sidecar."""
    path = Path(source)
    sidecar = path.with_suffix(".ldx")
    if not sidecar.is_file():
        return []
    try:
        root = ElementTree.parse(sidecar).getroot()
    except (ElementTree.ParseError, OSError):
        return []

    times: list[float] = []
    for marker in root.iter("Marker"):
        if marker.get("ClassName") != "BCN":
            continue
        raw_time = marker.get("Time")
        if not raw_time:
            continue
        try:
            time_s = float(raw_time) / _LDX_MARKER_SCALE
        except ValueError:
            continue
        if np.isfinite(time_s) and time_s >= 0:
            times.append(time_s)
    return sorted(set(times))


def detect_laps(session: TelemetrySession) -> list[Lap]:
    """Populate laps from recorded beacons, falling back to lap-clock resets."""
    duration = session.meta.duration_s
    if duration is None or duration <= 0:
        return []

    beacon_times = [time for time in read_ldx_beacons(session.source) if time <= duration]
    if beacon_times:
        session.warnings.append("laps: boundaries from recorded ACC .ldx beacons")
        boundaries = [0.0, *beacon_times, duration]
        laps: list[Lap] = []
        for index, (start, end) in enumerate(zip(boundaries, boundaries[1:])):
            complete = index < len(beacon_times)
            laps.append(Lap(index + 1, start, end, round(end - start, 6), complete=complete))
        return laps

    lap_clock = session.channels.get("lap_clock")
    if lap_clock is None:
        return []
    values = np.asarray(lap_clock.data, dtype=float)
    if values.size < 2:
        return []

    reset_indices = np.flatnonzero(np.diff(values) < -1.0)
    reset_times = reset_indices / lap_clock.freq
    reset_times = reset_times[(reset_times > 0) & (reset_times <= duration)]
    if reset_times.size == 0:
        return []

    boundaries = [0.0, *(float(time) for time in reset_times)]
    laps: list[Lap] = []
    for index, start in enumerate(boundaries):
        end = boundaries[index + 1] if index + 1 < len(boundaries) else duration
        laps.append(Lap(index + 1, start, end, round(end - start, 6), complete=index + 1 < len(boundaries)))

    return laps
