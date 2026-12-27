#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.PortCableMatrix."""

import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECTS_ROOT = PROJECT_ROOT.parent
for _cand in (
    PROJECT_ROOT / "lib" / "python",
    PROJECTS_ROOT / "core" / "lib" / "python",
):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from mxy import node  # noqa: E402  # Paths
from mxy.node import usbc  # noqa: E402  # PortCableMatrix


def _mkProbe(
    watts=67.0,
    volts=20.0,
    amps=3.35,
    speed_mbps=40000.0,
    em_present=True,
    em_max_w=240.0,
    downgraded=False,
    warnings=(),
) -> dict:
    """Build one synthetic USB-C probe payload for matrix unit tests."""
    devs = []
    if speed_mbps is not None:
        devs.append(
            {
                "name": "Samsung PSSD T9",
                "speed_mbps": speed_mbps,
                "downgraded": downgraded,
            }
        )
    return {
        "supported": True,
        "platform": "darwin",
        "pd": {
            "connected": watts is not None,
            "watts": watts,
            "voltage_v": volts,
            "current_a": amps,
        },
        "emarker": {
            "present": em_present,
            "max_w": em_max_w if em_present else None,
        },
        "devices": devs,
        "max_speed_mbps": speed_mbps,
        "warnings": list(warnings),
    }


