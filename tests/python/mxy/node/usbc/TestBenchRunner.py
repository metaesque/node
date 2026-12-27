#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.BenchRunner."""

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
from mxy.node import usbc  # noqa: E402  # BenchRunner, KasaMeter


class _FakeProbe:
    """Deterministic MacPdProbe stub with optional multi-tick series."""

    def __init__(self, series=None) -> None:
        """Bind optional list of per-tick probe snapshots."""
        self._series = list(series) if series else []
        self._idx = 0

    def probe(self, device_match: str = ""):
        """Return next synthetic PD, E-Marker, and USB4-40G probe data."""
        if self._series:
            pos = min(self._idx, len(self._series) - 1)
            self._idx += 1
            return dict(self._series[pos])
        return {
            "supported": True,
            "platform": "darwin",
            "pd": {
                "connected": True,
                "watts": 96.0,
                "voltage_v": 20.0,
                "current_a": 4.8,
                "adapter_desc": "100W GaN",
            },
            "emarker": {
                "present": True,
                "max_w": 100.0,
                "max_v": 20.0,
                "max_a": 5.0,
                "epr": False,
                "power_tier": "100W-5A",
            },
            "devices": [{"name": "NVMe", "speed_mbps": 40000.0}],
            "max_speed_mbps": 40000.0,
            "link_tier": "USB4-40G",
            "power_tier": "100W-5A",
            "warnings": [],
        }


class _FakeStorage:
    """Deterministic StorageBench stub."""

    def run(self, target_dir, size_mb: int = 32, allow_any_path: bool = False):
        """Return synthetic sequential write and read MB/s metrics."""
        return {
            "target_dir": str(target_dir),
            "size_mb": int(size_mb),
            "write_mb_s": 2100.0,
            "read_mb_s": 2650.0,
            "write_sec": 0.015,
            "read_sec": 0.012,
            "nocache": True,
            "cleaned": True,
        }


