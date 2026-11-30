"""ACC MoTeC ``.ld`` adapter."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ldparser.ldparser import ldData

from ...analysis.laps import detect_laps
from .. import canonical
from ..model import SUSPECT, Channel, Coverage, SessionMeta, TelemetrySession
from ..units import Unit, convert, cross_check, plausible
from ..units import canonical as canonical_unit

_G = 9.80665
_PSI_TO_PA = 6894.757
_MM_TO_M = 0.001
_DEG_TO_RAD = np.pi / 180.0
_TIMELINE_TOLERANCE = 0.02


@dataclass(frozen=True)
class ChannelSpec:
    canonical_name: str
    unit: Unit


def _spec(
    name: str,
    dimension: str,
    factor: float = 1.0,
    source_label: str | None = None,
) -> ChannelSpec:
    return ChannelSpec(name, Unit(dimension, factor, canonical_unit(dimension).label, source_label))


ACC_CHANNELS: dict[str, ChannelSpec] = {
    "SPEED": _spec("speed", "speed"),
    "THROTTLE": _spec("throttle", "percent"),
    "BRAKE": _spec("brake", "percent"),
    "CLUTCH": _spec("clutch", "percent"),
    "STEERANGLE": _spec("steer_angle", "angle", _DEG_TO_RAD, "deg"),
    "GEAR": _spec("gear", "count"),
    "RPMS": _spec("rpm", "rotational_speed"),
    "G_LAT": _spec("accel_lat", "acceleration", _G, "g"),
    "G_LON": _spec("accel_long", "acceleration", _G, "g"),
    "ROTY": _spec("yaw_rate", "angular_rate"),
    "TC": _spec("tc_active", "flag"),
    "ABS": _spec("abs_active", "flag"),
    "TIME": _spec("lap_clock", "time"),
    "LAP_BEACON": _spec("lap_beacon", "flag"),
    "TYRE_TAIR_LF": _spec("tyre_temp.LF", "temperature"),
    "TYRE_TAIR_RF": _spec("tyre_temp.RF", "temperature"),
    "TYRE_TAIR_LR": _spec("tyre_temp.LR", "temperature"),
    "TYRE_TAIR_RR": _spec("tyre_temp.RR", "temperature"),
    "TYRE_PRESS_LF": _spec("tyre_pressure.LF", "pressure", _PSI_TO_PA, "psi"),
    "TYRE_PRESS_RF": _spec("tyre_pressure.RF", "pressure", _PSI_TO_PA, "psi"),
    "TYRE_PRESS_LR": _spec("tyre_pressure.LR", "pressure", _PSI_TO_PA, "psi"),
    "TYRE_PRESS_RR": _spec("tyre_pressure.RR", "pressure", _PSI_TO_PA, "psi"),
    "BRAKE_TEMP_LF": _spec("brake_temp.LF", "temperature"),
    "BRAKE_TEMP_RF": _spec("brake_temp.RF", "temperature"),
    "BRAKE_TEMP_LR": _spec("brake_temp.LR", "temperature"),
    "BRAKE_TEMP_RR": _spec("brake_temp.RR", "temperature"),
    "SUS_TRAVEL_LF": _spec("susp_travel.LF", "length", _MM_TO_M, "mm"),
    "SUS_TRAVEL_RF": _spec("susp_travel.RF", "length", _MM_TO_M, "mm"),
    "SUS_TRAVEL_LR": _spec("susp_travel.LR", "length", _MM_TO_M, "mm"),
    "SUS_TRAVEL_RR": _spec("susp_travel.RR", "length", _MM_TO_M, "mm"),
    "WHEEL_SPEED_LF": _spec("wheel_speed.LF", "speed"),
    "WHEEL_SPEED_RF": _spec("wheel_speed.RF", "speed"),
    "WHEEL_SPEED_LR": _spec("wheel_speed.LR", "speed"),
    "WHEEL_SPEED_RR": _spec("wheel_speed.RR", "speed"),
    "BUMPSTOP_FORCE_LF": _spec("bumpstop_force.LF", "force"),
    "BUMPSTOP_FORCE_RF": _spec("bumpstop_force.RF", "force"),
    "BUMPSTOP_FORCE_LR": _spec("bumpstop_force.LR", "force"),
    "BUMPSTOP_FORCE_RR": _spec("bumpstop_force.RR", "force"),
    "BUMPSTOPUP_RIDE_LF": _spec("bumpstop_up_ride.LF", "flag"),
    "BUMPSTOPUP_RIDE_RF": _spec("bumpstop_up_ride.RF", "flag"),
    "BUMPSTOPUP_RIDE_LR": _spec("bumpstop_up_ride.LR", "flag"),
    "BUMPSTOPUP_RIDE_RR": _spec("bumpstop_up_ride.RR", "flag"),
    "BUMPSTOPDN_RIDE_LF": _spec("bumpstop_dn_ride.LF", "flag"),
    "BUMPSTOPDN_RIDE_RF": _spec("bumpstop_dn_ride.RF", "flag"),
    "BUMPSTOPDN_RIDE_LR": _spec("bumpstop_dn_ride.LR", "flag"),
    "BUMPSTOPDN_RIDE_RR": _spec("bumpstop_dn_ride.RR", "flag"),
    "EN_ET": _spec("engine.en_et", "count"),
    "EN_TL": _spec("engine.en_tl", "count"),
    "EN_TD": _spec("engine.en_td", "count"),
    "EN_TB": _spec("engine.en_tb", "count"),
    "EN_TW": _spec("engine.en_tw", "count"),
    "EN_W": _spec("engine.en_w", "count"),
    "EN_Dy": _spec("engine.en_dy", "count"),
    "EN_AP": _spec("engine.en_ap", "count"),
    "EN_GR": _spec("engine.en_gr", "count"),
}


class ACCAdapter:
    """Map ACC's MoTeC export channels into the shared telemetry model."""

    def __init__(self, timeline_tolerance: float = _TIMELINE_TOLERANCE):
        if timeline_tolerance < 0:
            raise ValueError("timeline_tolerance must be non-negative")
        self.timeline_tolerance = timeline_tolerance

    def load(self, path: str | Path) -> TelemetrySession:
        source = Path(path)
        parsed = ldData.fromfile(str(source))
        source_channels = {channel.name: channel for channel in parsed.channs}
        channels: dict[str, Channel] = {}
        coverage = Coverage()
        warnings: list[str] = []

        def mark_partial(name: str, reason: str) -> None:
            previous = coverage.partial.get(name)
            coverage.partial[name] = f"{previous}; {reason}" if previous else reason

        for canonical_name in canonical.VOCABULARY:
            coverage.missing[canonical_name] = "not_recorded"

        for source_name, source_channel in source_channels.items():
            spec = ACC_CHANNELS.get(source_name)
            if spec is None:
                continue
            data = np.asarray(source_channel.data, dtype=np.float64)
            if data.size == 0:
                coverage.missing[spec.canonical_name] = "empty_channel"
                continue
            if not np.isfinite(source_channel.freq) or source_channel.freq <= 0:
                coverage.missing[spec.canonical_name] = "invalid_sample_rate"
                warnings.append(f"{source_name}: invalid sample rate")
                continue

            values = convert(data, spec.unit)
            quality = "ok"
            non_finite_count = int(np.sum(~np.isfinite(values)))
            if non_finite_count:
                mark_partial(
                    spec.canonical_name,
                    f"non_finite_samples: {non_finite_count} of {values.size}",
                )
                warnings.append(f"{source_name}: {non_finite_count} non-finite samples")
            status, message = cross_check(spec.unit, source_channel.unit)
            if status == "override":
                warnings.append(f"{source_name}: {message}")
            elif status == "mismatch":
                quality = SUSPECT
                mark_partial(spec.canonical_name, f"unit_mismatch: {message}")
                warnings.append(f"{source_name}: {message}")

            valid, reason = plausible(spec.unit, data)
            if not valid:
                quality = SUSPECT
                mark_partial(spec.canonical_name, f"implausible_values: {reason}")
                warnings.append(f"{source_name}: implausible values ({reason})")

            if spec.canonical_name == "lap_beacon" and np.all(values == 0):
                quality = SUSPECT
                mark_partial(spec.canonical_name, "constant_zero_signal")

            canonical_label = canonical.VOCABULARY.get(spec.canonical_name, (spec.unit.label, ""))[0]
            channels[spec.canonical_name] = Channel(
                data=values,
                freq=float(source_channel.freq),
                unit=canonical_label,
                source_name=source_name,
                quality=quality,
            )
            coverage.present[spec.canonical_name] = source_name
            coverage.missing.pop(spec.canonical_name, None)

        speed = channels.get("speed")
        duration_s = None
        if speed is None:
            warnings.append("session timeline unavailable: SPEED is missing or empty")
        else:
            duration_s = len(speed.data) / speed.freq
            for name, channel in channels.items():
                channel_duration_s = len(channel.data) / channel.freq
                relative_difference = abs(channel_duration_s - duration_s) / duration_s if duration_s else 0.0
                if relative_difference > self.timeline_tolerance:
                    reason = (
                        f"duration_mismatch: {channel_duration_s:.3f}s versus "
                        f"session {duration_s:.3f}s"
                    )
                    mark_partial(name, reason)
                    warnings.append(f"{channel.source_name}: {reason}")

        header = parsed.head
        event = getattr(header, "event", None)
        venue = getattr(header, "venue", "") or ""
        event_venue = getattr(event, "venue", None)
        vehicle = getattr(event_venue, "vehicle", None)
        car = getattr(vehicle, "id", "") or getattr(header, "vehicleid", "") or ""
        meta = SessionMeta(
            track=str(venue),
            car=str(car),
            driver=str(getattr(header, "driver", "") or ""),
            event_vehicle=str(event) if event else "",
            started_at=str(getattr(header, "datetime", "") or ""),
            duration_s=duration_s,
            sample_rates={name: channel.freq for name, channel in channels.items()},
        )
        session = TelemetrySession(
            sim="acc",
            source=str(source),
            meta=meta,
            channels=channels,
            coverage=coverage,
            warnings=warnings,
        )
        session.laps = detect_laps(session)
        if session.laps:
            session.meta.lap_count = len(session.laps)
        return session