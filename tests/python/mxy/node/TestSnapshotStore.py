#!/usr/bin/env python3
"""Unit tests for mxy.node.SnapshotStore."""

import importlib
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

from mxy import node  # noqa: E402  # Paths, SnapshotStore


class TestSnapshotStore(unittest.TestCase):
    """Verify monthly JSONL rotation, deduplication, state, and stats."""

    @staticmethod
    def _makeStore(tmp: str) -> node.SnapshotStore:
        """Create an isolated SnapshotStore in a resolved temp directory."""
        root = (Path(tmp).resolve() / "projects").resolve()
        for sub in ("bin", "data", "docs", "lib", "tests"):
            (root / "node" / sub).mkdir(parents=True, exist_ok=True)
        return node.SnapshotStore(node.Paths(projects_root=root, environ={}))

    def test_rawPath(self) -> None:
        """Resolve monthly snapshots.jsonl path under node/data/raw."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            p = store.rawPath("Peridot.local", "2026-12")
            self.assertEqual(p.name, "snapshots.jsonl")
            self.assertEqual(p.parent.name, "2026-12")
            self.assertEqual(p.parent.parent.name, "peridot")

    def test_episodePath(self) -> None:
        """Resolve monthly episodes.jsonl path under node/data/episodes."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            p = store.episodePath("spark1", "2026-12")
            self.assertEqual(p.name, "episodes.jsonl")
            self.assertEqual(p.parent.name, "2026-12")

    def test_statePath(self) -> None:
        """Resolve atomic per-host state.json path."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            self.assertEqual(store.statePath("compute").name, "state.json")

    def test_appendSnapshot(self) -> None:
        """Rotate snapshots across UTC YYYY-MM directories automatically."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            p1 = store.appendSnapshot({"host": "peridot", "ts": 1796083200.0, "ym": "2026-12"})
            p2 = store.appendSnapshot({"host": "peridot", "ts": 1798761600.0, "ym": "2027-01"})
            self.assertEqual(p1.parent.name, "2026-12")
            self.assertEqual(p2.parent.name, "2027-01")
            rows = list(store.iterSnapshots("peridot"))
            self.assertEqual(len(rows), 2)

    def test_appendEpisodes_dedup(self) -> None:
        """Deduplicate episodes by episode_id across repeated appends."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            ep = {"episode_id": "ep001", "host": "peridot", "ts": 1797696000.0, "ym": "2026-12", "kind": "app_focus"}
            r1 = store.appendEpisodes("peridot", [ep])
            r2 = store.appendEpisodes("peridot", [ep])
            self.assertEqual(r1["written"], 1)
            self.assertEqual(r2["written"], 0)
            self.assertEqual(r2["skipped"], 1)

    def test_appendEpisodes_replace(self) -> None:
        """Replace existing monthly episode files cleanly on full rebuild."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            e1 = {"episode_id": "a1", "host": "spark1", "ts": 1797696000.0, "ym": "2026-12", "kind": "compute_burst"}
            e2 = {"episode_id": "b2", "host": "spark1", "ts": 1797696100.0, "ym": "2026-12", "kind": "net_context"}
            store.appendEpisodes("spark1", [e1])
            res = store.appendEpisodes("spark1", [e2], replace=True)
            self.assertEqual(res["written"], 1)
            loaded = list(store.iterEpisodes("spark1"))
            self.assertEqual([r["episode_id"] for r in loaded], ["b2"])

    def test_iterSnapshots_since(self) -> None:
        """Filter streamed snapshots strictly newer than since_ts watermark."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            store.appendSnapshot({"host": "peridot", "ts": 100.0, "ym": "2026-12"})
            store.appendSnapshot({"host": "peridot", "ts": 200.0, "ym": "2026-12"})
            newer = list(store.iterSnapshots("peridot", since_ts=100.0))
            self.assertEqual([r["ts"] for r in newer], [200.0])

    def test_iterEpisodes_kind(self) -> None:
        """Filter streamed episodes by canonical kind slug."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            store.appendEpisodes(
                "peridot",
                [
                    {"episode_id": "e1", "ts": 100.0, "ym": "2026-12", "kind": "app_focus"},
                    {"episode_id": "e2", "ts": 120.0, "ym": "2026-12", "kind": "hid_idle"},
                ],
            )
            hits = list(store.iterEpisodes("peridot", kind="hid_idle"))
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["episode_id"], "e2")

    def test_loadState_default(self) -> None:
        """Return safe default host state dict when state.json is absent."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            st = store.loadState("spark2")
            self.assertEqual(st["host"], "spark2")
            self.assertEqual(st["net_counters"], {})
            self.assertIsNone(st["listener_baseline"])

    def test_saveState(self) -> None:
        """Persist and reload host state atomically via AtomicFileWriter."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            store.saveState(
                "control",
                {
                    "net_counters": {"eth0": {"rx_bytes": 100}},
                    "listener_baseline": [{"proto": "tcp", "host": "0.0.0.0", "port": 22, "bind_scope": "exposed"}],
                    "distill_watermark": {"last_ts": 555.0},
                },
            )
            loaded = store.loadState("control")
            self.assertEqual(loaded["net_counters"]["eth0"]["rx_bytes"], 100)
            self.assertEqual(loaded["distill_watermark"]["last_ts"], 555.0)

    def test_listHosts(self) -> None:
        """Return sorted unique host slugs across raw, episodes, and state."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            store.appendSnapshot({"host": "spark1", "ts": 100.0, "ym": "2026-12"})
            store.saveState("peridot", {"net_counters": {}})
            self.assertEqual(store.listHosts(), ["peridot", "spark1"])

    def test_hostStats(self) -> None:
        """Aggregate raw/episode counts, byte sizes, listeners, and watermark."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._makeStore(tmp)
            store.appendSnapshot({"host": "peridot", "ts": 1797696000.0, "iso": "2026-12-19T10:00:00-06:00", "ym": "2026-12"})
            store.appendEpisodes("peridot", [{"episode_id": "ep1", "ts": 1797696000.0, "ym": "2026-12", "kind": "app_focus"}])
            store.saveState(
                "peridot",
                {
                    "listener_baseline": [
                        {"proto": "tcp", "host": "127.0.0.1", "port": 8766, "bind_scope": "loopback"},
                        {"proto": "tcp", "host": "0.0.0.0", "port": 22, "bind_scope": "exposed"},
                    ],
                    "distill_watermark": {"last_ts": 1797696000.0},
                },
            )
            stats = store.hostStats("peridot")
            self.assertEqual(stats["raw_count"], 1)
            self.assertEqual(stats["episode_count"], 1)
            self.assertEqual(stats["listener_count"], 2)
            self.assertEqual(stats["exposed_count"], 1)
            self.assertGreater(stats["raw_bytes"], 0)

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps SnapshotStore cleanly."""
        importlib.import_module("mxy.node.SnapshotStore")
        self.assertTrue(isinstance(node.SnapshotStore, type))


if __name__ == "__main__":
    unittest.main()