class TestPortCableMatrix(unittest.TestCase):
    """Verify multi-sample matrix stats, fault isolation, fixtures, and walks."""

    @staticmethod
    def _makeMatrix(
        tmp: str, probe_fn=None, slept=None, inputs=None, out_stream=None
    ) -> usbc.PortCableMatrix:
        """Create an isolated PortCableMatrix with deterministic test seams."""
        root = (Path(tmp).resolve() / "projects").resolve()
        for sub in ("bin", "data", "docs", "lib", "tests"):
            (root / "node" / sub).mkdir(parents=True, exist_ok=True)
        paths = node.Paths(projects_root=root, environ={})
        tick = [1798100000.0]

        def clock() -> float:
            val = tick[0]
            tick[0] += 1.0
            return val

        inp_iter = iter(inputs or ())
        return usbc.PortCableMatrix(
            paths=paths,
            probe_fn=probe_fn if callable(probe_fn) else (lambda device_match="": _mkProbe()),
            clock_fn=clock,
            sleep_fn=slept.append if slept is not None else (lambda _s: None),
            input_fn=lambda: next(inp_iter, "q"),
            out_stream=out_stream,
            tz_name="UTC",
        )

    def test_summarizeCell(self) -> None:
        """Compute clean PD, voltage stability, E-Marker, and link summaries."""
        samples = [_mkProbe(67.0, 20.0, 3.35, 40000.0) for _ in range(5)]
        cell = usbc.PortCableMatrix.summarizeCell(
            "cm-usb4", "left-front", "peridot", samples, expected_w=67.0
        )
        self.assertEqual(cell["status"], "ok")
        self.assertEqual(cell["pd_w_min"], 67.0)
        self.assertEqual(cell["pd_w_median"], 67.0)
        self.assertEqual(cell["pd_w_max"], 67.0)
        self.assertTrue(cell["v_stable"])
        self.assertEqual(cell["sag_count"], 0)
        self.assertEqual(cell["emarker_parity"], "consistent")
        self.assertEqual(cell["link_tier"], "USB4-40G")
        self.assertEqual(cell["badge"], "67W/40G")

    def test_summarizeCell_sag(self) -> None:
        """Classify 1-of-5 20W/9V PDO drop as transient_sag with healthy median."""
        samples = [
            _mkProbe(67.0, 20.0, 3.35, 10000.0),
            _mkProbe(20.0, 9.0, 2.22, 10000.0),
            _mkProbe(67.0, 20.0, 3.35, 10000.0),
            _mkProbe(67.0, 20.0, 3.35, 10000.0),
            _mkProbe(67.0, 20.0, 3.35, 10000.0),
        ]
        cell = usbc.PortCableMatrix.summarizeCell(
            "cm-usb4", "left-front", "peridot", samples, expected_w=67.0
        )
        self.assertEqual(cell["status"], "transient_sag")
        self.assertEqual(cell["sag_count"], 1)
        self.assertEqual(cell["pd_w_min"], 20.0)
        self.assertEqual(cell["pd_w_median"], 67.0)
        self.assertEqual(cell["v_min"], 9.0)
        self.assertFalse(cell["v_stable"])
        self.assertEqual(cell["badge"], "SAG:1/5")

    def test_summarizeCell_slow(self) -> None:
        """Classify consistently downgraded 480M SSD link as link_downgraded."""
        samples = [
            _mkProbe(
                None,
                None,
                None,
                480.0,
                em_present=False,
                downgraded=True,
                warnings=["downgraded_ssd_usb2"],
            )
            for _ in range(3)
        ]
        cell = usbc.PortCableMatrix.summarizeCell(
            "bad-cbl", "usb-c1", "spark1", samples, expected_mbps=10000.0
        )
        self.assertEqual(cell["status"], "link_downgraded")
        self.assertEqual(cell["downgrade_count"], 3)
        self.assertEqual(cell["link_tier"], "USB2-480M")
        self.assertEqual(cell["badge"], "SLOW:480M")

    def test_sampleCell(self) -> None:
        """Run N timed samples via injectable clock and sleep seams."""
        seq = iter(
            [
                _mkProbe(67.0, 20.0, 3.35, 10000.0),
                _mkProbe(20.0, 9.0, 2.22, 10000.0),
                _mkProbe(67.0, 20.0, 3.35, 10000.0),
            ]
        )
        slept = []
        with tempfile.TemporaryDirectory() as tmp:
            mx = self._makeMatrix(
                tmp, probe_fn=lambda device_match="": next(seq), slept=slept
            )
            cell = mx.sampleCell(
                "owc-1m", "port-1", host_id="peridot", samples=3, interval_sec=0.5
            )
            self.assertEqual(slept, [0.5, 0.5])
            self.assertEqual(cell["samples"], 3)
            self.assertEqual(cell["status"], "transient_sag")
            self.assertEqual(cell["sag_count"], 1)

    def test_classifyMatrix_sag(self) -> None:
        """Isolate single-cell 1-of-5 20W/9V sag without blaming cable or port."""
        ok = [_mkProbe(67.0, 20.0, 3.35, 40000.0) for _ in range(5)]
        sag = [
            _mkProbe(67.0, 20.0, 3.35, 40000.0),
            _mkProbe(20.0, 9.0, 2.22, 40000.0),
            _mkProbe(67.0, 20.0, 3.35, 40000.0),
            _mkProbe(67.0, 20.0, 3.35, 40000.0),
            _mkProbe(67.0, 20.0, 3.35, 40000.0),
        ]
        cells = [
            usbc.PortCableMatrix.summarizeCell("cm-usb4", "p1", "peridot", sag),
            usbc.PortCableMatrix.summarizeCell("cm-usb4", "p2", "peridot", ok),
            usbc.PortCableMatrix.summarizeCell("owc-1m", "p1", "peridot", ok),
            usbc.PortCableMatrix.summarizeCell("owc-1m", "p2", "peridot", ok),
        ]
        rep = usbc.PortCableMatrix.classifyMatrix(cells)
        self.assertEqual(rep["summary"]["verdict"], "transient_sag")
        self.assertEqual(rep["summary"]["cable_faults"], [])
        self.assertEqual(rep["summary"]["port_faults"], [])
        self.assertEqual(rep["summary"]["transient_sag_cells"], 1)
        self.assertEqual(rep["findings"][0]["kind"], "transient_sag")

    def test_classifyMatrix_cable(self) -> None:
        """Isolate row-wide downgraded 480M/5G cable fault across healthy ports."""
        fast = [_mkProbe(None, None, None, 10000.0, em_present=False) for _ in range(3)]
        slow = [
            _mkProbe(
                None, None, None, 480.0, em_present=False, downgraded=True
            )
            for _ in range(3)
        ]
        cells = [
            usbc.PortCableMatrix.summarizeCell("good-c", "p1", "spark1", fast),
            usbc.PortCableMatrix.summarizeCell("good-c", "p2", "spark2", fast),
            usbc.PortCableMatrix.summarizeCell("slow-c", "p1", "spark1", slow),
            usbc.PortCableMatrix.summarizeCell("slow-c", "p2", "spark2", slow),
        ]
        rep = usbc.PortCableMatrix.classifyMatrix(cells)
        self.assertEqual(rep["summary"]["verdict"], "hardware_fault")
        self.assertEqual(rep["summary"]["cable_faults"], ["slow-c"])
        self.assertEqual(rep["summary"]["port_faults"], [])

    def test_classifyMatrix_port(self) -> None:
        """Isolate column-wide faulty port failing across healthy cables."""
        ok = [_mkProbe(67.0, 20.0, 3.35, 40000.0) for _ in range(3)]
        bad = [_mkProbe(None, None, None, None, em_present=False) for _ in range(3)]
        cells = [
            usbc.PortCableMatrix.summarizeCell("c1", "left-1", "peridot", ok),
            usbc.PortCableMatrix.summarizeCell("c1", "left-2", "peridot", bad),
            usbc.PortCableMatrix.summarizeCell("c2", "left-1", "peridot", ok),
            usbc.PortCableMatrix.summarizeCell("c2", "left-2", "peridot", bad),
        ]
        rep = usbc.PortCableMatrix.classifyMatrix(cells)
        self.assertEqual(rep["summary"]["verdict"], "hardware_fault")
        self.assertEqual(rep["summary"]["port_faults"], ["peridot:left-2"])
        self.assertEqual(rep["summary"]["cable_faults"], [])

    def test_loadFixture_json(self) -> None:
        """Load grouped JSON fixture and classify sag plus cable faults."""
        doc = {
            "expected_w": 67.0,
            "expected_mbps": 10000.0,
            "cells": [
                {
                    "cable_id": "good-c",
                    "host_id": "peridot",
                    "port_id": "p1",
                    "samples": [
                        {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 10000.0},
                        {"pd_w": 20.0, "voltage_v": 9.0, "speed_mbps": 10000.0},
                        {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 10000.0},
                    ],
                },
                {
                    "cable_id": "good-c",
                    "host_id": "peridot",
                    "port_id": "p2",
                    "samples": [
                        {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 10000.0}
                        for _ in range(3)
                    ],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            fp = Path(tmp).resolve() / "matrix.json"
            fp.write_text(json.dumps(doc), encoding="utf-8")
            rep = usbc.PortCableMatrix.loadFixture(fp)
            self.assertEqual(rep["meta"]["source"], "fixture")
            self.assertEqual(rep["summary"]["verdict"], "transient_sag")
            self.assertEqual(rep["grid"]["good-c"]["peridot:p1"]["badge"], "SAG:1/3")

    def test_loadFixture_jsonl(self) -> None:
        """Load flat Linux compute-farm JSONL samples and detect slow cable row."""
        rows = [
            {"cable_id": "t9-oem", "host_id": "spark1", "port_id": "usb1", "speed_mbps": 10000.0},
            {"cable_id": "t9-oem", "host_id": "spark2", "port_id": "usb1", "speed_mbps": 10000.0},
            {"cable_id": "cheap-2m", "host_id": "spark1", "port_id": "usb1", "speed_mbps": 5000.0},
            {"cable_id": "cheap-2m", "host_id": "spark2", "port_id": "usb1", "speed_mbps": 480.0},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            fp = Path(tmp).resolve() / "farm.jsonl"
            fp.write_text(
                "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
            )
            rep = usbc.PortCableMatrix.loadFixture(fp, expected_mbps=10000.0)
            self.assertEqual(rep["summary"]["cable_faults"], ["cheap-2m"])
            self.assertEqual(rep["grid"]["cheap-2m"]["spark1:usb1"]["badge"], "SLOW:5G")
            self.assertEqual(rep["grid"]["cheap-2m"]["spark2:usb1"]["badge"], "SLOW:480M")

    def test_runWalk_interactive(self) -> None:
        """Support prompted Enter, skip, and quit actions during live walks."""
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            mx = self._makeMatrix(
                tmp, inputs=["", "s", "q"], out_stream=out
            )
            rep = mx.runWalk(
                cables=["c1", "c2"],
                ports=["p1", "p2"],
                host_id="peridot",
                samples=2,
                interval_sec=0.0,
                interactive=True,
            )
            self.assertEqual(rep["summary"]["total_cells"], 1)
            self.assertEqual(rep["meta"]["skipped_cells"], ["c1@peridot:p2"])
            self.assertTrue(rep["meta"]["interrupted"])
            self.assertTrue("Connect cable=c1" in out.getvalue())

    def test_runWalk_batch(self) -> None:
        """Execute non-interactive full cross-product walk cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            mx = self._makeMatrix(tmp)
            rep = mx.runWalk(
                cables=["c1", "c2"],
                ports=["p1", "p2"],
                host_id="peridot",
                samples=2,
                interval_sec=0.0,
                interactive=False,
            )
            self.assertEqual(rep["summary"]["total_cells"], 4)
            self.assertEqual(rep["summary"]["verdict"], "clean")

    def test_saveRun(self) -> None:
        """Persist timestamped matrix run to matrix_runs.jsonl with receipt."""
        with tempfile.TemporaryDirectory() as tmp:
            mx = self._makeMatrix(tmp)
            rep = mx.runWalk(
                cables=["c1"],
                ports=["p1"],
                host_id="peridot",
                samples=1,
                interval_sec=0.0,
                interactive=False,
            )
            saved = mx.saveRun(rep)
            self.assertEqual(
                saved["matrix_rel"], "node/data/usbc/matrix_runs.jsonl"
            )
            self.assertEqual(
                saved["record"]["iso"], "2026-12-24T08:13:21+00:00"
            )
            lines = mx.matrixPath().read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            parsed = json.loads(lines[0])
            self.assertEqual(parsed["summary"]["total_cells"], 1)

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps PortCableMatrix cleanly."""
        importlib.import_module("mxy.node.usbc.PortCableMatrix")
        self.assertTrue(isinstance(usbc.PortCableMatrix, type))


if __name__ == "__main__":
    unittest.main()
