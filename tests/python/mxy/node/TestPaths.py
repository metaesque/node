#!/usr/bin/env python3
"""Unit tests for mxy.node.Paths."""

import datetime
import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parents[4]
PROJECTS_ROOT = PROJECT_ROOT.parent
for _cand in (
    PROJECT_ROOT / "lib" / "python",
    PROJECTS_ROOT / "core" / "lib" / "python",
):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from mxy import node  # noqa: E402  # Paths


class TestPaths(unittest.TestCase):
    """Verify hostmon Paths resolution, host normalization, and timestamps."""

    @staticmethod
    def _makePaths(tmp: str) -> node.Paths:
        """Create an isolated node.Paths workspace in a resolved tempdir."""
        root = (Path(tmp).resolve() / "projects").resolve()
        for sub in ("bin", "data", "docs", "lib", "tests"):
            (root / "node" / sub).mkdir(parents=True, exist_ok=True)
        return node.Paths(projects_root=root, environ={})

    def test_dataDir(self) -> None:
        """Resolve default node/data and honor explicit data_dir override."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = self._makePaths(tmp)
            self.assertEqual(paths.dataDir(), paths.project_root / "data")
            alt = (Path(tmp).resolve() / "alt_data").resolve()
            custom = node.Paths(
                projects_root=paths.projects_root, data_dir=alt, environ={}
            )
            self.assertEqual(custom.dataDir(), alt)

    def test_docsDir(self) -> None:
        """Resolve node/docs directory cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = self._makePaths(tmp)
            self.assertEqual(paths.docsDir(), paths.project_root / "docs")

    def test_binDir(self) -> None:
        """Resolve node/bin directory cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = self._makePaths(tmp)
            self.assertEqual(paths.binDir(), paths.project_root / "bin")

    def test_normalizeHost(self) -> None:
        """Strip .local/.lan suffixes, lowercase, and sanitize host slugs."""
        norm = node.Paths.normalizeHost
        self.assertEqual(norm("Peridot.local"), "peridot")
        self.assertEqual(norm("SPARK1.LAN"), "spark1")
        self.assertEqual(norm("  My Host/01 "), "my-host-01")
        self.assertEqual(norm(""), "local")

    def test_localHost(self) -> None:
        """Normalize hostname returned by injectable hostname_fn seam."""
        self.assertEqual(
            node.Paths.localHost(lambda: "Wades-MacBook-Air.local"),
            "wades-macbook-air",
        )

    def test_rawDir(self) -> None:
        """Resolve rawDir for root, host, and validated YYYY-MM buckets."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = self._makePaths(tmp)
            self.assertEqual(paths.rawDir(), paths.dataDir() / "raw")
            self.assertEqual(
                paths.rawDir("Peridot.local", "2026-12"),
                paths.dataDir() / "raw" / "peridot" / "2026-12",
            )
            with self.assertRaises(ValueError):
                paths.rawDir("peridot", "2026/12")

    def test_episodesDir(self) -> None:
        """Resolve episodesDir for root, host, and validated YYYY-MM buckets."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = self._makePaths(tmp)
            self.assertEqual(
                paths.episodesDir("spark1", "2026-12"),
                paths.dataDir() / "episodes" / "spark1" / "2026-12",
            )
            with self.assertRaises(ValueError):
                paths.episodesDir("spark1", "bad-month")

    def test_stateDir(self) -> None:
        """Resolve stateDir root and per-host subdirectory."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = self._makePaths(tmp)
            self.assertEqual(paths.stateDir(), paths.dataDir() / "state")
            self.assertEqual(
                paths.stateDir("Control.local"),
                paths.dataDir() / "state" / "control",
            )

    def test_usbcDir(self) -> None:
        """Resolve node/data/usbc directory under active dataDir."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = self._makePaths(tmp)
            self.assertEqual(paths.usbcDir(), paths.dataDir() / "usbc")

    def test_resolveZone(self) -> None:
        """Resolve valid IANA zone and reject unknown timezone names."""
        zone = node.Paths.resolveZone("America/Edmonton")
        self.assertEqual(str(zone), "America/Edmonton")
        with self.assertRaises(ValueError):
            node.Paths.resolveZone("Invalid/Zone_Name")

    def test_stampNow(self) -> None:
        """Emit unambiguous UTC float ts, local-offset iso, and UTC ym."""
        epoch = 1797696000.25
        exp_iso = (
            datetime.datetime.fromtimestamp(epoch, tz=datetime.timezone.utc)
            .astimezone(ZoneInfo("America/Edmonton"))
            .isoformat(timespec="seconds")
        )
        stamp = node.Paths.stampNow(epoch=epoch, tz_name="America/Edmonton")
        self.assertEqual(stamp["ts"], 1797696000.25)
        self.assertEqual(stamp["ym"], "2026-12")
        self.assertEqual(stamp["date_ymd"], "2026-12-19")
        self.assertEqual(stamp["iso"], exp_iso)
        self.assertEqual(stamp["utc"], "2026-12-19T16:00:00Z")
        utc_stamp = node.Paths.stampNow(epoch=epoch, tz_name="UTC")
        self.assertEqual(utc_stamp["iso"], "2026-12-19T16:00:00+00:00")

    def test_formatRel(self) -> None:
        """Format contained paths relative to projects_root."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = self._makePaths(tmp)
            target = paths.rawDir("peridot", "2026-12") / "snapshots.jsonl"
            self.assertEqual(
                paths.formatRel(target),
                "node/data/raw/peridot/2026-12/snapshots.jsonl",
            )

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps Paths class cleanly."""
        importlib.import_module("mxy.node.Paths")
        self.assertTrue(isinstance(node.Paths, type))


if __name__ == "__main__":
    unittest.main()
