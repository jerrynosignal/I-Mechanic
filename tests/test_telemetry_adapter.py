from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

from i_mechanic.telemetry.adapters.acc import ACCAdapter
from ldparser.ldparser import ldData


class FakeChannel:
    def __init__(self, name, data, freq, unit=".."):
        self.name = name
        self.data = np.asarray(data, dtype=float)
        self.freq = freq
        self.unit = unit


class AccAdapterTests(unittest.TestCase):
    def load_channels(self, channels):
        parsed = SimpleNamespace(
            channs=channels,
            head=SimpleNamespace(venue="Spa", event=None, driver="Driver", vehicleid=""),
        )
        with patch("i_mechanic.telemetry.adapters.acc.ldData.fromfile", return_value=parsed):
            return ACCAdapter().load("session.ld")

    def test_maps_channels_into_canonical_units_and_preserves_provenance(self):
        session = self.load_channels([
            FakeChannel("SPEED", [0, 10, 20, 30], 60, "m/s"),
            FakeChannel("TYRE_PRESS_LF", [25, 26], 20, ".."),
            FakeChannel("SUS_TRAVEL_LR", [-2, 77], 200, "mm"),
            FakeChannel("STEERANGLE", [-90, 90], 60, "deg"),
            FakeChannel("G_LAT", [-2, 2], 20, "m/s2"),
        ])

        self.assertEqual(session.sim, "acc")
        self.assertEqual(session.meta.track, "Spa")
        self.assertAlmostEqual(session.meta.duration_s, 4 / 60)
        self.assertEqual(session.channels["tyre_pressure.LF"].unit, "Pa")
        self.assertTrue(np.allclose(session.channels["tyre_pressure.LF"].data, np.array([25, 26]) * 6894.757))
        self.assertTrue(np.allclose(session.channels["susp_travel.LR"].data, [-0.002, 0.077]))
        self.assertTrue(np.allclose(session.channels["steer_angle"].data, [-np.pi / 2, np.pi / 2]))
        self.assertTrue(np.allclose(session.channels["accel_lat"].data, np.array([-2, 2]) * 9.80665))
        self.assertEqual(session.channels["tyre_pressure.LF"].source_name, "TYRE_PRESS_LF")
        self.assertIn("accel_lat", session.coverage.present)
        self.assertIn("G_LAT: file says 'm/s2', adapter interprets source as 'g'", session.warnings)

    def test_marks_empty_channels_missing_and_long_channels_partial(self):
        session = self.load_channels([
            FakeChannel("SPEED", [0, 10, 20, 30], 10, "m/s"),
            FakeChannel("BRAKE", [], 0, "%"),
            FakeChannel("TIME", list(range(20)), 10, ".."),
        ])

        self.assertEqual(session.coverage.missing["brake"], "empty_channel")
        self.assertIn("lap_clock", session.coverage.partial)
        self.assertTrue(any("duration_mismatch" in warning for warning in session.warnings))
        self.assertAlmostEqual(session.meta.duration_s, 0.4)

    def test_marks_non_finite_samples_and_unmapped_canonical_channels(self):
        session = self.load_channels([
            FakeChannel("SPEED", [0, np.nan, 20], 10, "m/s"),
        ])

        self.assertIn("non_finite_samples: 1 of 3", session.coverage.partial["speed"])
        self.assertEqual(session.coverage.missing["tyre_wear.LF"], "not_recorded")
        self.assertTrue(any("non-finite samples" in warning for warning in session.warnings))

    def test_marks_constant_zero_lap_beacon_as_unusable(self):
        session = self.load_channels([
            FakeChannel("SPEED", [0, 10, 20], 10, "m/s"),
            FakeChannel("LAP_BEACON", [0, 0, 0], 100, ".."),
        ])

        self.assertIn("constant_zero_signal", session.coverage.partial["lap_beacon"])
        self.assertEqual(session.channels["lap_beacon"].quality, "suspect")

    def test_reads_synthetic_ld_through_vendored_parser(self):
        frame = pd.DataFrame({
            "SPEED": [0.0, 10.0, 20.0],
            "TYRE_PRESS_LF": [25.0, 26.0, 27.0],
            "SUS_TRAVEL_LR": [-2.0, 10.0, 77.0],
        })
        parsed = ldData.frompd(frame)
        source_units = {"SPEED": "m/s", "TYRE_PRESS_LF": "..", "SUS_TRAVEL_LR": "mm"}
        for channel in parsed.channs:
            channel.freq = 20
            channel.unit = source_units[channel.name]

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.ld"
            parsed.write(str(path))
            session = ACCAdapter().load(path)

        self.assertEqual(session.channels["speed"].source_name, "SPEED")
        self.assertTrue(np.allclose(session.channels["tyre_pressure.LF"].data, np.array([25, 26, 27]) * 6894.757))
        self.assertTrue(np.allclose(session.channels["susp_travel.LR"].data, [-0.002, 0.01, 0.077]))
        self.assertEqual(session.coverage.missing["brake"], "not_recorded")


if __name__ == "__main__":
    unittest.main()