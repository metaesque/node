#!/usr/bin/env python3
"""Unit tests for mxy.node.CliRunner."""

import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[4]
PROJECTS_ROOT = PROJECT_ROOT.parent
for _cand in (
    PROJECT_ROOT / "lib" / "python",
    PROJECTS_ROOT / "core" / "lib" / "python",
):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from mxy import node  # noqa: E402  # CliRunner, MonitorRunner, Paths


class _FakeLoad:
    """Minimal stub for HostLoadSampler."""

    def sample(self):
        """Return synthetic load telemetry."""
        return {
            "platform": "darwin",
            "cpu": {"load1": 1.5, "core_count": 8},
            "memory": {"pressure_pct": 42.0},
            "disk": {"free_pct": 65.0, "io": {"source": "stub"}},
        }


class _FakeProc:
    """Minimal stub for ProcessScanner."""

    def scan(self, top_n: int = 20):
        """Return synthetic process telemetry."""
        return {
            "source": "stub",
            "total_count": 1,
            "total_cpu_pct": 5.0,
            "total_rss_kb": 16000,
            "redacted_total": 0,
            "top_cpu": [{"pid": 1, "exe": "python3", "cpu_pct": 5.0}],
            "top_rss": [{"pid": 1, "exe": "python3", "rss_kb": 16000}],
            "processes": [],
        }


class _FakeNet:
    """Minimal stub for NetFlowScanner."""

    def scan(self, prev_counters=None, prev_listeners=None):
        """Return synthetic network telemetry."""
        return {
            "counter_source": "stub",
            "socket_source": "stub",
            "primary_iface": "en0",
            "interfaces": {"en0": {"rx_bytes": 100, "rx_packets": 1, "tx_bytes": 50, "tx_packets": 1}},
            "deltas": {},
            "total_rx_delta": 0,
            "total_tx_delta": 0,
            "listeners": [{"proto": "tcp", "host": "127.0.0.1", "port": 8766, "bind_scope": "loopback"}],
            "listener_count": 1,
            "exposed_count": 0,
            "established": [],
            "established_count": 0,
            "listener_diff": {"changed": False, "added": [], "removed": [], "exposed_added": []},
        }


class _FakeFocus:
    """Minimal stub for AppFocusSampler."""

    def sample(self):
        """Return synthetic focus telemetry."""
        return {
            "supported": True,
            "platform": "darwin",
            "backend": "stub",
            "app": "Emacs",
            "bundle_id": "org.gnu.Emacs",
            "pid": 10,
            "idle_sec": 2.0,
        }


