#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.PowerMath."""

import importlib
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECTS_ROOT = PROJECT_ROOT.parent
for _cand in (
    PROJECT_ROOT / "lib" / "python",
    PROJECTS_ROOT / "core" / "lib" / "python",
):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from mxy.node import usbc  # noqa: E402  # PowerMath


class TestPowerMath(unittest.TestCase):
    """Verify inline DC power, efficiency, cable resistance, and tier labels."""

    def test_dcWatts(self) -> None:
        """Compute V * I power and reject negative or non-finite inputs."""
        self.assertEqual(usbc.PowerMath.dcWatts(20.0, 4.75), 95.0)
        self.assertEqual(usbc.PowerMath.dcWatts(0.0, 3.0), 0.0)
        with self.assertRaises(ValueError):
            usbc.PowerMath.dcWatts(-5.0, 1.0)
        with self.assertRaises(ValueError):
            usbc.PowerMath.dcWatts(float("nan"), 1.0)

    def test_efficiency(self) -> None:
        """Compute rounded AC-to-DC efficiency ratio."""
        self.assertEqual(usbc.PowerMath.efficiency(90.0, 100.0), 0.9)
        self.assertEqual(usbc.PowerMath.efficiency(61.2, 68.0), 0.9)

    def test_efficiency_zero(self) -> None:
        """Return None when AC input is non-positive or DC is negative."""
        self.assertIsNone(usbc.PowerMath.efficiency(50.0, 0.0))
        self.assertIsNone(usbc.PowerMath.efficiency(50.0, -2.0))
        self.assertIsNone(usbc.PowerMath.efficiency(-1.0, 50.0))

    def test_voltageDrop(self) -> None:
        """Compute source minus load voltage drop accurately."""
        self.assertEqual(usbc.PowerMath.voltageDrop(20.0, 19.45), 0.55)
        self.assertEqual(usbc.PowerMath.voltageDrop(19.5, 20.0), -0.5)

    def test_loopResistance(self) -> None:
        """Compute cable loop resistance in ohms from drop and current."""
        self.assertEqual(usbc.PowerMath.loopResistance(0.5, 5.0), 0.1)
        self.assertEqual(usbc.PowerMath.loopResistance(1.2, 3.0), 0.4)

    def test_loopResistance_low(self) -> None:
        """Return None when current is below threshold or drop is negative."""
        self.assertIsNone(usbc.PowerMath.loopResistance(0.2, 0.01))
        self.assertIsNone(usbc.PowerMath.loopResistance(-0.1, 3.0))

    def test_cableLoss(self) -> None:
        """Compute I2R resistive cable loss and reject negative inputs."""
        self.assertEqual(usbc.PowerMath.cableLoss(5.0, 0.12), 3.0)
        with self.assertRaises(ValueError):
            usbc.PowerMath.cableLoss(3.0, -0.1)

    def test_powerTier(self) -> None:
        """Classify USB-PD wattages across EPR, 5A, 3A, and low-power tiers."""
        fn = usbc.PowerMath.powerTier
        self.assertEqual(fn(240.0), "240W-EPR")
        self.assertEqual(fn(140.0), "140W-EPR")
        self.assertEqual(fn(100.0), "100W-5A")
        self.assertEqual(fn(60.0), "60W-3A")
        self.assertEqual(fn(30.0), "30W-PD")
        self.assertEqual(fn(15.0), "15W-5V")
        self.assertEqual(fn(10.0), "<15W")
        self.assertEqual(fn(None), "unknown")

    def test_linkTier(self) -> None:
        """Classify negotiated USB/Thunderbolt link speeds into tier labels."""
        fn = usbc.PowerMath.linkTier
        self.assertEqual(fn(80000.0), "USB4-80G")
        self.assertEqual(fn(40000.0), "USB4-40G")
        self.assertEqual(fn(20000.0), "USB3-20G")
        self.assertEqual(fn(10000.0), "USB3-10G")
        self.assertEqual(fn(5000.0), "USB3-5G")
        self.assertEqual(fn(480.0), "USB2-480M")
        self.assertEqual(fn(12.0), "USB1")
        self.assertEqual(fn(None), "none")

    def test_evaluate(self) -> None:
        """Compute full inline DC, resistance, loss, and tier bundle cleanly."""
        res = usbc.PowerMath.evaluate(
            net_ac_w=105.0,
            dc_i=5.0,
            src_v=20.0,
            load_v=19.2,
            pd_w=100.0,
            speed_mbps=40000.0,
        )
        self.assertEqual(res["dc_w"], 96.0)
        self.assertEqual(res["ac_dc_eta"], 0.9143)
        self.assertEqual(res["v_drop_v"], 0.8)
        self.assertEqual(res["loop_ohm"], 0.16)
        self.assertEqual(res["i2r_w"], 4.0)
        self.assertEqual(res["delivery_eta"], 0.96)
        self.assertEqual(res["power_tier"], "100W-5A")
        self.assertEqual(res["link_tier"], "USB4-40G")
        self.assertEqual(res["warnings"], [])

    def test_evaluate_anomalies(self) -> None:
        """Flag implausible efficiency > 1.0 and high cable resistance > 0.35."""
        res = usbc.PowerMath.evaluate(
            net_ac_w=50.0,
            dc_i=3.0,
            src_v=20.0,
            load_v=18.5,
        )
        self.assertEqual(res["loop_ohm"], 0.5)
        self.assertEqual(len(res["warnings"]), 2)
        self.assertTrue("implausible_efficiency" in res["warnings"][0])
        self.assertTrue("high_resistance" in res["warnings"][1])

        neg = usbc.PowerMath.evaluate(src_v=19.0, load_v=19.5, dc_i=2.0)
        self.assertTrue("negative_v_drop" in neg["warnings"][0])

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps PowerMath class cleanly."""
        importlib.import_module("mxy.node.usbc.PowerMath")
        self.assertTrue(isinstance(usbc.PowerMath, type))


if __name__ == "__main__":
    unittest.main()
