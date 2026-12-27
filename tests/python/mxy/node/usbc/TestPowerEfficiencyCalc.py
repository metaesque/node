#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.PowerEfficiencyCalc."""

from pathlib import Path
import sys
import unittest

_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_LIB_DIR = _PROJECT_ROOT / "lib" / "python"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

from mxy.node import usbc  # noqa: E402  # PowerEfficiencyCalc


class TestPowerEfficiencyCalc(unittest.TestCase):
    """Tests loaded mOhm resistance, charger efficiency, and rollups."""

    def test_gradeResistance_tiers(self) -> None:
        """Grade pass, warn, fail, negative drop, and invalid current."""
        cls = usbc.PowerEfficiencyCalc
        self.assertEqual(cls.gradeResistance(180.0, 0.36, 2.0)[0], "pass")
        self.assertEqual(cls.gradeResistance(320.0, 0.45, 1.5)[0], "warn")
        self.assertEqual(cls.gradeResistance(620.0, 0.90, 1.5)[0], "fail")

        g_neg, w_neg = cls.gradeResistance(100.0, -0.05, 1.0)
        self.assertEqual(g_neg, "fail")
        self.assertIn("negative_vdrop", w_neg)

        g_zero, w_zero = cls.gradeResistance(None, 0.2, 0.0)
        self.assertEqual(g_zero, "fail")
        self.assertIn("invalid_current", w_zero)

    def test_calcResistance_dualpoint(self) -> None:
        """Compute mOhm, per-conductor mOhm, and I2R loss from src/load V."""
        cls = usbc.PowerEfficiencyCalc
        res = cls.calcResistance(load_v=19.64, dc_i=3.0, src_v=20.0)
        self.assertEqual(res["mode"], "dual_point")
        self.assertAlmostEqual(res["v_drop_v"], 0.36, places=4)
        self.assertAlmostEqual(res["loop_mohm"], 120.0, places=2)
        self.assertAlmostEqual(res["wire_mohm"], 60.0, places=2)
        self.assertAlmostEqual(res["cable_loss_w"], 1.08, places=3)
        self.assertEqual(res["grade"], "pass")

    def test_calcResistance_idlesag(self) -> None:
        """Compute resistance from single-meter idle_v minus load_v sag."""
        cls = usbc.PowerEfficiencyCalc
        res = cls.calcResistance(load_v=19.20, dc_i=2.0, idle_v=20.0)
        self.assertEqual(res["mode"], "idle_sag")
        self.assertAlmostEqual(res["v_drop_v"], 0.80, places=4)
        self.assertAlmostEqual(res["loop_mohm"], 400.0, places=2)
        self.assertEqual(res["grade"], "fail")

        missing = cls.calcResistance(load_v=20.0, dc_i=2.0)
        self.assertEqual(missing["mode"], "missing_ref")
        self.assertIsNone(missing["loop_mohm"])
        self.assertIn("missing_reference_voltage", missing["warnings"])

    def test_calcEfficiency_tared(self) -> None:
        """Compute tared Kasa HS300 + YOJOCK AC-to-DC efficiency."""
        cls = usbc.PowerEfficiencyCalc
        eff = cls.calcEfficiency(
            load_v=19.8, dc_i=3.0, ac_w=68.5, tare_w=1.5
        )
        self.assertAlmostEqual(eff["dc_w"], 59.4, places=3)
        self.assertAlmostEqual(eff["net_ac_w"], 67.0, places=3)
        self.assertAlmostEqual(eff["efficiency_pct"], 88.66, places=2)
        self.assertAlmostEqual(eff["conv_loss_w"], 7.6, places=3)
        self.assertEqual(eff["warnings"], [])

    def test_calcEfficiency_warnings(self) -> None:
        """Flag missing tare, non-positive net AC, and >100% sanity errors."""
        cls = usbc.PowerEfficiencyCalc
        no_tare = cls.calcEfficiency(load_v=20.0, dc_i=2.0, ac_w=45.0)
        self.assertIn("missing_tare", no_tare["warnings"])

        bad_ac = cls.calcEfficiency(
            load_v=20.0, dc_i=2.0, ac_w=1.0, tare_w=1.5
        )
        self.assertIn("non_positive_net_ac", bad_ac["warnings"])
        self.assertIsNone(bad_ac["efficiency_pct"])

        over = cls.calcEfficiency(load_v=20.0, dc_i=3.0, net_ac_w=55.0)
        self.assertIn("efficiency_over_100", over["warnings"])

    def test_evaluatePair_combined(self) -> None:
        """Combine resistance and efficiency fields for a charger+cable pair."""
        cls = usbc.PowerEfficiencyCalc
        ev = cls.evaluatePair(
            charger_id="Anker-67W",
            cable_id="OWC-1M",
            load_v=19.6,
            dc_i=3.0,
            src_v=20.0,
            ac_w=68.0,
            tare_w=1.0,
        )
        self.assertEqual(ev["pair_id"], "anker-67w+owc-1m")
        self.assertAlmostEqual(ev["loop_mohm"], 133.33, places=2)
        self.assertAlmostEqual(ev["wire_mohm"], 66.67, places=2)
        self.assertAlmostEqual(ev["efficiency_pct"], 87.76, places=2)
        self.assertEqual(ev["grade"], "pass")
        with self.assertRaises(ValueError):
            cls.evaluatePair("", "owc-1m", 20.0, 2.0)

    def test_summarizeCableResistance_rollups(self) -> None:
        """Aggregate flat pair runs and legacy nested dc runs per cable ID."""
        cls = usbc.PowerEfficiencyCalc
        runs = [
            {
                "cable_id": "owc-1m",
                "loop_mohm": 120.0,
                "v_drop_v": 0.36,
                "grade": "pass",
            },
            {
                "item_id": "owc-1m",
                "dc": {"loop_ohms": 0.16, "v_drop": 0.48},
                "grade": "pass",
            },
            {
                "cable_id": "cheap-2m",
                "loop_mohm": 580.0,
                "v_drop_v": 0.90,
                "grade": "fail",
            },
        ]
        rows = cls.summarizeCableResistance(runs)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["cable_id"], "cheap-2m")
        self.assertEqual(rows[0]["worst_grade"], "fail")
        self.assertEqual(rows[1]["cable_id"], "owc-1m")
        self.assertEqual(rows[1]["runs"], 2)
        self.assertAlmostEqual(rows[1]["avg_mohm"], 140.0, places=1)
        self.assertAlmostEqual(rows[1]["max_vdrop_v"], 0.48, places=3)

    def test_summarizePairEfficiency_rollups(self) -> None:
        """Aggregate charger+cable pair efficiency means and worst V-drop."""
        cls = usbc.PowerEfficiencyCalc
        r1 = cls.evaluatePair(
            "anker-67w", "owc-1m", 19.6, 3.0, src_v=20.0, net_ac_w=66.0
        )
        r2 = cls.evaluatePair(
            "anker-67w", "owc-1m", 19.5, 3.0, src_v=20.0, net_ac_w=66.0
        )
        rows = cls.summarizePairEfficiency([r1, r2, {"item_id": "non-pair"}])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["pair_id"], "anker-67w+owc-1m")
        self.assertEqual(rows[0]["runs"], 2)
        self.assertAlmostEqual(rows[0]["max_vdrop_v"], 0.5, places=3)
        self.assertGreater(rows[0]["avg_eff_pct"], 88.0)


if __name__ == "__main__":
    unittest.main()
