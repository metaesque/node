#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.UsbcFormatter."""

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

from mxy.node import usbc  # noqa: E402  # PortCableMatrix, UsbcFormatter


class TestUsbcFormatter(unittest.TestCase):
    """Verify <=80-column formatting for probe, report, and matrix outputs."""

    def test_formatProbe(self) -> None:
        """Render live USB-PD probe and device table within 80 columns."""
        payload = {
            "supported": True,
            "platform": "darwin",
            "iso": "2026-12-24T12:00:00+00:00",
            "pd": {"watts": 140.0, "voltage_v": 28.0, "current_a": 5.0},
            "emarker": {"present": True, "max_w": 240.0, "epr": True},
            "power_tier": "140W-EPR",
            "link_tier": "USB4-40G",
            "devices": [
                {
                    "name": "Samsung PSSD T9",
                    "speed_mbps": 480.0,
                    "link_tier": "USB2-480M",
                    "downgraded": True,
                }
            ],
            "warnings": ["downgraded_ssd_usb2"],
        }
        txt = usbc.UsbcFormatter.formatProbe(payload)
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("140.0W" in txt, txt)
        self.assertTrue("[SLOW]" in txt, txt)

    def test_formatReport(self) -> None:
        """Render cable continuity/mOhm and pair efficiency tables <=80 cols."""
        payload = {
            "cables": [
                {
                    "cable_id": "owc-1m",
                    "pin_class": "usb3_superspeed",
                    "link_mbps": 40000.0,
                    "verdict": "superspeed_verified",
                    "avg_mohm": 120.0,
                    "runs": 2,
                }
            ],
            "pairs": [
                {
                    "pair_id": "anker-67w+owc-1m",
                    "avg_ac_w": 66.0,
                    "avg_dc_w": 58.9,
                    "avg_eff_pct": 89.3,
                    "avg_loss_w": 7.1,
                    "max_vdrop_v": 0.36,
                    "avg_mohm": 120.0,
                }
            ],
        }
        txt = usbc.UsbcFormatter.formatReport(payload)
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("owc-1m" in txt, txt)
        self.assertTrue("anker-67w+owc-1m" in txt, txt)

    def test_formatMatrix(self) -> None:
        """Render Cable x Port TextTable, findings, and Output receipt <=80 cols."""
        ok = [{"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 40000.0}] * 5
        sag = [
            {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 40000.0},
            {"pd_w": 20.0, "voltage_v": 9.0, "speed_mbps": 40000.0},
            {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 40000.0},
            {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 40000.0},
            {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 40000.0},
        ]
        slow = [
            {
                "pd_w": 67.0,
                "voltage_v": 20.0,
                "speed_mbps": 480.0,
                "downgraded": True,
            }
        ] * 5
        cells = [
            usbc.PortCableMatrix.summarizeCell("cm-usb4", "p1", "peridot", sag),
            usbc.PortCableMatrix.summarizeCell("cm-usb4", "p2", "peridot", ok),
            usbc.PortCableMatrix.summarizeCell("bad-cbl", "p1", "peridot", slow),
            usbc.PortCableMatrix.summarizeCell("bad-cbl", "p2", "peridot", slow),
        ]
        rep = usbc.PortCableMatrix.classifyMatrix(cells)
        txt = usbc.UsbcFormatter.formatMatrix(
            {
                "report": rep,
                "persisted": True,
                "matrix_rel": "node/data/usbc/matrix_runs.jsonl",
            }
        )
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("SAG:1/5" in txt, txt)
        self.assertTrue("SLOW:480M" in txt, txt)
        self.assertTrue("cable_fault: bad-cbl" in txt, txt)
        self.assertTrue("Output: node/data/usbc/matrix_runs.jsonl" in txt, txt)

    def test_formatMatrix_empty(self) -> None:
        """Return concise empty notice when no matrix cells were recorded."""
        txt = usbc.UsbcFormatter.formatMatrix({"cables": [], "columns": []})
        self.assertTrue("no cable x port cells" in txt, txt)

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps UsbcFormatter cleanly."""
        importlib.import_module("mxy.node.usbc.UsbcFormatter")
        self.assertTrue(isinstance(usbc.UsbcFormatter, type))


if __name__ == "__main__":
    unittest.main()
