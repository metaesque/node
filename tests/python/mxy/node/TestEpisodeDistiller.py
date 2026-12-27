#!/usr/bin/env python3
"""Unit tests for mxy.node.EpisodeDistiller."""

import importlib
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[4]
PROJECTS_ROOT = PROJECT_ROOT.parent
for _cand in (
    PROJECT_ROOT / "lib" / "python",
    PROJECTS_ROOT / "core" / "lib" / "python",
):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from mxy import node  # noqa: E402  # EpisodeDistiller


class TestEpisodeDistiller(unittest.TestCase):
    """Verify five-kind QS episode distillation and QsEvent projection."""

    @staticmethod
    def _snap(
        ts: float,
        host: str = "peridot",
        app: str = "",
        idle_sec: Optional[float] = None,
        load1: float = 1.0,
        cores: int = 8,
        top_cpu: float = 10.0,
        top_exe: str = "python3",
        iface: str = "en0",
        listeners: Optional[List[Dict[str, Any]]] = None,
        est: Optional[List[Dict[str, Any]]] = None,
        diff: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Build a minimal deterministic raw snapshot dictionary."""
        stamp = node.Paths.stampNow(epoch=ts, tz_name="UTC")
        return {
            "host": host,
            "ts": ts,
            "iso": stamp["iso"],
            "ym": stamp["ym"],
            "load": {"cpu": {"load1": load1, "core_count": cores}},
            "processes": {"top_cpu": [{"exe": top_exe, "cpu_pct": top_cpu}]},
            "net": {
                "primary_iface": iface,
                "total_rx_delta": 1000,
                "total_tx_delta": 500,
                "listeners": listeners or [],
                "listener_count": len(listeners or []),
                "exposed_count": sum(1 for r in (listeners or []) if r.get("bind_scope") == "exposed"),
                "established": est or [],
                "listener_diff": diff or {"changed": False, "added": [], "removed": [], "exposed_added": []},
            },
            "focus": {
                "supported": bool(app or idle_sec is not None),
                "app": app,
                "bundle_id": f"app.{app.lower()}" if app else "",
                "idle_sec": idle_sec,
            },
        }

    def test_emptyWatermark(self) -> None:
        """Initialize clean empty watermark keys."""
        wm = node.EpisodeDistiller.emptyWatermark()
        self.assertEqual(wm["last_ts"], 0.0)
        self.assertIsNone(wm["open_focus"])

    def test_episodeId(self) -> None:
        """Compute deterministic 24-hex episode_id across identical inputs."""
        eid1 = node.EpisodeDistiller.episodeId("peridot", "app_focus", 10.0, 40.0, "Focus: Emacs")
        eid2 = node.EpisodeDistiller.episodeId("peridot", "app_focus", 10.0, 40.0, "Focus: Emacs")
        self.assertEqual(len(eid1), 24)
        self.assertEqual(eid1, eid2)

    def test_distill_focus(self) -> None:
        """Coalesce contiguous app_focus samples and split on app switch."""
        dist = node.EpisodeDistiller(tz_name="UTC")
        snaps = [
            self._snap(1797696000.0, app="Emacs", idle_sec=1.0),
            self._snap(1797696030.0, app="Emacs", idle_sec=2.0),
            self._snap(1797696060.0, app="Chrome", idle_sec=1.0),
        ]
        eps, _wm = dist.distill(snaps)
        focus_eps = [e for e in eps if e["kind"] == "app_focus"]
        self.assertEqual(len(focus_eps), 2)
        self.assertEqual(focus_eps[0]["attrs"]["app"], "Emacs")
        self.assertEqual(focus_eps[0]["duration_sec"], 30.0)
        self.assertEqual(focus_eps[1]["attrs"]["app"], "Chrome")

    def test_distill_idle(self) -> None:
        """Emit hid_idle interval when HID idle crosses threshold and ends."""
        dist = node.EpisodeDistiller(idle_threshold_sec=300.0, tz_name="UTC")
        snaps = [
            self._snap(1797696000.0, app="Emacs", idle_sec=10.0),
            self._snap(1797696350.0, app="Emacs", idle_sec=360.0),
            self._snap(1797696410.0, app="Emacs", idle_sec=420.0),
            self._snap(1797696440.0, app="Emacs", idle_sec=2.0),
        ]
        eps, _wm = dist.distill(snaps)
        idle_eps = [e for e in eps if e["kind"] == "hid_idle"]
        self.assertEqual(len(idle_eps), 1)
        self.assertEqual(idle_eps[0]["metrics"]["peak_idle_sec"], 420.0)
        self.assertGreaterEqual(idle_eps[0]["duration_sec"], 420.0)

    def test_distill_net(self) -> None:
        """Emit net_context transitions on interface or peer changes only."""
        dist = node.EpisodeDistiller(tz_name="UTC")
        snaps = [
            self._snap(1797696000.0, iface="en0", est=[{"remote_host": "1.1.1.1"}]),
            self._snap(1797696030.0, iface="en0", est=[{"remote_host": "1.1.1.1"}]),
            self._snap(1797696060.0, iface="utun0", est=[{"remote_host": "100.64.0.2"}]),
        ]
        eps, _wm = dist.distill(snaps)
        net_eps = [e for e in eps if e["kind"] == "net_context"]
        self.assertEqual(len(net_eps), 2)
        self.assertEqual(net_eps[0]["attrs"]["primary_iface"], "en0")
        self.assertEqual(net_eps[1]["attrs"]["primary_iface"], "utun0")

    def test_distill_burst(self) -> None:
        """Emit compute_burst when sustained high CPU/load exceeds 60 seconds."""
        dist = node.EpisodeDistiller(burst_min_sec=60.0, tz_name="UTC")
        snaps = [
            self._snap(1797696000.0, host="spark1", load1=7.0, cores=8, top_cpu=95.0, top_exe="vllm"),
            self._snap(1797696040.0, host="spark1", load1=8.5, cores=8, top_cpu=98.0, top_exe="vllm"),
            self._snap(1797696080.0, host="spark1", load1=7.5, cores=8, top_cpu=92.0, top_exe="vllm"),
            self._snap(1797696110.0, host="spark1", load1=0.5, cores=8, top_cpu=5.0, top_exe="sshd"),
        ]
        eps, _wm = dist.distill(snaps)
        bursts = [e for e in eps if e["kind"] == "compute_burst"]
        self.assertEqual(len(bursts), 1)
        self.assertEqual(bursts[0]["duration_sec"], 80.0)
        self.assertEqual(bursts[0]["attrs"]["top_exe"], "vllm")
        self.assertEqual(bursts[0]["metrics"]["peak_load1"], 8.5)

    def test_distill_short(self) -> None:
        """Suppress transient compute spikes lasting <= 60 seconds."""
        dist = node.EpisodeDistiller(burst_min_sec=60.0, tz_name="UTC")
        snaps = [
            self._snap(1797696000.0, host="spark1", load1=8.0, cores=8, top_cpu=99.0),
            self._snap(1797696030.0, host="spark1", load1=8.0, cores=8, top_cpu=99.0),
            self._snap(1797696060.0, host="spark1", load1=0.2, cores=8, top_cpu=2.0),
        ]
        eps, _wm = dist.distill(snaps)
        bursts = [e for e in eps if e["kind"] == "compute_burst"]
        self.assertEqual(bursts, [])

    def test_distill_security(self) -> None:
        """Emit high-significance security_listener_change on exposed bind."""
        dist = node.EpisodeDistiller(tz_name="UTC")
        exposed_sock = {"proto": "tcp", "host": "0.0.0.0", "port": 8080, "bind_scope": "exposed"}
        snaps = [
            self._snap(1797696000.0, listeners=[]),
            self._snap(
                1797696030.0,
                listeners=[exposed_sock],
                diff={"changed": True, "added": [exposed_sock], "removed": [], "exposed_added": [exposed_sock]},
            ),
        ]
        eps, _wm = dist.distill(snaps)
        sec_eps = [e for e in eps if e["kind"] == "security_listener_change"]
        self.assertEqual(len(sec_eps), 1)
        self.assertEqual(sec_eps[0]["significance"], 95)
        self.assertIn("exposed", sec_eps[0]["tags"])
        self.assertEqual(sec_eps[0]["attrs"]["added"], "tcp:0.0.0.0:8080")

    def test_distill_resume(self) -> None:
        """Skip already-processed timestamps when resuming from watermark."""
        dist = node.EpisodeDistiller(tz_name="UTC")
        s1 = self._snap(1797696000.0, app="Emacs")
        s2 = self._snap(1797696030.0, app="Emacs")
        eps1, wm1 = dist.distill([s1], finalize=False)
        self.assertEqual([e for e in eps1 if e["kind"] == "app_focus"], [])
        eps2, wm2 = dist.distill([s1, s2], watermark=wm1, finalize=True)
        focus_eps = [e for e in eps2 if e["kind"] == "app_focus"]
        self.assertEqual(len(focus_eps), 1)
        self.assertEqual(focus_eps[0]["duration_sec"], 30.0)
        self.assertEqual(wm2["last_ts"], 1797696030.0)

    def test_toQsEvent(self) -> None:
        """Project distilled episode into 17-field QsEvent with empty residual."""
        dist = node.EpisodeDistiller(tz_name="UTC")
        eps, _wm = dist.distill([self._snap(1797696000.0, app="Emacs")])
        focus_ep = next(e for e in eps if e["kind"] == "app_focus")
        qev = node.EpisodeDistiller.toQsEvent(focus_ep, account="metawade")
        self.assertEqual(qev["stream"], "hostmon")
        self.assertEqual(qev["event_kind"], "app_focus")
        self.assertEqual(qev["account"], "metawade")
        self.assertEqual(qev["start_epoch_ms"], 1797696000000)
        self.assertEqual(qev["entity_ref"], "peridot:app_focus")
        self.assertEqual(qev["payload_json"], "")
        self.assertEqual(qev["attrs"]["local_iso"], focus_ep["iso"])

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps EpisodeDistiller cleanly."""
        importlib.import_module("mxy.node.EpisodeDistiller")
        self.assertTrue(isinstance(node.EpisodeDistiller, type))


if __name__ == "__main__":
    unittest.main()
