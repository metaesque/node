#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.UsbcWatch."""

import importlib
import io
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

from mxy.node import usbc  # noqa: E402  # KasaMeter, UsbcWatch


def _makeSample(
    volts: float,
    amps: float,
    watts: float,
    power_tier: str = "100W-5A",
    epr: bool = False,
    link_tier: str = "none",
    warnings=(),
) -> dict:
    """Build synthetic probe dictionary for UsbcWatch unit tests."""
    return {
        "supported": True,
        "platform": "darwin",
        "pd": {
            "connected": True,
            "voltage_v": volts,
            "current_a": amps,
            "watts": watts,
        },
        "emarker": {
            "present": True,
            "max_w": 240.0 if epr else 100.0,
            "epr": epr,
            "power_tier": "240W-EPR" if epr else "100W-5A",
        },
        "devices": [],
        "max_speed_mbps": None,
        "link_tier": link_tier,
        "power_tier": power_tier,
        "warnings": list(warnings),
    }


class TestUsbcWatch(unittest.TestCase):
    """Verify UsbcWatch delta tracking, <=80-col formatting, and loop seams."""

    def test_diffSample(self) -> None:
        """Detect voltage sag drop without misclassifying as PDO switch."""
        prev = _makeSample(20.0, 4.5, 90.0)
        curr = _makeSample(19.5, 4.5, 87.75)
        delta = usbc.UsbcWatch.diffSample(
            prev, curr, peak_v=20.0, drop_v_threshold=0.3
        )
        self.assertEqual(delta["dv"], -0.5)
        self.assertEqual(delta["peak_drop_v"], 0.5)
        self.assertTrue(delta["v_drop"])
        self.assertFalse(delta["pdo_changed"])
        self.assertEqual(delta["events"], ["V-DROP"])

    def test_diffSample_pdo(self) -> None:
        """Detect PDO contract shift and Linux downgraded SSD warnings."""
        prev = _makeSample(20.0, 3.0, 60.0, power_tier="60W-3A", epr=False)
        curr = _makeSample(
            28.0,
            5.0,
            140.0,
            power_tier="140W-EPR",
            epr=True,
            warnings=["downgraded_ssd_usb2"],
        )
        delta = usbc.UsbcWatch.diffSample(prev, curr, peak_v=20.0)
        self.assertTrue(delta["pdo_changed"])
        self.assertFalse(delta["v_drop"])
        self.assertEqual(delta["dv"], 8.0)
        self.assertEqual(delta["events"], ["PDO", "SSD-DOWN"])

    def test_formatRow(self) -> None:
        """Format timestamped watch row strictly within 80 columns."""
        sample = _makeSample(28.0, 5.0, 140.0, power_tier="140W-EPR", epr=True)
        sample["iso"] = "2026-12-24T10:15:30+00:00"
        sample["ac"] = {"net_w": 151.2}
        sample["delta"] = {
            "dv": -0.45,
            "events": ["PDO", "V-DROP", "SSD-DOWN"],
        }
        row = usbc.UsbcWatch.formatRow(sample)
        self.assertLessEqual(len(row), 80, row)
        self.assertTrue("10:15:30" in row, row)
        self.assertTrue("28.00V" in row, row)
        self.assertTrue("dV=-0.45V" in row, row)

    def test_watch(self) -> None:
        """Run bounded watch loop with injectable clock/sleep and stream rows."""
        seq = iter(
            [
                _makeSample(20.0, 3.0, 60.0, power_tier="60W-3A"),
                _makeSample(19.6, 3.0, 58.8, power_tier="60W-3A"),
                _makeSample(28.0, 5.0, 140.0, power_tier="140W-EPR", epr=True),
            ]
        )
        ticks = iter([1798100000.0, 1798100001.5, 1798100003.0])
        slept = []
        stream = io.StringIO()
        watcher = usbc.UsbcWatch(
            probe_fn=lambda device_match="": next(seq),
            clock_fn=lambda: next(ticks),
            sleep_fn=slept.append,
            tz_name="UTC",
        )
        res = watcher.watch(
            interval_sec=1.5, count=3, drop_v_threshold=0.3, out_stream=stream
        )
        lines = stream.getvalue().splitlines()
        self.assertEqual(len(lines), 3)
        for line in lines:
            self.assertLessEqual(len(line), 80, line)
        self.assertEqual(slept, [1.5, 1.5])
        summary = res["summary"]
        self.assertEqual(summary["count"], 3)
        self.assertFalse(summary["interrupted"])
        self.assertEqual(summary["min_v"], 19.6)
        self.assertEqual(summary["max_v"], 28.0)
        self.assertEqual(summary["max_v_drop"], 0.4)
        self.assertEqual(summary["peak_w"], 140.0)
        self.assertEqual(summary["pdo_changes"], 1)
        self.assertEqual(summary["v_drop_events"], 1)

    def test_watch_interrupt(self) -> None:
        """Handle KeyboardInterrupt cleanly and preserve collected samples."""
        calls = [0]

        def probe_fn(device_match: str = ""):
            calls[0] += 1
            return _makeSample(20.0, 4.0, 80.0)

        def sleep_interrupt(_sec: float) -> None:
            raise KeyboardInterrupt

        watcher = usbc.UsbcWatch(
            probe_fn=probe_fn,
            clock_fn=lambda: 1798100000.0,
            sleep_fn=sleep_interrupt,
            tz_name="UTC",
        )
        res = watcher.watch(interval_sec=1.5, count=0, quiet=True)
        self.assertEqual(res["summary"]["count"], 1)
        self.assertTrue(res["summary"]["interrupted"])

    def test_watch_kasa(self) -> None:
        """Sample optional KasaMeter net AC wattage on each watch tick."""
        meter = usbc.KasaMeter(
            mock_series=[66.5, 68.5],
            clock_fn=lambda: 1798100000.0,
            sleep_fn=lambda _s: None,
        )
        watcher = usbc.UsbcWatch(
            probe_fn=lambda device_match="": _makeSample(20.0, 3.0, 60.0),
            clock_fn=lambda: 1798100000.0,
            sleep_fn=lambda _s: None,
            kasa_meter=meter,
            tz_name="UTC",
        )
        res = watcher.watch(
            interval_sec=1.0, count=2, outlet=0, tare_w=1.5, quiet=True
        )
        self.assertEqual(res["samples"][0]["ac"]["net_w"], 65.0)
        self.assertEqual(res["samples"][1]["ac"]["net_w"], 67.0)
        self.assertEqual(res["summary"]["peak_ac_w"], 67.0)

    def test_summarize(self) -> None:
        """Return empty summary cleanly when zero samples were collected."""
        res = usbc.UsbcWatch.summarize([], interrupted=True)
        self.assertEqual(res["count"], 0)
        self.assertTrue(res["interrupted"])
        self.assertIsNone(res["min_v"])
        self.assertEqual(res["max_v_drop"], 0.0)

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps UsbcWatch class cleanly."""
        importlib.import_module("mxy.node.usbc.UsbcWatch")
        self.assertTrue(isinstance(usbc.UsbcWatch, type))


if __name__ == "__main__":
    unittest.main()
