#!/usr/bin/env python3
"""Unit tests for mxy.node.MonitorRunner."""

import importlib
import io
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

from mxy import node  # noqa: E402  # MonitorRunner, Paths


class _StubLoad:
    """Deterministic stub replacing HostLoadSampler for offline tests."""

    def __init__(self, load1: float = 2.0) -> None:
        """Bind stubbed CPU load1 value."""
        self.load1 = load1

    def sample(self):
        """Return synthetic CPU, memory, and disk telemetry."""
        return {
            "platform": "darwin",
            "cpu": {"load1": self.load1, "core_count": 8, "load_per_core": self.load1 / 8.0},
            "memory": {"total_bytes": 1000, "used_bytes": 400, "avail_bytes": 600, "pressure_pct": 40.0},
            "disk": {"free_pct": 70.0, "io": {"source": "stub"}},
        }


class _StubProc:
    """Deterministic stub replacing ProcessScanner for offline tests."""

    def scan(self, top_n: int = 20):
        """Return synthetic process summary."""
        return {
            "source": "stub",
            "total_count": 2,
            "total_cpu_pct": 12.5,
            "total_rss_kb": 64000,
            "redacted_total": 0,
            "top_cpu": [{"pid": 10, "exe": "python3", "cpu_pct": 12.5}],
            "top_rss": [{"pid": 10, "exe": "python3", "rss_kb": 64000}],
            "processes": [{"pid": 10, "exe": "python3", "cpu_pct": 12.5}],
        }


class _StubNet:
    """Deterministic stub replacing NetFlowScanner for offline tests."""

    def scan(self, prev_counters=None, prev_listeners=None):
        """Return synthetic interface counters and one loopback listener."""
        listeners = [{"proto": "tcp", "host": "127.0.0.1", "port": 8766, "bind_scope": "loopback"}]
        return {
            "counter_source": "stub",
            "socket_source": "stub",
            "primary_iface": "en0",
            "interfaces": {"en0": {"rx_bytes": 5000, "rx_packets": 50, "tx_bytes": 2000, "tx_packets": 20}},
            "deltas": {"en0": {"rx_bytes": 100, "rx_packets": 1, "tx_bytes": 50, "tx_packets": 1}},
            "total_rx_delta": 100,
            "total_tx_delta": 50,
            "listeners": listeners,
            "listener_count": 1,
            "exposed_count": 0,
            "established": [],
            "established_count": 0,
            "listener_diff": {"changed": False, "added": [], "removed": [], "exposed_added": []},
        }


class _StubFocus:
    """Deterministic stub replacing AppFocusSampler for offline tests."""

    def sample(self):
        """Return synthetic Emacs focus snapshot."""
        return {
            "supported": True,
            "platform": "darwin",
            "backend": "stub",
            "app": "Emacs",
            "bundle_id": "org.gnu.Emacs",
            "pid": 123,
            "idle_sec": 3.0,
        }


class TestMonitorRunner(unittest.TestCase):
    """Verify MonitorRunner sampling, watch loops, distillation, and status."""

    @staticmethod
    def _makeRunner(tmp: str, ticks=None, progress_stream=None) -> node.MonitorRunner:
        """Create an isolated MonitorRunner with deterministic collector stubs."""
        root = (Path(tmp).resolve() / "projects").resolve()
        for sub in ("bin", "data", "docs", "lib", "tests"):
            (root / "node" / sub).mkdir(parents=True, exist_ok=True)
        times = iter(ticks or [1797696000.0, 1797696030.0, 1797696060.0])
        return node.MonitorRunner(
            paths=node.Paths(projects_root=root, environ={}),
            load_sampler=_StubLoad(),
            proc_scanner=_StubProc(),
            net_scanner=_StubNet(),
            focus_sampler=_StubFocus(),
            clock_fn=lambda: next(times),
            sleep_fn=lambda _sec: None,
            tz_name="UTC",
            progress_stream=progress_stream,
        )

    def test_resolveHost(self) -> None:
        """Normalize explicit host slug cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            self.assertEqual(runner.resolveHost("Peridot.local"), "peridot")

    def test_sampleOnce(self) -> None:
        """Collect one snapshot, append raw JSONL, and persist host state."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            res = runner.sampleOnce(host="peridot")
            self.assertEqual(res["host"], "peridot")
            self.assertTrue(res["path"].is_file())
            self.assertTrue(res["rel_path"].endswith("snapshots.jsonl"))
            st = runner.store.loadState("peridot")
            self.assertEqual(len(st["listener_baseline"]), 1)

    def test_distill(self) -> None:
        """Distill stored snapshots into episodes and advance host watermark."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            runner.sampleOnce(host="peridot")
            runner.sampleOnce(host="peridot")
            res = runner.distill(host="peridot")
            self.assertEqual(res["total_snapshots"], 2)
            self.assertGreaterEqual(res["total_written"], 1)
            second = runner.distill(host="peridot")
            self.assertEqual(second["total_snapshots"], 0)

    def test_distill_full(self) -> None:
        """Rebuild all episodes cleanly when full=True is requested."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            runner.sampleOnce(host="peridot")
            runner.distill(host="peridot")
            rebuilt = runner.distill(host="peridot", full=True)
            self.assertTrue(rebuilt["full"])
            self.assertEqual(rebuilt["total_snapshots"], 1)
            self.assertGreaterEqual(rebuilt["total_written"], 1)

    def test_watch(self) -> None:
        """Run bounded watch loop with ProgressTable output and auto-distill."""
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            runner = self._makeRunner(tmp, progress_stream=buf)
            res = runner.watch(
                interval_sec=0.0,
                count=2,
                host="peridot",
                distill_every=2,
            )
            self.assertEqual(res["samples"], 2)
            self.assertEqual(res["distill_runs"], 1)
            self.assertGreaterEqual(res["episodes_written"], 1)
            out = buf.getvalue()
            self.assertTrue("hostmon watch" in out, out[:120])

    def test_status(self) -> None:
        """Summarize multi-host raw snapshots, episodes, and listener counts."""
        with tempfile.TemporaryDirectory() as tmp:
            runner = self._makeRunner(tmp)
            runner.sampleOnce(host="peridot")
            runner.distill(host="peridot")
            st = runner.status()
            self.assertEqual(st["total_hosts"], 1)
            self.assertEqual(st["total_raw"], 1)
            self.assertGreaterEqual(st["total_episodes"], 1)

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps MonitorRunner cleanly."""
        importlib.import_module("mxy.node.MonitorRunner")
        self.assertTrue(isinstance(node.MonitorRunner, type))


if __name__ == "__main__":
    unittest.main()