class TestCliRunner(unittest.TestCase):
    """Verify CliRunner argument parsing, TextTable formatting, lint, and run."""

    @staticmethod
    def _makeRunner(tmp: str) -> node.MonitorRunner:
        """Create an isolated MonitorRunner with deterministic collector stubs."""
        root = (Path(tmp).resolve() / "projects").resolve()
        for sub in ("bin", "data", "docs", "lib", "tests"):
            (root / "node" / sub).mkdir(parents=True, exist_ok=True)
        (root / "node" / ".gitignore").write_text("/data/\n", encoding="utf-8")
        ticks = iter([1797696000.0, 1797696030.0, 1797696060.0])
        return node.MonitorRunner(
            paths=node.Paths(projects_root=root, environ={}),
            load_sampler=_FakeLoad(),
            proc_scanner=_FakeProc(),
            net_scanner=_FakeNet(),
            focus_sampler=_FakeFocus(),
            clock_fn=lambda: next(ticks),
            sleep_fn=lambda _sec: None,
            tz_name="UTC",
        )

    def test_buildParser(self) -> None:
        """Parse sample, watch, distill, status, and lint subcommands."""
        parser = node.CliRunner.buildParser()
        ns = parser.parse_args(["--json", "watch", "--count", "3", "--interval", "5"])
        self.assertTrue(ns.json)
        self.assertEqual(ns.command, "watch")
        self.assertEqual(ns.count, 3)
        self.assertEqual(ns.interval, 5.0)

    def test_formatSample(self) -> None:
        """Format concise sample summary with workspace Output receipt."""
        txt = node.CliRunner.formatSample(
            {
                "host": "peridot",
                "rel_path": "node/data/raw/peridot/2026-12/snapshots.jsonl",
                "snapshot": {
                    "iso": "2026-12-19T16:00:00+00:00",
                    "load": {"cpu": {"load1": 1.25, "core_count": 10}, "memory": {"pressure_pct": 50.0}},
                    "net": {"listener_count": 2, "exposed_count": 1},
                    "focus": {"app": "Emacs"},
                },
            }
        )
        self.assertTrue("host=peridot" in txt, txt)
        self.assertTrue("Output: node/data/raw/peridot/2026-12/snapshots.jsonl" in txt, txt)

    def test_formatDistill(self) -> None:
        """Render <=80-column distill summary table and Output receipt."""
        txt = node.CliRunner.formatDistill(
            {
                "hosts": [{"host": "peridot", "snapshots": 4, "episodes": 2, "written": 2, "skipped": 0}],
                "paths": ["node/data/episodes/peridot/2026-12/episodes.jsonl"],
            }
        )
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("Output: node/data/episodes/peridot/2026-12/episodes.jsonl" in txt, txt)

    def test_formatStatus(self) -> None:
        """Render <=80-column multi-host status table cleanly."""
        txt = node.CliRunner.formatStatus(
            {
                "hosts": [
                    {
                        "host": "peridot",
                        "raw_count": 12,
                        "episode_count": 4,
                        "raw_bytes": 4096,
                        "episode_bytes": 1024,
                        "listener_count": 3,
                        "exposed_count": 1,
                        "last_iso": "2026-12-19T16:00:00-06:00",
                    }
                ]
            }
        )
        for line in txt.splitlines():
            self.assertLessEqual(len(line), 80, line)
        self.assertTrue("peridot" in txt, txt)

    def test_runLint(self) -> None:
        """Pass lint on clean hostmon workspace and flag forbidden imports."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            ok_res = node.CliRunner.runLint(runner.paths)
            self.assertTrue(ok_res["ok"])
            bad_py = runner.paths.project_root / "lib" / "bad.py"
            bad_py.write_text("import mxy.qs\n", encoding="utf-8")
            bad_res = node.CliRunner.runLint(runner.paths)
            self.assertFalse(bad_res["ok"])
            self.assertEqual(len(bad_res["errors"]), 1)

    def test_run_sample(self) -> None:
        """Execute sample, distill, and status subcommands via CliRunner.run."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            out1 = io.StringIO()
            rc1 = node.CliRunner.run(
                ["--json", "sample", "--host", "peridot"],
                runner=runner,
                out_stream=out1,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc1, 0)
            parsed = json.loads(out1.getvalue())
            self.assertEqual(parsed["host"], "peridot")

            out2 = io.StringIO()
            rc2 = node.CliRunner.run(
                ["distill", "--host", "peridot"],
                runner=runner,
                out_stream=out2,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc2, 0)
            self.assertTrue("Output:" in out2.getvalue(), out2.getvalue())

            out3 = io.StringIO()
            rc3 = node.CliRunner.run(
                ["status", "--host", "peridot"],
                runner=runner,
                out_stream=out3,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc3, 0)
            self.assertTrue("peridot" in out3.getvalue(), out3.getvalue())

    def test_run_watch(self) -> None:
        """Execute watch subcommand in JSON mode with bounded count."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            out = io.StringIO()
            rc = node.CliRunner.run(
                ["--json", "watch", "--host", "peridot", "--count", "2", "--interval", "0"],
                runner=runner,
                out_stream=out,
                err_stream=io.StringIO(),
            )
            self.assertEqual(rc, 0)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["samples"], 2)

    def test_main(self) -> None:
        """Verify main executes lint cleanly against live hostmon project."""
        rc = node.CliRunner.main(["--json", "lint"])
        self.assertEqual(rc, 0)

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps CliRunner cleanly."""
        importlib.import_module("mxy.node.CliRunner")
        self.assertTrue(isinstance(node.CliRunner, type))


if __name__ == "__main__":
    unittest.main()
