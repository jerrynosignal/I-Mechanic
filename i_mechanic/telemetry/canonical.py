"""The canonical channel vocabulary.

One place, no sim names. Adapters map their source channels onto these names;
analysis only ever reads these names. Adding a sim is then a new adapter file,
never a change to analysis (audit §5.5).

Corner order is ACC's ``LF, RF, LR, RR`` (front-left, front-right, rear-left,
rear-right). A future adapter for a sim that exposes ``FL, FR, RL, RR`` maps
onto these same keys.
"""
from __future__ import annotations

CORNERS = ["LF", "RF", "LR", "RR"]

# Canonical channel name -> (unit label, one-line meaning). This is the initial
# vocabulary; it grows as adapters demand, but never with a sim's own names.
VOCABULARY: dict[str, tuple[str, str]] = {
    # Motion & inputs
    "speed": ("m/s", "vehicle speed"),
    "throttle": ("%", "throttle position"),
    "brake": ("%", "brake position"),
    "clutch": ("%", "clutch position"),
    "steer_angle": ("rad", "steering wheel angle"),
    "gear": ("1", "selected gear"),
    "rpm": ("rpm", "engine speed"),
    # Acceleration & rotation
    "accel_lat": ("m/s2", "lateral acceleration (right-positive)"),
    "accel_long": ("m/s2", "longitudinal acceleration (forward-positive)"),
    "yaw_rate": ("rad/s", "yaw rate"),
    # Tyres
    "tyre_temp.LF": ("degC", "front-left tyre air temperature"),
    "tyre_temp.RF": ("degC", "front-right tyre air temperature"),
    "tyre_temp.LR": ("degC", "rear-left tyre air temperature"),
    "tyre_temp.RR": ("degC", "rear-right tyre air temperature"),
    "tyre_pressure.LF": ("Pa", "front-left tyre pressure"),
    "tyre_pressure.RF": ("Pa", "front-right tyre pressure"),
    "tyre_pressure.LR": ("Pa", "rear-left tyre pressure"),
    "tyre_pressure.RR": ("Pa", "rear-right tyre pressure"),
    "tyre_wear.LF": ("%", "front-left tyre wear"),
    "tyre_wear.RF": ("%", "front-right tyre wear"),
    "tyre_wear.LR": ("%", "rear-left tyre wear"),
    "tyre_wear.RR": ("%", "rear-right tyre wear"),
    # Brakes
    "brake_temp.LF": ("degC", "front-left brake temperature"),
    "brake_temp.RF": ("degC", "front-right brake temperature"),
    "brake_temp.LR": ("degC", "rear-left brake temperature"),
    "brake_temp.RR": ("degC", "rear-right brake temperature"),
    "brake_bias": ("%", "brake bias"),
    # Suspension
    "susp_travel.LF": ("m", "front-left suspension travel"),
    "susp_travel.RF": ("m", "front-right suspension travel"),
    "susp_travel.LR": ("m", "rear-left suspension travel"),
    "susp_travel.RR": ("m", "rear-right suspension travel"),
    "ride_height.front": ("m", "front ride height"),
    "ride_height.rear": ("m", "rear ride height"),
    # Wheels & slip
    "wheel_speed.LF": ("m/s", "front-left wheel speed"),
    "wheel_speed.RF": ("m/s", "front-right wheel speed"),
    "wheel_speed.LR": ("m/s", "rear-left wheel speed"),
    "wheel_speed.RR": ("m/s", "rear-right wheel speed"),
    "wheel_slip.LF": ("1", "front-left wheel slip ratio"),
    "wheel_slip.RF": ("1", "front-right wheel slip ratio"),
    "wheel_slip.LR": ("1", "rear-left wheel slip ratio"),
    "wheel_slip.RR": ("1", "rear-right wheel slip ratio"),
    # Electronics
    "tc_active": ("1", "traction control intervening (flag)"),
    "abs_active": ("1", "ABS intervening (flag)"),
    "engine_map": ("1", "engine map setting"),
    # Bumpstops (ACC-specific, kept here so analysis stays sim-agnostic)
    "bumpstop_force.LF": ("N", "front-left bumpstop force (signed)"),
    "bumpstop_force.RF": ("N", "front-right bumpstop force (signed)"),
    "bumpstop_force.LR": ("N", "rear-left bumpstop force (signed)"),
    "bumpstop_force.RR": ("N", "rear-right bumpstop force (signed)"),
    "bumpstop_up_ride.LF": ("1", "front-left on droop stop (flag)"),
    "bumpstop_up_ride.RF": ("1", "front-right on droop stop (flag)"),
    "bumpstop_up_ride.LR": ("1", "rear-left on droop stop (flag)"),
    "bumpstop_up_ride.RR": ("1", "rear-right on droop stop (flag)"),
    "bumpstop_dn_ride.LF": ("1", "front-left on bump stop (flag)"),
    "bumpstop_dn_ride.RF": ("1", "front-right on bump stop (flag)"),
    "bumpstop_dn_ride.LR": ("1", "rear-left on bump stop (flag)"),
    "bumpstop_dn_ride.RR": ("1", "rear-right on bump stop (flag)"),
    # Laps & position
    "lap_number": ("1", "completed lap count"),
    "lap_time": ("s", "last lap time (recorded)"),
    "lap_clock": ("s", "per-lap clock that resets at the line"),
    "lap_beacon": ("1", "lap beacon marker (present-but-often-dead)"),
    "sector_time": ("s", "current sector time"),
    "track_position": ("1", "fractional track position 0..1"),
    "distance": ("m", "distance travelled"),
    "gps_lat": ("deg", "GPS latitude"),
    "gps_long": ("deg", "GPS longitude"),
    # Fuel
    "fuel": ("l", "fuel level"),
    "fuel_use": ("l/s", "fuel use rate"),
    # Engine telemetry (ACC torque-curve internals; semantics not yet verified)
    "engine.en_et": ("1", "engine telemetry EN_ET"),
    "engine.en_tl": ("1", "engine telemetry EN_TL"),
    "engine.en_td": ("1", "engine telemetry EN_TD"),
    "engine.en_tb": ("1", "engine telemetry EN_TB"),
    "engine.en_tw": ("1", "engine telemetry EN_TW"),
    "engine.en_w": ("1", "engine telemetry EN_W"),
    "engine.en_dy": ("1", "engine telemetry EN_Dy"),
    "engine.en_ap": ("1", "engine telemetry EN_AP"),
    "engine.en_gr": ("1", "engine telemetry EN_GR"),
}


def corner_names(base: str) -> dict[str, str]:
    """Expand a dotted corner template into its four canonical names.

    ``corner_names("tyre_temp")`` -> ``{"LF": "tyre_temp.LF", ...}``.
    """
    return {corner: f"{base}.{corner}" for corner in CORNERS}
