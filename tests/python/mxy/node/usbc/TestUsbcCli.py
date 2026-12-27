#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.UsbcCli and node_usbc.py."""

import importlib
import importlib.util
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
from mxy.node import usbc  # noqa: E402  # BenchRunner, KasaMeter, UsbcCli


class _StubProbe:
    """Deterministic MacPdProbe stub for CLI tests."""

    def __init__(self, payload=None) -> None:
        """Bind optional custom probe payload."""
        self._payload = payload

    def probe(self, device_match: str = ""):
        """Return synthetic 140W EPR PD and USB4-40G probe payload."""
        if self._payload is not None:
            return dict(self._payload)
        return {
            "supported": True,
            "platform": "darwin",
            "pd": {
                "connected": True, "watts": 140.0, "voltage_v": 28.0, "current_a": 5.0,
                "adapter_desc": "Apple 140W"
            },
            "emarker": {
                "present": True, "max_w": 240.0, "max_v": 48.0, "max_a": 5.0, "epr": True,
                "power_tier": "240W-EPR"
            },
            "devices": [
                { "name": "OWC Express 1M2", "speed_mbps": 40000.0, "link_tier": "USB4-40G", }
            ],
            "max_speed_mbps": 40000.0,
            "link_tier": "USB4-40G",
            "power_tier": "140W-EPR",
            "warnings": [],
        }


class _StubStorage:
    """Deterministic StorageBench stub for CLI tests."""

    def run(self, target_dir, size_mb: int = 32, allow_any_path: bool = False):
        """Return synthetic NVMe write and read MB/s stats."""
        return {
            "target_dir": str(target_dir), "size_mb": int(size_mb), "write_mb_s": 2400.0,
            "read_mb_s": 2950.0, "write_sec": 0.013, "read_sec": 0.011, "nocache": True,
            "cleaned": True
        }


