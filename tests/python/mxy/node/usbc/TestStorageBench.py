#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.StorageBench."""

import importlib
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

from mxy.node import usbc  # noqa: E402  # StorageBench


class TestStorageBench(unittest.TestCase):
    """Verify bounded sequential throughput checks, guards, and cleanup."""

    def test_validateTarget_guard(self) -> None:
        """Reject system roots and non-volume paths unless opted in."""
        with self.assertRaises(ValueError):
            usbc.StorageBench.validateTarget("/", allow_any_path=True)
        with tempfile.TemporaryDirectory() as tmp:
            resolved = Path(tmp).resolve()
            with self.assertRaises(ValueError):
                usbc.StorageBench.validateTarget(resolved, allow_any_path=False)
            ok = usbc.StorageBench.validateTarget(resolved, allow_any_path=True)
            self.assertEqual(ok, resolved)

    def test_tryNoCache(self) -> None:
        """Return False on non-Darwin platforms without raising errors."""
        bench = usbc.StorageBench(platform_name="linux")
        self.assertFalse(bench.tryNoCache(999999))

    def test_measureWrite(self) -> None:
        """Compute deterministic write MB/s from injectable monotonic clock."""
        ticks = iter([10.0, 10.5])
        bench = usbc.StorageBench(
            platform_name="linux",
            clock_fn=lambda: next(ticks),
            chunk_bytes=65536,
        )
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp).resolve() / "w.tmp"
            res = bench.measureWrite(scratch, 1024 * 1024)
            self.assertEqual(res["bytes"], 1024 * 1024)
            self.assertEqual(res["mb_s"], 2.0)
            self.assertEqual(res["elapsed_sec"], 0.5)
            scratch.unlink()

    def test_measureRead(self) -> None:
        """Compute deterministic read MB/s from injectable monotonic clock."""
        ticks = iter([20.0, 20.25])
        bench = usbc.StorageBench(
            platform_name="linux",
            clock_fn=lambda: next(ticks),
            chunk_bytes=65536,
        )
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp).resolve() / "r.tmp"
            scratch.write_bytes(b"x" * (1024 * 1024))
            res = bench.measureRead(scratch, 1024 * 1024)
            self.assertEqual(res["bytes"], 1024 * 1024)
            self.assertEqual(res["mb_s"], 4.0)

    def test_run(self) -> None:
        """Execute bounded write+read benchmark and delete scratch file."""
        ticks = iter([100.0, 100.2, 101.0, 101.1])
        bench = usbc.StorageBench(
            platform_name="linux",
            clock_fn=lambda: next(ticks),
            chunk_bytes=262144,
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            res = bench.run(root, size_mb=1, allow_any_path=True)
            self.assertEqual(res["size_mb"], 1)
            self.assertEqual(res["write_mb_s"], 5.0)
            self.assertEqual(res["read_mb_s"], 10.0)
            self.assertTrue(res["cleaned"])
            self.assertEqual(list(root.iterdir()), [])

    def test_run_bounds(self) -> None:
        """Reject size_mb outside 1..MAX_SIZE_MB bounds."""
        bench = usbc.StorageBench(platform_name="linux")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            with self.assertRaises(ValueError):
                bench.run(root, size_mb=0, allow_any_path=True)
            with self.assertRaises(ValueError):
                bench.run(root, size_mb=512, allow_any_path=True)

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps StorageBench class cleanly."""
        importlib.import_module("mxy.node.usbc.StorageBench")
        self.assertTrue(isinstance(usbc.StorageBench, type))


if __name__ == "__main__":
    unittest.main()
