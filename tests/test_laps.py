from __future__ import annotations

import unittest
from pathlib import Path

from i_mechanic.analysis.laps import detect_laps, read_ldx_beacons
from i_mechanic.telemetry.adapters.acc import ACCAdapter


class LapTests(unittest.TestCase):
    def test_mustang_sidecar_recovers_lap_boundaries(self):
        root = Path(r"C:\Users\User\Documents\Assetto Corsa Competizione\MoTeC")
        path = root / "Spa-ford_mustang_gt3-6-2026.09.18-16.40.33.ld"
        if not path.is_file():
            self.skipTest("Local Mustang log unavailable")

        session = ACCAdapter().load(path)
        durations = [lap.duration for lap in session.laps]

        self.assertEqual(len(session.laps), 7)
        self.assertEqual([round(duration, 2) for duration in durations], [155.81, 147.09, 149.15, 142.48, 141.76, 143.03, 141.55])
        self.assertEqual(session.meta.lap_count, 7)
        self.assertTrue(all(lap.complete for lap in session.laps[:-1]))

    def test_porsche_sidecar_precedes_raw_clock_fallback(self):
        root = Path(r"C:\Users\User\Documents\Assetto Corsa Competizione\MoTeC")
        path = root / "Paul_Ricard-porsche_991ii_gt3_r-5-2026.11.12-18.01.03.ld"
        if not path.is_file():
            self.skipTest("Local Porsche log unavailable")

        beacons = read_ldx_beacons(path)
        session = ACCAdapter().load(path)

        self.assertEqual([round(time, 2) for time in beacons], [126.81, 248.32, 371.02, 503.64])
        self.assertEqual(len(session.laps), 5)
        self.assertTrue(all(lap.complete for lap in session.laps[:4]))
        self.assertFalse(session.laps[-1].complete)

    def test_fallback_uses_lap_clock_resets_when_no_sidecar_exists(self):
        import tempfile

        import numpy as np

        from i_mechanic.telemetry.model import (
            Channel,
            Coverage,
            SessionMeta,
            TelemetrySession,
        )

        clock = np.asarray([0.0, 1.0, 2.0, 0.0, 1.0, 2.0])
        source_channel = Channel(clock, 1.0, "s", "TIME")
        session = TelemetrySession(
            sim="acc",
            source=str(Path(tempfile.gettempdir()) / "no-sidecar.ld"),
            meta=SessionMeta(duration_s=5.0),
            channels={"lap_clock": source_channel},
            coverage=Coverage(present={"lap_clock": "TIME"}),
        )

        laps = detect_laps(session)

        self.assertGreaterEqual(len(laps), 1)

    def test_no_clock_and_no_beacon_returns_empty_laps(self):
        from i_mechanic.telemetry.model import (
            Coverage,
            SessionMeta,
            TelemetrySession,
        )

        session = TelemetrySession(
            sim="acc",
            source="missing-sidecar.ld",
            meta=SessionMeta(duration_s=100),
            channels={},
            coverage=Coverage(),
        )

        laps = detect_laps(session)

        self.assertEqual(laps, [])
        self.assertIsNone(session.meta.lap_count)


if __name__ == "__main__":
    unittest.main()
