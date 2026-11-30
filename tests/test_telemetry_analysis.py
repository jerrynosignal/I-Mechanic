from __future__ import annotations

import unittest

import numpy as np

from i_mechanic.analysis.brief import build_brief
from i_mechanic.analysis.metrics import resample
from i_mechanic.telemetry import canonical
from i_mechanic.telemetry.model import Channel, Coverage, SessionMeta, TelemetrySession


def make_session() -> TelemetrySession:
    channels = {}
    for name, (unit, _meaning) in canonical.VOCABULARY.items():
        if name.startswith("engine.") or name in {"tyre_wear.LF", "tyre_wear.RF", "tyre_wear.LR", "tyre_wear.RR"}:
            continue
        if name.startswith("bumpstop_"):
            values = np.zeros(200)
            if name == "bumpstop_up_ride.LR":
                values[:100] = 1
            if name == "bumpstop_dn_ride.LR":
                values[100:] = 1
            rate = 200
        elif name.startswith("susp_travel."):
            values = np.full(200, 0.04)
            rate = 200
        elif name == "speed":
            values = np.full(20, 10.0)
            rate = 20
        else:
            values = np.full(20, 1.0)
            if name.startswith("tyre_pressure."):
                values.fill(180_000)
            if name.startswith("brake_temp."):
                values.fill(400)
            if name.startswith("tyre_temp."):
                values.fill(80)
            rate = 20
        channels[name] = Channel(values, rate, unit, name)
    coverage = Coverage(present={name: name for name in channels})
    return TelemetrySession("acc", "synthetic.ld", SessionMeta(track="Spa"), channels, coverage)


class TelemetryAnalysisTests(unittest.TestCase):
    def test_resample_does_not_repeat_edge_values(self):
        channel = Channel(np.array([12.0]), 1.0, "m/s", "SPEED")
        values = resample(channel, np.array([0.0, 0.5, 1.0]))
        self.assertEqual(values[0], 12.0)
        self.assertTrue(np.isnan(values[1:]).all())

    def test_brief_reports_both_stop_directions_and_their_union(self):
        brief = build_brief(make_session())
        rear_left = brief["suspension"]["LR"]
        self.assertEqual(rear_left["bumpstop_up_ride_pct"], 52.6)
        self.assertEqual(rear_left["bumpstop_dn_ride_pct"], 47.4)
        self.assertEqual(rear_left["bumpstop_hits_pct"], 100.0)
        self.assertEqual(brief["data_quality"]["status"], "ready")

    def test_synthetic_golden_brief_values(self):
        brief = build_brief(make_session())
        self.assertEqual(brief["speed_kmh_avg"], 36.0)
        self.assertEqual(brief["tyres"]["LF"]["temp_c_mean"], 80.0)
        self.assertEqual(brief["tyres"]["LF"]["press_psi_mean"], 26.11)
        self.assertEqual(brief["suspension"]["LF"]["travel_min_mm"], 40.0)
        self.assertEqual(brief["suspension"]["LF"]["travel_max_mm"], 40.0)

    def test_brief_downgrades_confidence_when_required_data_is_partial(self):
        session = make_session()
        session.coverage.partial["speed"] = "non_finite_samples"

        brief = build_brief(session)

        self.assertEqual(brief["data_quality"]["status"], "partial")
        self.assertEqual(brief["data_quality"]["confidence"], "low")


if __name__ == "__main__":
    unittest.main()