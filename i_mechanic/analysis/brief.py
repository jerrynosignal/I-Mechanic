"""Build the legacy-compatible engineering brief from canonical telemetry."""
from __future__ import annotations

import os

import numpy as np

from ..telemetry.model import TelemetrySession
from .metrics import finite_percentile, mean_finite, native_window, resample, robust

_G = 9.80665
_PA_TO_PSI = 1.0 / 6894.757
_CORNERS = ("LF", "RF", "LR", "RR")


def build_brief(session: TelemetrySession) -> dict:
	"""Build setup metrics without reading files or extrapolating channels."""
	required = [
		"speed", "throttle", "brake", "steer_angle", "rpm", "accel_lat",
		"yaw_rate", "tc_active", "abs_active",
		*(f"tyre_temp.{corner}" for corner in _CORNERS),
		*(f"tyre_pressure.{corner}" for corner in _CORNERS),
		*(f"brake_temp.{corner}" for corner in _CORNERS),
		*(f"susp_travel.{corner}" for corner in _CORNERS),
		*(f"wheel_speed.{corner}" for corner in _CORNERS),
		*(f"bumpstop_dn_ride.{corner}" for corner in _CORNERS),
		*(f"bumpstop_up_ride.{corner}" for corner in _CORNERS),
	]
	missing = [name for name in required if name not in session.channels]
	channel_durations = [
		len(channel.data) / channel.freq
		for channel in session.channels.values()
		if channel.freq > 0
	]
	rates = [channel.freq for channel in session.channels.values() if channel.freq > 0]
	data_quality = {
		"channel_count": len(session.coverage.present),
		"available_channels": sorted(session.coverage.present.values()),
		"missing_required_channels": missing,
		"sample_rates_hz": {
			"min": round(min(rates), 3) if rates else 0.0,
			"max": round(max(rates), 3) if rates else 0.0,
		},
		"channel_duration_s": {
			"min": round(min(channel_durations), 3) if channel_durations else 0.0,
			"max": round(max(channel_durations), 3) if channel_durations else 0.0,
		},
		"status": "incomplete" if missing else "partial" if session.coverage.partial else "ready",
		"confidence": "low" if missing or session.coverage.partial else "provisional",
	}
	if missing:
		return {"error": "Telemetry file is missing required channels.", "data_quality": data_quality}

	speed = session.channels["speed"]
	speed_values = np.asarray(speed.data, dtype=float)
	speed_times = np.arange(speed_values.size, dtype=float) / speed.freq
	moving = speed_values > 2.0
	if not moving.any():
		return {"error": "No driving data (speed never exceeds 2 m/s) in this file."}
	moving_indices = np.flatnonzero(moving)
	start_s, end_s = float(speed_times[moving_indices[0]]), float(speed_times[moving_indices[-1]])
	target_times = np.arange(start_s, end_s, 1 / 20.0)
	if target_times.size == 0:
		return {"error": "No driving data (speed window is shorter than one analysis sample)."}

	def samples(name: str) -> np.ndarray:
		return resample(session.channels[name], target_times)

	def window(name: str) -> np.ndarray:
		return native_window(session.channels[name], start_s, end_s)

	def active_percent(values: np.ndarray, threshold: float = 0.05) -> float:
		finite = np.asarray(values, dtype=float)
		finite = finite[np.isfinite(finite)]
		return float(np.mean(finite > threshold) * 100) if finite.size else float("nan")

	speed_grid = samples("speed")
	throttle = samples("throttle")
	brake = samples("brake")
	steer_deg = np.rad2deg(samples("steer_angle"))
	rpm = samples("rpm")
	lateral_g = np.abs(samples("accel_lat")) / _G
	yaw_rate = samples("yaw_rate")
	tc = samples("tc_active")
	abs_active = samples("abs_active")

	complete_laps = [lap for lap in session.laps if lap.complete and lap.duration is not None]
	best_lap = min(complete_laps, key=lambda lap: lap.duration) if complete_laps else None
	lap_aggregate_records = []
	for lap in session.laps:
		speed_lap = native_window(session.channels["speed"], lap.t_start, lap.t_end)
		brake_lap = native_window(session.channels["brake"], lap.t_start, lap.t_end)
		temp_lap = native_window(session.channels["tyre_temp.LF"], lap.t_start, lap.t_end)
		pressure_lap = native_window(session.channels["tyre_pressure.LF"], lap.t_start, lap.t_end) * _PA_TO_PSI
		lap_aggregate_records.append({
			"number": lap.number,
			"speed_kmh_avg": round(robust(speed_lap) * 3.6, 1) if speed_lap.size else None,
			"speed_kmh_max": round(finite_percentile(speed_lap, 99) * 3.6, 1) if speed_lap.size else None,
			"brake_avg_pct": round(robust(brake_lap), 1) if brake_lap.size else None,
			"lf_tyre_temp_c_mean": round(robust(temp_lap), 1) if temp_lap.size else None,
			"lf_tyre_pressure_psi_mean": round(robust(pressure_lap), 2) if pressure_lap.size else None,
		})

	lap_aggregates_by_number = {record["number"]: record for record in lap_aggregate_records}
	lap_records = [
		{
			"number": lap.number,
			"t_start_s": round(lap.t_start, 3),
			"t_end_s": round(lap.t_end, 3),
			"duration_s": round(lap.duration, 3) if lap.duration is not None else None,
			"complete": lap.complete,
			"delta_to_best_s": (
				round(lap.duration - best_lap.duration, 3)
				if lap.complete and lap.duration is not None and best_lap is not None
				else None
			),
			**lap_aggregates_by_number[lap.number],
		}
		for lap in session.laps
	]
	brief = {
		"file": os.path.basename(session.source),
		"venue": session.meta.track,
		"event_vehicle": session.meta.event_vehicle,
		"datetime": session.meta.started_at,
		"driving_time_s": round(end_s - start_s, 1),
		"driving_segments": int(np.sum(np.diff(np.concatenate([[0], moving.astype(int)])) == 1)),
		"speed_kmh_avg": round(robust(speed_grid) * 3.6, 1),
		"speed_kmh_max": round(finite_percentile(speed_grid, 99) * 3.6, 1),
		"data_quality": data_quality,
		"warnings": list(session.warnings),
		"laps": lap_records,
		"lap_count": len(session.laps),
		"best_lap": (
			{
				"number": best_lap.number,
				"duration_s": round(best_lap.duration, 3),
			}
			if best_lap is not None
			else None
		),
		"lap_aggregates": lap_aggregate_records,
	}

	tyres = {}
	for corner in _CORNERS:
		temperature = samples(f"tyre_temp.{corner}")
		pressure = samples(f"tyre_pressure.{corner}") * _PA_TO_PSI
		start_index = int(np.percentile(np.arange(len(pressure)), 5)) if len(pressure) else 0
		end_index = int(np.percentile(np.arange(len(pressure)), 95)) if len(pressure) else 0
		tyres[corner] = {
			"temp_c_mean": round(robust(temperature), 1),
			"temp_c_max": round(finite_percentile(temperature, 99), 1),
			"press_psi_mean": round(robust(pressure), 2),
			"press_psi_start": round(float(pressure[start_index]), 2) if len(pressure) else 0.0,
			"press_psi_end": round(float(pressure[end_index]), 2) if len(pressure) else 0.0,
		}

	front_temp = np.mean([tyres[corner]["temp_c_mean"] for corner in ("LF", "RF")])
	rear_temp = np.mean([tyres[corner]["temp_c_mean"] for corner in ("LR", "RR")])
	brief["tyres"] = tyres
	brief["temp_balance"] = {
		"front_avg_c": round(front_temp, 1),
		"rear_avg_c": round(rear_temp, 1),
		"front_rear_delta_c": round(front_temp - rear_temp, 1),
		"left_right_front_delta_c": round(tyres["LF"]["temp_c_mean"] - tyres["RF"]["temp_c_mean"], 1),
		"left_right_rear_delta_c": round(tyres["LR"]["temp_c_mean"] - tyres["RR"]["temp_c_mean"], 1),
	}
	brief["brake_temps_c"] = {
		corner: round(robust(samples(f"brake_temp.{corner}")), 0)
		for corner in _CORNERS
	}
	brief["inputs"] = {
		"throttle_avg_pct": round(robust(throttle), 1),
		"throttle_wot_pct": round(active_percent(throttle, 95), 1),
		"throttle_smoothness_std": round(float(np.nanstd(throttle)), 1),
		"brake_avg_pct": round(robust(brake), 1),
		"brake_peak_pct": round(finite_percentile(brake, 99), 1),
		"steer_abs_avg_deg": round(robust(np.abs(steer_deg)), 1),
		"steer_peak_deg": round(finite_percentile(np.abs(steer_deg), 99), 1),
		"rpm_avg": round(robust(rpm), 0),
		"rpm_max": round(finite_percentile(rpm, 99), 0),
	}
	brief["electronics"] = {
		"tc_active_pct": round(active_percent(tc), 1),
		"abs_active_pct": round(active_percent(abs_active), 1),
	}

	wheel_speeds = {corner: samples(f"wheel_speed.{corner}") for corner in _CORNERS}
	accelerating = throttle > 80
	front_speed = (wheel_speeds["LF"] + wheel_speeds["RF"]) / 2
	rear_speed = (wheel_speeds["LR"] + wheel_speeds["RR"]) / 2
	slip = rear_speed - front_speed
	slip_samples = slip[accelerating & np.isfinite(slip)]
	brief["wheel_slip"] = {
		"rear_over_front_under_accel_kmh": round(mean_finite(slip_samples) * 3.6, 1) if slip_samples.size else 0.0,
		"peak_rear_slip_kmh": round(finite_percentile(slip_samples, 95) * 3.6, 1) if slip_samples.size else 0.0,
		"lf_vs_rf_speed_diff_kmh": round(mean_finite(np.abs(wheel_speeds["LF"] - wheel_speeds["RF"])) * 3.6, 2),
	}

	suspension = {}
	for corner in _CORNERS:
		travel_mm = window(f"susp_travel.{corner}") * 1000.0
		up_channel = session.channels[f"bumpstop_up_ride.{corner}"]
		down_channel = session.channels[f"bumpstop_dn_ride.{corner}"]
		contact_rate = max(up_channel.freq, down_channel.freq)
		contact_times = np.arange(start_s, end_s, 1 / contact_rate)
		up_contact = resample(up_channel, contact_times)
		down_contact = resample(down_channel, contact_times)
		has_contact_data = np.isfinite(up_contact) & np.isfinite(down_contact)
		either_contact = (up_contact > 0.5) | (down_contact > 0.5)
		suspension[corner] = {
			"travel_min_mm": round(finite_percentile(travel_mm, 1), 1),
			"travel_max_mm": round(finite_percentile(travel_mm, 99), 1),
			"travel_range_mm": round(finite_percentile(travel_mm, 99) - finite_percentile(travel_mm, 1), 1),
			"bumpstop_hits_pct": round(float(np.mean(either_contact[has_contact_data]) * 100), 1) if has_contact_data.any() else float("nan"),
			"bumpstop_up_ride_pct": round(active_percent(up_contact, 0.5), 1),
			"bumpstop_dn_ride_pct": round(active_percent(down_contact, 0.5), 1),
		}
	brief["suspension"] = suspension

	with np.errstate(divide="ignore", invalid="ignore"):
		steer_to_yaw = np.abs(steer_deg) / (np.abs(yaw_rate) + 1e-3)
	steer_to_yaw = steer_to_yaw[np.isfinite(steer_to_yaw)]
	brief["balance_proxy"] = {
		"steer_to_yaw_ratio_mean": round(float(np.percentile(steer_to_yaw, 50)), 1) if steer_to_yaw.size else 0.0,
		"cornering_g_lat_mean": round(robust(lateral_g), 2),
		"cornering_g_lat_peak": round(finite_percentile(lateral_g, 99), 2),
	}
	return brief