class TestUsbcCli(unittest.TestCase):
    """Verify UsbcCli parser, <=80-col TextTables, watch, and bin entry."""

    @staticmethod
    def _makeRunner(tmp: str, probe=None) -> usbc.BenchRunner:
        """Create isolated BenchRunner inside a resolved temporary workspace."""
        root = (Path(tmp).resolve() / "projects").resolve()
        for sub in ("bin", "data", "docs", "lib", "tests"):
            (root / "node" / sub).mkdir(parents=True, exist_ok=True)
        paths = node.Paths(projects_root=root, environ={})
        tick = [1797696000.0]

        def clock() -> float:
            val = tick[0]
            tick[0] += 15.0
            return val

        def kasa_factory(**kwargs):
            kwargs["sleep_fn"] = lambda _s: None
            return usbc.KasaMeter(**kwargs)

        return usbc.BenchRunner(
            paths=paths, pd_probe=probe if probe is not None else _StubProbe(),
            storage_bench=_StubStorage(), kasa_factory=kasa_factory, tz_name="UTC", clock_fn=clock,
            sleep_fn=lambda _s: None
        )

    def test_buildParser(self) -> None:
        """Parse bench flags including Kasa mock, DC V/I, and volume options."""
        parser = usbc.UsbcCli.buildParser()
        ns = parser.parse_args(
            [ "--json", "bench", "anker-240w", "--mock-watts", "102.5", "--src-v", "20.0",
            "--load-v", "19.4", "--dc-i", "5.0", ]
        )
        self.assertTrue(ns.json)
        self.assertEqual(ns.command, "bench")
        self.assertEqual(ns.item_id, "anker-240w")
        self.assertEqual(ns.mock_watts, 102.5)
        self.assertEqual(ns.dc_i, 5.0)

    def test_buildParser_watch(self) -> None:
        """Parse watch subcommand interval, count, drop-v, and Kasa options."""
        parser = usbc.UsbcCli.buildParser()
        ns = parser.parse_args(
            [
                "watch",
                "--interval",
                "1.5",
                "--count",
                "4",
                "--drop-v",
                "0.4",
                "--mock-watts",
                "65.0",
            ]
        )
        self.assertEqual(ns.command, "watch")
        self.assertEqual(ns.interval, 1.5)
        self.assertEqual(ns.count, 4)
        self.assertEqual(ns.drop_v, 0.4)
        self.assertEqual(ns.mock_watts, 65.0)

    def test_formatProbe(self) -> None:
        """Render <=80-column live probe summary and device table."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            txt = usbc.UsbcCli.formatProbe(runner.probeLive())
            for line in txt.splitlines():
                self.assertLessEqual(len(line), 80, line)
            self.assertTrue("140.0W" in txt, txt)
            self.assertTrue("USB4-40G" in txt, txt)

    def test_formatProbe_linux(self) -> None:
        """Render <=80-column Linux link summary and downgraded SSD warning."""
        linux_payload = {
            "supported": True,
            "platform": "linux",
            "iso": "2026-12-24T12:00:00+00:00",
            "pd": {},
            "emarker": {"present": False, "power_tier": "unknown"},
            "devices": [
                {
                    "name": "PSSD T9",
                    "speed_mbps": 480.0,
                    "link_tier": "USB2-480M",
                    "downgraded": True,
                    "downgrade_reason": "downgraded_ssd_usb2",
                }
            ],
            "max_speed_mbps": 480.0,
            "link_tier": "USB2-480M",
            "power_tier": "unknown",
            "warnings": ["downgraded_ssd_usb2"],
        }
        txt = usbc.UsbcCli.formatProbe(linux_payload)
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("warn: downgraded_ssd_usb2" in txt, txt)
        self.assertTrue("PSSD T9 [SLOW]" in txt, txt)

    def test_formatWatch(self) -> None:
        """Render <=80-column aggregate summary for watchLive results."""
        txt = usbc.UsbcCli.formatWatch(
            {
                "summary": {
                    "count": 4,
                    "min_v": 19.4,
                    "max_v": 20.0,
                    "max_v_drop": 0.6,
                    "peak_w": 96.0,
                    "peak_ac_w": 105.2,
                    "pdo_changes": 1,
                    "v_drop_events": 1,
                    "warnings": ["downgraded_ssd_usb2"],
                }
            }
        )
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("usbc watch: n=4" in txt, txt)
        self.assertTrue("warn: downgraded_ssd_usb2" in txt, txt)

    def test_formatBench(self) -> None:
        """Render <=80-column benchmark summary and Output receipt."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            res = runner.runBench(
                "owc-1m",
                mock_watts=105.0,
                samples=1,
                volume_dir="/Volumes/Fake",
                src_v=20.0,
                load_v=19.2,
                dc_i=5.0,
            )
            txt = usbc.UsbcCli.formatBench(res)
            for line in txt.splitlines():
                self.assertLessEqual(len(line), 80, line)
            self.assertTrue("Output: node/data/usbc/runs.jsonl" in txt, txt)

    def test_formatScorecard(self) -> None:
        """Render <=80-column TextTable scorecard across registered items."""
        txt = usbc.UsbcCli.formatScorecard(
            {
                "rows": [
                    {
                        "id": "anker-240w-2m",
                        "kind": "cable",
                        "runs": 3,
                        "pd_w": 140.0,
                        "ac_w": 152.4,
                        "eta": 0.918,
                        "ohm": 0.14,
                        "rd_mb_s": 2950.0,
                        "pwr_tier": "140W-EPR",
                    }
                ]
            }
        )
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("anker-240w-2m" in txt, txt)

    def test_formatHistory(self) -> None:
        """Render <=80-column TextTable of recent benchmark runs."""
        txt = usbc.UsbcCli.formatHistory(
            {
                "runs": [
                    {
                        "iso": "2026-12-19T16:00:00+00:00",
                        "item_id": "owc-tb4",
                        "pd": {"watts": 96.0},
                        "ac": {"net_w": 105.0},
                        "math": {"ac_dc_eta": 0.914, "link_tier": "USB4-40G"},
                        "storage": {"read_mb_s": 2810.0},
                    }
                ]
            }
        )
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("owc-tb4" in txt, txt)

    def test_run_register(self) -> None:
        """Register item via CLI JSON mode and persist catalog.json."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            out = io.StringIO()
            rc = usbc.UsbcCli.run(
                [
                    "--json",
                    "register",
                    "apple-140w",
                    "--kind",
                    "charger",
                    "--brand",
                    "Apple",
                    "--claimed-w",
                    "140",
                ],
                runner=runner,
                out_stream=out,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc, 0)
            data = json.loads(out.getvalue())
            self.assertEqual(data["item"]["id"], "apple-140w")

    def test_run_tare(self) -> None:
        """Tare mock outlet via CLI and report error cleanly when unconfigured."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            out = io.StringIO()
            rc = usbc.UsbcCli.run(
                [
                    "tare",
                    "--outlet",
                    "2",
                    "--mock-series",
                    "1.2,1.4",
                    "--samples",
                    "2",
                    "--interval",
                    "0",
                ],
                runner=runner,
                out_stream=out,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc, 0)
            self.assertTrue("tare=1.30W" in out.getvalue(), out.getvalue())

            err = io.StringIO()
            rc_bad = usbc.UsbcCli.run(
                ["tare", "--outlet", "2"],
                runner=runner,
                out_stream=io.StringIO(),
                err_stream=err,
            )
            self.assertEqual(rc_bad, 1)
            self.assertTrue("[FAIL]" in err.getvalue(), err.getvalue())

    def test_run_watch(self) -> None:
        """Stream bounded watch rows and summary in human and JSON modes."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            out = io.StringIO()
            rc = usbc.UsbcCli.run(
                ["watch", "--interval", "1.5", "--count", "2"],
                runner=runner,
                out_stream=out,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc, 0)
            lines = out.getvalue().splitlines()
            self.assertGreaterEqual(len(lines), 3)
            for line in lines:
                self.assertLessEqual(len(line), 80, line)
            self.assertTrue("usbc watch: n=2" in out.getvalue(), out.getvalue())

            out_json = io.StringIO()
            rc_j = usbc.UsbcCli.run(
                ["--json", "watch", "--interval", "1.0", "--count", "2"],
                runner=runner,
                out_stream=out_json,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc_j, 0)
            payload = json.loads(out_json.getvalue())
            self.assertEqual(payload["summary"]["count"], 2)

    def test_run_bench(self) -> None:
        """Execute bench, scorecard, and history subcommands end-to-end."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            out_b = io.StringIO()
            rc_b = usbc.UsbcCli.run(
                [
                    "bench",
                    "owc-1m",
                    "--mock-watts",
                    "106.0",
                    "--tare-w",
                    "1.0",
                    "--samples",
                    "1",
                    "--interval",
                    "0",
                    "--src-v",
                    "20.0",
                    "--load-v",
                    "19.2",
                    "--dc-i",
                    "5.0",
                ],
                runner=runner,
                out_stream=out_b,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc_b, 0)
            self.assertTrue("ac=105.0W" in out_b.getvalue(), out_b.getvalue())

            out_sc = io.StringIO()
            rc_sc = usbc.UsbcCli.run(
                ["scorecard"],
                runner=runner,
                out_stream=out_sc,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc_sc, 0)
            for line in out_sc.getvalue().splitlines():
                self.assertLessEqual(len(line), 80, line)
            self.assertTrue("owc-1m" in out_sc.getvalue(), out_sc.getvalue())

            out_h = io.StringIO()
            rc_h = usbc.UsbcCli.run(
                ["history", "--item", "owc-1m", "--limit", "5"],
                runner=runner,
                out_stream=out_h,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc_h, 0)
            for line in out_h.getvalue().splitlines():
                self.assertLessEqual(len(line), 80, line)

    def test_buildParser_pinout(self) -> None:
        """Parse pinout, pair-run, and report subcommands and flags."""
        parser = usbc.UsbcCli.buildParser()
        p_ns = parser.parse_args(
            [
                "pinout",
                "owc-1m",
                "--preset",
                "usb3_full",
                "--missing",
                "TX1-,TX1+",
                "--shield",
                "ok",
                "--probe",
            ]
        )
        self.assertEqual(p_ns.command, "pinout")
        self.assertEqual(p_ns.cable_id, "owc-1m")
        self.assertEqual(p_ns.preset, "usb3_full")
        self.assertTrue(p_ns.probe)

        pr_ns = parser.parse_args(
            [
                "pair-run",
                "anker-67w",
                "owc-1m",
                "--src-v",
                "20.0",
                "--load-v",
                "19.64",
                "--dc-i",
                "3.0",
                "--mock-watts",
                "67.5",
            ]
        )
        self.assertEqual(pr_ns.command, "pair-run")
        self.assertEqual(pr_ns.charger_id, "anker-67w")
        self.assertEqual(pr_ns.load_v, 19.64)

        r_ns = parser.parse_args(["report", "--cable", "owc-1m", "--probe"])
        self.assertEqual(r_ns.command, "report")
        self.assertEqual(r_ns.cable, "owc-1m")
        self.assertTrue(r_ns.probe)

    def test_formatPinout(self) -> None:
        """Render <=80-column Treedix pinout and cross-check summary."""
        txt = usbc.UsbcCli.formatPinout(
            {
                "profile": {
                    "cable_id": "bad-ss-2m",
                    "pin_class": "short_or_open_fault",
                    "lit_count": 18,
                    "ss_lanes": 1,
                    "faults": ["broken_ss:tx1"],
                },
                "crosscheck": {
                    "platform": "linux",
                    "speed_mbps": 480.0,
                    "verdict": "bad_superspeed_wire",
                    "detail": "Link fell back to 480 Mbps (tx1).",
                },
                "persisted": True,
                "catalog_rel": "node/data/usbc/catalog.json",
            }
        )
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("bad_superspeed_wire" in txt, txt)
        self.assertTrue("Output: node/data/usbc/catalog.json" in txt, txt)

    def test_formatPairRun(self) -> None:
        """Render <=80-column pair resistance and efficiency output."""
        txt = usbc.UsbcCli.formatPairRun(
            {
                "record": {
                    "pair_id": "anker-67w+owc-1m",
                    "dc_w": 58.92,
                    "load_v": 19.64,
                    "dc_i": 3.0,
                    "v_drop_v": 0.36,
                    "loop_mohm": 120.0,
                    "grade": "pass",
                    "net_ac_w": 66.0,
                    "efficiency_pct": 89.27,
                    "conv_loss_w": 7.08,
                    "warnings": [],
                },
                "persisted": True,
                "runs_rel": "node/data/usbc/runs.jsonl",
            }
        )
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("120.0mOhm" in txt, txt)
        self.assertTrue("89.3%" in txt, txt)

    def test_formatReport(self) -> None:
        """Render <=80-column cable and pair TextTables plus empty state."""
        empty = usbc.UsbcCli.formatReport({"cables": [], "pairs": []})
        self.assertTrue("no pinout or pair runs" in empty, empty)

        txt = usbc.UsbcCli.formatReport(
            {
                "cables": [
                    {
                        "cable_id": "owc-tb4-1m",
                        "pin_class": "usb3_superspeed",
                        "link_mbps": 40000.0,
                        "verdict": "superspeed_verified",
                        "avg_mohm": 120.0,
                        "runs": 2,
                    }
                ],
                "pairs": [
                    {
                        "pair_id": "anker-67w+owc-tb4-1m",
                        "avg_ac_w": 66.0,
                        "avg_dc_w": 58.9,
                        "avg_eff_pct": 89.3,
                        "avg_loss_w": 7.1,
                        "max_vdrop_v": 0.36,
                        "avg_mohm": 120.0,
                    }
                ],
            }
        )
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("owc-tb4-1m" in txt, txt)
        self.assertTrue("89.3" in txt, txt)

    def test_flow_pin_report(self) -> None:
        """Run pinout, pair-run, and report CLI flows in human and JSON."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            runner.tareOutlet(
                outlet=0, mock_watts=1.5, samples=1, interval_sec=0.0
            )
            out_p = io.StringIO()
            rc_p = usbc.UsbcCli.run(
                ["pinout", "owc-1m", "--preset", "usb3_full", "--probe"],
                runner=runner,
                out_stream=out_p,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc_p, 0)
            self.assertTrue("superspeed_verified" in out_p.getvalue())

            out_pr = io.StringIO()
            rc_pr = usbc.UsbcCli.run(
                [
                    "--json",
                    "pair-run",
                    "anker-67w",
                    "owc-1m",
                    "--src-v",
                    "20.0",
                    "--load-v",
                    "19.64",
                    "--dc-i",
                    "3.0",
                    "--outlet",
                    "0",
                    "--mock-watts",
                    "67.5",
                    "--samples",
                    "1",
                    "--interval",
                    "0",
                ],
                runner=runner,
                out_stream=out_pr,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc_pr, 0)
            pr_data = json.loads(out_pr.getvalue())
            self.assertAlmostEqual(
                pr_data["record"]["loop_mohm"], 120.0, places=1
            )

            out_r = io.StringIO()
            rc_r = usbc.UsbcCli.run(
                ["report"],
                runner=runner,
                out_stream=out_r,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc_r, 0)
            for line in out_r.getvalue().splitlines():
                self.assertLessEqual(len(line), 80, line)
            self.assertTrue("anker-67w+owc-1m" in out_r.getvalue())

            mk_txt = (PROJECT_ROOT / "Makefile").read_text(encoding="utf-8")
            self.assertTrue("usbc-report:" in mk_txt)

    def test_buildParser_matrix(self) -> None:
        """Parse matrix subcommand flags for cables, ports, samples, fixture."""
        parser = usbc.UsbcCli.buildParser()
        ns = parser.parse_args(
            [
                "matrix",
                "--cables",
                "c1,c2",
                "--ports",
                "p1,p2",
                "--host",
                "peridot",
                "--samples",
                "5",
                "--interval",
                "0.5",
                "--expected-w",
                "67",
                "--expected-mbps",
                "10000",
                "--non-interactive",
            ]
        )
        self.assertEqual(ns.command, "matrix")
        self.assertEqual(ns.cables, "c1,c2")
        self.assertEqual(ns.samples, 5)
        self.assertEqual(ns.expected_w, 67.0)
        self.assertTrue(ns.non_interactive)

    def test_formatMatrix(self) -> None:
        """Delegate matrix rendering to UsbcFormatter within 80 columns."""
        ok = [{"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 40000.0}] * 3
        cells = [usbc.PortCableMatrix.summarizeCell("owc-1m", "p1", "peridot", ok)]
        rep = usbc.PortCableMatrix.classifyMatrix(cells)
        txt = usbc.UsbcCli.formatMatrix({"report": rep, "persisted": False})
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("owc-1m" in txt, txt)

    def test_run_matrix(self) -> None:
        """Run matrix CLI on offline fixture and interactive walk <=80 cols."""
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
                        {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 10000.0},
                        {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 10000.0},
                    ],
                },
                {
                    "cable_id": "good-c",
                    "host_id": "peridot",
                    "port_id": "p2",
                    "samples": [
                        {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 10000.0}
                    ]
                    * 5,
                },
                {
                    "cable_id": "slow-c",
                    "host_id": "peridot",
                    "port_id": "p1",
                    "samples": [
                        {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 480.0}
                    ]
                    * 5,
                },
                {
                    "cable_id": "slow-c",
                    "host_id": "peridot",
                    "port_id": "p2",
                    "samples": [
                        {"pd_w": 67.0, "voltage_v": 20.0, "speed_mbps": 480.0}
                    ]
                    * 5,
                },
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            fp = Path(tmp).resolve() / "mx.json"
            fp.write_text(json.dumps(doc), encoding="utf-8")
            out = io.StringIO()
            rc = usbc.UsbcCli.run(
                ["matrix", "--fixture", str(fp)],
                runner=runner,
                out_stream=out,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc, 0)
            txt = out.getvalue()
            for line in txt.splitlines():
                self.assertLessEqual(len(line), 80, line)
            self.assertTrue("SAG:1/5" in txt, txt)
            self.assertTrue("SLOW:480M" in txt, txt)
            self.assertTrue("cable_fault: slow-c" in txt, txt)
            self.assertTrue("Output: node/data/usbc/matrix_runs.jsonl" in txt, txt)

            out_w = io.StringIO()
            rc_w = usbc.UsbcCli.run(
                [
                    "matrix",
                    "--cables",
                    "owc-1m",
                    "--ports",
                    "p1",
                    "--samples",
                    "2",
                    "--interval",
                    "0",
                    "--no-persist",
                ],
                runner=runner,
                out_stream=out_w,
                err_stream=io.StringIO(),
                in_stream=io.StringIO("\n"),
            )
            self.assertEqual(rc_w, 0)
            self.assertTrue("usbc matrix: verdict=clean" in out_w.getvalue())
            mk_txt = (PROJECT_ROOT / "Makefile").read_text(encoding="utf-8")
            self.assertTrue("usbc-matrix:" in mk_txt)

    def test_main(self) -> None:
        """Verify main executes scorecard cleanly against an isolated data dir."""
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = str((Path(tmp).resolve() / "usbc_data").resolve())
            rc = usbc.UsbcCli.main(["--data-dir", data_dir, "--quiet", "scorecard"])
            self.assertEqual(rc, 0)

    def test_flow_export(self) -> None:
        """Verify PEP 549 export and node_usbc.py zero-CWD entrypoint."""
        importlib.import_module("mxy.node.usbc.UsbcCli")
        self.assertTrue(isinstance(usbc.UsbcCli, type))
        bin_path = PROJECT_ROOT / "bin" / "node_usbc.py"
        spec = importlib.util.spec_from_file_location("hostmon_usbc_bin", bin_path)
        self.assertIsNotNone(spec)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        parser = mod.buildParser()
        ns = parser.parse_args(["scorecard"])
        self.assertEqual(ns.command, "scorecard")


if __name__ == "__main__":
    unittest.main()
