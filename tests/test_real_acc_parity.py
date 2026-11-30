from __future__ import annotations

import os
import unittest
from pathlib import Path

from i_mechanic.analysis.brief import build_brief
from i_mechanic.telemetry.adapters.acc import ACCAdapter

REAL_ACC_ROOT_ENV = "I_MECHANIC_REAL_ACC_ROOT"


@unittest.skipUnless(os.environ.get(REAL_ACC_ROOT_ENV), "Set I_MECHANIC_REAL_ACC_ROOT to run local real-log parity checks")
class RealAccParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(os.environ[REAL_ACC_ROOT_ENV])

    def analyze(self, filename: str):
        path = self.root / filename
        if not path.is_file():
            self.skipTest(f"Local real log is unavailable: {path}")
        return build_brief(ACCAdapter().load(path))

    def test_mustang_spa_stable_and_corrected_values(self):
        brief = self.analyze("Spa-ford_mustang_gt3-6-2026.09.18-16.40.33.ld")
        self.assertEqual(brief["speed_kmh_avg"], 171.4)
        self.assertEqual(brief["speed_kmh_max"], 269.1)
        self.assertEqual(brief["tyres"]["LF"]["press_psi_mean"], 26.19)
        self.assertEqual(brief["driving_time_s"], 1003.7)
        self.assertEqual(brief["suspension"]["LR"]["bumpstop_hits_pct"], 19.7)
        self.assertEqual(brief["suspension"]["RR"]["bumpstop_hits_pct"], 25.2)

    def test_mclaren_sprint_stable_values(self):
        brief = self.analyze("nurburgring-mclaren_720s_gt3_evo-8-2026.11.12-17.17.26.ld")
        self.assertEqual(brief["speed_kmh_avg"], 144.2)
        self.assertEqual(brief["tyres"]["LF"]["press_psi_mean"], 25.29)
        self.assertEqual(brief["driving_time_s"], 1033.5)

    def test_porsche_pit_penalty_session_directional_bumpstops(self):
        brief = self.analyze("Paul_Ricard-porsche_991ii_gt3_r-5-2026.11.12-18.01.03.ld")
        self.assertEqual(brief["speed_kmh_avg"], 147.9)
        self.assertEqual(brief["tyres"]["LF"]["press_psi_mean"], 26.53)
        self.assertEqual(brief["driving_time_s"], 695.4)
        self.assertEqual(brief["suspension"]["LR"]["bumpstop_up_ride_pct"], 0.0)
        self.assertEqual(brief["suspension"]["LR"]["bumpstop_dn_ride_pct"], 13.1)
        self.assertEqual(brief["suspension"]["RR"]["bumpstop_up_ride_pct"], 0.0)
        self.assertEqual(brief["suspension"]["RR"]["bumpstop_dn_ride_pct"], 17.4)


if __name__ == "__main__":
    unittest.main()
