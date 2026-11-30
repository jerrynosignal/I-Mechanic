"""Numerical helpers shared by offline and live telemetry analysis."""
from __future__ import annotations

import numpy as np

from ..telemetry.model import Channel


def robust(values: np.ndarray, upper_percentile: float = 99.0) -> float:
    """Mean after clipping extreme values, ignoring non-finite samples."""
    finite = np.asarray(values, dtype=float)
    finite = finite[np.isfinite(finite)]
    if finite.size == 0:
        return float("nan")
    low, high = np.percentile(finite, [1.0, upper_percentile])
    trimmed = finite[(finite >= low) & (finite <= high)]
    return float(trimmed.mean()) if trimmed.size else float(finite.mean())


def resample(channel: Channel, target_times: np.ndarray) -> np.ndarray:
    """Interpolate only within the recorded sample span; uncovered times are NaN."""
    values = np.asarray(channel.data, dtype=float)
    result = np.full(target_times.shape, np.nan, dtype=float)
    if values.size == 0 or channel.freq <= 0:
        return result
    source_times = np.arange(values.size, dtype=float) / channel.freq
    valid = (target_times >= source_times[0]) & (target_times <= source_times[-1])
    result[valid] = np.interp(target_times[valid], source_times, values)
    return result


def native_window(channel: Channel, start_s: float, end_s: float) -> np.ndarray:
    """Return samples whose native timestamps fall inside a session window."""
    values = np.asarray(channel.data, dtype=float)
    if values.size == 0 or channel.freq <= 0:
        return np.array([], dtype=float)
    times = np.arange(values.size, dtype=float) / channel.freq
    return values[(times >= start_s) & (times <= end_s)]


def finite_percentile(values: np.ndarray, percentile: float) -> float:
    finite = np.asarray(values, dtype=float)
    finite = finite[np.isfinite(finite)]
    return float(np.percentile(finite, percentile)) if finite.size else float("nan")


def mean_finite(values: np.ndarray) -> float:
    finite = np.asarray(values, dtype=float)
    finite = finite[np.isfinite(finite)]
    return float(finite.mean()) if finite.size else float("nan")