class TestBenchRunner(unittest.TestCase):
    """Verify BenchRunner registration, taring, probing, watching, reports."""

    @staticmethod
    def _makeRunner(
        tmp: str, probe=None, slept=None
    ) -> usbc.BenchRunner:
        """Create an isolated BenchRunner with deterministic seams."""
        root = (Path(tmp).resolve() / "projects").resolve()
        for sub in ("bin", "data", "docs", "lib", "tests"):
            (root / "node" / sub).mkdir(parents=True, exist_ok=True)
        paths = node.Paths(projects_root=root, environ={})
        tick = [1797696000.0]

        def clock() -> float:
            val = tick[0]
            tick[0] += 10.0
            return val

        def kasa_factory(**kwargs):
            kwargs["sleep_fn"] = lambda _s: None
            return usbc.KasaMeter(**kwargs)

        sleep_fn = slept.append if slept is not None else (lambda _s: None)
        return usbc.BenchRunner(
            paths=paths,
            pd_probe=probe if probe is not None else _FakeProbe(),
            storage_bench=_FakeStorage(),
            kasa_factory=kasa_factory,
            tz_name="UTC",
            clock_fn=clock,
            sleep_fn=sleep_fn,
        )

    def test_registerItem(self) -> None:
        """Persist new cable metadata and return workspace-relative receipt."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            res = runner.registerItem(
                "owc-tb4",
                kind="cable",
                label="OWC TB4 1m",
                brand="OWC",
                length_m=1.0,
                claimed_w=100.0,
                claimed_gbps=40.0,
            )
            self.assertEqual(res["item"]["id"], "owc-tb4")
            self.assertEqual(res["catalog_rel"], "node/data/usbc/catalog.json")

    def test_tareOutlet(self) -> None:
        """Measure and persist Kasa baseline tare wattage and reject empty args."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            res = runner.tareOutlet(
                outlet=1, mock_series=[1.2, 1.4], samples=2, interval_sec=0.0
            )
            self.assertEqual(res["tare"]["tare_w"], 1.3)
            cached = runner.catalog.loadTare(1)
            self.assertEqual(cached["tare_w"], 1.3)
            with self.assertRaises(ValueError):
                runner.tareOutlet(outlet=1)

    def test_probeLive(self) -> None:
        """Return timestamped live USB-PD, E-Marker, and link-speed snapshot."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            res = runner.probeLive(device_match="nvme")
            self.assertTrue(res["supported"])
            self.assertEqual(res["pd"]["watts"], 96.0)
            self.assertEqual(res["iso"], "2026-12-19T16:00:00+00:00")

    def test_watchLive(self) -> None:
        """Delegate continuous watch to UsbcWatch and track PDO/V-drop summary."""
        base = _FakeProbe().probe()
        sag = dict(base)
        sag["pd"] = dict(base["pd"], voltage_v=19.5, watts=93.6)
        epr = dict(base)
        epr["pd"] = dict(base["pd"], voltage_v=28.0, current_a=5.0, watts=140.0)
        epr["emarker"] = dict(base["emarker"], epr=True, power_tier="240W-EPR")
        epr["power_tier"] = "140W-EPR"
        slept = []
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(
                tmp, probe=_FakeProbe([base, sag, epr]), slept=slept
            )
            res = runner.watchLive(
                interval_sec=1.5, count=3, drop_v_threshold=0.3, out_stream=out
            )
            self.assertEqual(slept, [1.5, 1.5])
            lines = out.getvalue().splitlines()
            self.assertEqual(len(lines), 3)
            for line in lines:
                self.assertLessEqual(len(line), 80, line)
            summary = res["summary"]
            self.assertEqual(summary["count"], 3)
            self.assertEqual(summary["max_v_drop"], 0.5)
            self.assertEqual(summary["pdo_changes"], 1)
            self.assertEqual(summary["v_drop_events"], 1)
            self.assertEqual(summary["peak_w"], 140.0)

    def test_watchLive_kasa(self) -> None:
        """Use cached catalog tare baseline when streaming mock Kasa watts."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            runner.tareOutlet(
                outlet=2, mock_watts=1.5, samples=2, interval_sec=0.0
            )
            res = runner.watchLive(
                interval_sec=1.0,
                count=2,
                outlet=2,
                mock_series=[101.5, 106.5],
                quiet=True,
            )
            self.assertEqual(res["samples"][0]["ac"]["net_w"], 100.0)
            self.assertEqual(res["samples"][1]["ac"]["net_w"], 105.0)
            self.assertEqual(res["summary"]["peak_ac_w"], 105.0)

    def test_runBench(self) -> None:
        """Combine PD probe, cached Kasa tare delta, storage, and DC math."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            runner.registerItem("owc-tb4", kind="cable", label="OWC TB4")
            runner.tareOutlet(outlet=2, mock_watts=1.5, samples=2, interval_sec=0.0)
            res = runner.runBench(
                "owc-tb4",
                outlet=2,
                mock_watts=106.5,
                samples=2,
                interval_sec=0.0,
                volume_dir="/Volumes/FakeSSD",
                size_mb=16,
                src_v=20.0,
                load_v=19.2,
                dc_i=5.0,
                notes="desk rig",
            )
            rec = res["record"]
            self.assertEqual(rec["ac"]["net_w"], 105.0)
            self.assertEqual(rec["math"]["dc_w"], 96.0)
            self.assertEqual(rec["math"]["ac_dc_eta"], 0.9143)
            self.assertEqual(rec["math"]["loop_ohm"], 0.16)
            self.assertEqual(rec["storage"]["read_mb_s"], 2650.0)
            self.assertEqual(res["item"]["rollup"]["run_count"], 1)

    def test_runBench_dry(self) -> None:
        """Skip catalog persistence when persist=False."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            res = runner.runBench("ephemeral-cable", persist=False)
            self.assertFalse(res["persisted"])
            self.assertIsNone(runner.catalog.getItem("ephemeral-cable"))

    def test_scorecard(self) -> None:
        """Aggregate best metrics across persisted runs into scorecard rows."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            runner.runBench("c1", kind="cable", mock_watts=65.0, samples=1)
            sc = runner.scorecard(kind="cable")
            self.assertEqual(sc["kind"], "cable")
            self.assertEqual(len(sc["rows"]), 1)
            self.assertEqual(sc["rows"][0]["id"], "c1")

    def test_history(self) -> None:
        """Return bounded run history filtered by item_id."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            runner.runBench("c1", samples=1)
            runner.runBench("c2", samples=1)
            hist = runner.history(item_id="c1", limit=5)
            self.assertEqual(len(hist["runs"]), 1)
            self.assertEqual(hist["runs"][0]["item_id"], "c1")

    def test_recordPinout(self) -> None:
        """Record Treedix continuity profile and cross-check live SSD speed."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            res = runner.recordPinout(
                "owc-tb4",
                preset="usb3_full",
                run_probe=True,
                device_match="nvme",
            )
            self.assertTrue(res["persisted"])
            self.assertEqual(res["profile"]["pin_class"], "usb3_superspeed")
            self.assertEqual(res["crosscheck"]["verdict"], "superspeed_verified")
            stored = runner.catalog.getPinout("owc-tb4")
            self.assertEqual(stored["last_crosscheck"]["speed_mbps"], 40000.0)

    def test_recordPinout_fault(self) -> None:
        """Isolate broken SuperSpeed wire when Linux SSD falls back to 480M."""
        slow_probe = _FakeProbe(
            [
                {
                    "supported": True,
                    "platform": "linux",
                    "devices": [
                        {
                            "product": "Samsung PSSD T7",
                            "speed_mbps": 480.0,
                            "is_storage": True,
                        }
                    ],
                    "downgrades": [{"product": "Samsung PSSD T7"}],
                }
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp, probe=slow_probe)
            res = runner.recordPinout(
                "bad-cbl",
                preset="usb3_1lane",
                missing_pins=["TX1-"],
                run_probe=True,
            )
            self.assertEqual(res["profile"]["pin_class"], "short_or_open_fault")
            self.assertEqual(res["crosscheck"]["verdict"], "bad_superspeed_wire")

    def test_runPair(self) -> None:
        """Compute loaded mOhm and tared Kasa efficiency and persist pair."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            runner.tareOutlet(
                outlet=0, mock_watts=1.5, samples=2, interval_sec=0.0
            )
            res = runner.runPair(
                charger_id="anker-67w",
                cable_id="owc-tb4",
                load_v=19.64,
                dc_i=3.0,
                src_v=20.0,
                outlet=0,
                mock_watts=67.5,
                samples=2,
                interval_sec=0.0,
            )
            self.assertTrue(res["persisted"])
            self.assertEqual(res["record"]["run_kind"], "pair")
            self.assertAlmostEqual(res["record"]["loop_mohm"], 120.0, places=2)
            self.assertAlmostEqual(res["record"]["net_ac_w"], 66.0, places=2)
            self.assertAlmostEqual(
                res["record"]["efficiency_pct"], 89.27, places=2
            )

    def test_runPair_dry(self) -> None:
        """Evaluate pair using cached tare without writing runs when dry."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            runner.tareOutlet(
                outlet=1, mock_watts=1.0, samples=1, interval_sec=0.0
            )
            res = runner.runPair(
                charger_id="anker-67w",
                cable_id="temp-cbl",
                load_v=19.8,
                dc_i=2.0,
                idle_v=20.0,
                ac_w=46.0,
                outlet=1,
                persist=False,
            )
            self.assertFalse(res["persisted"])
            self.assertAlmostEqual(res["record"]["net_ac_w"], 45.0, places=2)
            self.assertAlmostEqual(res["record"]["loop_mohm"], 100.0, places=2)
            self.assertEqual(list(runner.catalog.iterRuns()), [])

    def test_buildReport(self) -> None:
        """Join pinouts, cross-checks, cable mOhm, and pair efficiency rows."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            runner.recordPinout("owc-tb4", preset="usb3_full", run_probe=True)
            runner.runPair(
                charger_id="anker-67w",
                cable_id="owc-tb4",
                load_v=19.64,
                dc_i=3.0,
                src_v=20.0,
                net_ac_w=66.0,
            )
            rep = runner.buildReport(cable_id="owc-tb4")
            self.assertEqual(len(rep["cables"]), 1)
            self.assertEqual(rep["cables"][0]["pin_class"], "usb3_superspeed")
            self.assertEqual(rep["cables"][0]["verdict"], "superspeed_verified")
            self.assertAlmostEqual(rep["cables"][0]["avg_mohm"], 120.0, places=1)
            self.assertEqual(len(rep["pairs"]), 1)
            self.assertEqual(rep["pairs"][0]["pair_id"], "anker-67w+owc-tb4")

    def test_runMatrix(self) -> None:
        """Run non-interactive Cable x Port matrix walk and persist receipt."""
        base = _FakeProbe().probe()
        sag = dict(base)
        sag["pd"] = dict(base["pd"], watts=20.0, voltage_v=9.0, current_a=2.22)
        series = [base, sag, base, base, base, base]
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp, probe=_FakeProbe(series))
            runner.registerItem("owc-tb4", kind="cable")
            res = runner.runMatrix(
                ports=["left-1", "left-2"],
                host_id="peridot",
                samples=3,
                interval_sec=0.0,
                interactive=False,
            )
            self.assertTrue(res["persisted"])
            self.assertEqual(
                res["matrix_rel"], "node/data/usbc/matrix_runs.jsonl"
            )
            rep = res["report"]
            self.assertEqual(rep["summary"]["verdict"], "transient_sag")
            self.assertEqual(rep["grid"]["owc-tb4"]["peridot:left-1"]["badge"], "SAG:1/3")

    def test_runMatrix_fixture(self) -> None:
        """Ingest Linux farm JSONL fixture via runMatrix without persisting."""
        rows = [
            {"cable_id": "good-c", "host_id": "spark1", "port_id": "u1", "speed_mbps": 10000.0},
            {"cable_id": "good-c", "host_id": "spark2", "port_id": "u1", "speed_mbps": 10000.0},
            {"cable_id": "slow-c", "host_id": "spark1", "port_id": "u1", "speed_mbps": 480.0},
            {"cable_id": "slow-c", "host_id": "spark2", "port_id": "u1", "speed_mbps": 480.0},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            fp = Path(tmp).resolve() / "farm.jsonl"
            fp.write_text(
                "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
            )
            res = runner.runMatrix(
                fixture_path=str(fp), expected_mbps=10000.0, persist=False
            )
            self.assertFalse(res["persisted"])
            self.assertEqual(res["report"]["summary"]["cable_faults"], ["slow-c"])

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps BenchRunner class cleanly."""
        importlib.import_module("mxy.node.usbc.BenchRunner")
        self.assertTrue(isinstance(usbc.BenchRunner, type))


if __name__ == "__main__":
    unittest.main()
