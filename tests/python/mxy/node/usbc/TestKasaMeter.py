#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.KasaMeter."""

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

from mxy.node import usbc  # noqa: E402  # KasaMeter


class TestKasaMeter(unittest.TestCase):
    """Verify Kasa HS300 XOR framing, mock feeds, taring, and delta polling."""

    def test_xorEncode(self) -> None:
        """Encode JSON dict with 4-byte big-endian header and seed-171 XOR."""
        framed = usbc.KasaMeter.xorEncode({"emeter": {"get_realtime": {}}})
        self.assertGreater(len(framed), 4)
        decoded = usbc.KasaMeter.xorDecode(framed)
        self.assertEqual(decoded, {"emeter": {"get_realtime": {}}})

    def test_xorDecode(self) -> None:
        """Reject short or truncated XOR frames with explicit ValueError."""
        with self.assertRaises(ValueError):
            usbc.KasaMeter.xorDecode(b"\x00\x01")
        with self.assertRaises(ValueError):
            usbc.KasaMeter.xorDecode(b"\x00\x00\x00\x10abc")

    def test_listOutlets(self) -> None:
        """List 6 mock outlets or parse HS300 sysinfo children over transport."""
        mock_meter = usbc.KasaMeter(mock_watts=12.5)
        self.assertEqual(len(mock_meter.listOutlets()), 6)

        def fake_tx(_host: str, _port: int, _raw: bytes) -> bytes:
            return usbc.KasaMeter.xorEncode(
                {
                    "system": {
                        "get_sysinfo": {
                            "children": [
                                {"id": "8006AA00", "alias": "Desk", "state": 1},
                                {"id": "8006AA01", "alias": "Bench", "state": 1},
                            ]
                        }
                    }
                }
            )

        wire_meter = usbc.KasaMeter(host="192.168.1.50", transport_fn=fake_tx)
        outlets = wire_meter.listOutlets()
        self.assertEqual(len(outlets), 2)
        self.assertEqual(outlets[1]["alias"], "Bench")
        self.assertEqual(outlets[1]["id"], "8006AA01")

    def test_readOutlet_mock(self) -> None:
        """Return deterministic mock wattage samples and derived AC current."""
        ticks = iter([1000.0, 1001.0])
        meter = usbc.KasaMeter(
            mock_series=[24.0, 60.0],
            clock_fn=lambda: next(ticks),
        )
        r1 = meter.readOutlet(2)
        r2 = meter.readOutlet(2)
        self.assertEqual(r1["watts"], 24.0)
        self.assertEqual(r1["amps"], 0.2)
        self.assertEqual(r1["source"], "mock")
        self.assertEqual(r2["watts"], 60.0)

    def test_readOutlet_wire(self) -> None:
        """Send HS300 child_ids context and normalize mW/mV/mA emeter reply."""
        seen = []

        def fake_tx(_host: str, _port: int, raw: bytes) -> bytes:
            req = usbc.KasaMeter.xorDecode(raw)
            seen.append(req)
            if "system" in req:
                return usbc.KasaMeter.xorEncode(
                    {
                        "system": {
                            "get_sysinfo": {
                                "children": [
                                    {"id": "CID00", "alias": "Rig", "state": 1}
                                ]
                            }
                        }
                    }
                )
            return usbc.KasaMeter.xorEncode(
                {
                    "emeter": {
                        "get_realtime": {
                            "power_mw": 68400,
                            "voltage_mv": 120500,
                            "current_ma": 570,
                            "total_wh": 1250,
                            "err_code": 0,
                        }
                    }
                }
            )

        meter = usbc.KasaMeter(
            host="10.0.0.9",
            transport_fn=fake_tx,
            clock_fn=lambda: 2000.0,
        )
        res = meter.readOutlet("Rig")
        self.assertEqual(res["watts"], 68.4)
        self.assertEqual(res["volts"], 120.5)
        self.assertEqual(res["amps"], 0.57)
        self.assertEqual(res["total_kwh"], 1.25)
        self.assertEqual(res["source"], "kasa")
        self.assertEqual(seen[-1]["context"]["child_ids"], ["CID00"])

    def test_tareBaseline(self) -> None:
        """Compute idle baseline mean and stdev and sleep between samples."""
        slept = []
        meter = usbc.KasaMeter(
            mock_series=[1.0, 1.2, 1.4],
            clock_fn=lambda: 3000.0,
            sleep_fn=slept.append,
        )
        res = meter.tareBaseline(outlet=1, samples=3, interval_sec=0.1)
        self.assertEqual(res["tare_w"], 1.2)
        self.assertEqual(res["min_w"], 1.0)
        self.assertEqual(res["max_w"], 1.4)
        self.assertGreater(res["stdev_w"], 0.0)
        self.assertEqual(slept, [0.1, 0.1])

    def test_pollDelta(self) -> None:
        """Subtract cached or explicit tare_w from gross AC load readings."""
        meter = usbc.KasaMeter(
            mock_series=[1.5, 1.5, 66.5, 68.5],
            clock_fn=lambda: 4000.0,
            sleep_fn=lambda _s: None,
        )
        meter.tareBaseline(outlet=0, samples=2, interval_sec=0.0)
        delta = meter.pollDelta(outlet=0, samples=2, interval_sec=0.0)
        self.assertEqual(delta["gross_w"], 67.5)
        self.assertEqual(delta["tare_w"], 1.5)
        self.assertEqual(delta["net_w"], 66.0)
        self.assertEqual(delta["samples"], 2)

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps KasaMeter class cleanly."""
        importlib.import_module("mxy.node.usbc.KasaMeter")
        self.assertTrue(isinstance(usbc.KasaMeter, type))


if __name__ == "__main__":
    unittest.main()
