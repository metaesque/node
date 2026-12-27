#!/usr/bin/env python3
"""Unit tests for mxy.node.ProcessScanner."""

from collections import namedtuple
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

from mxy import node  # noqa: E402  # ProcessScanner

_ProcRes = namedtuple("_ProcRes", ("returncode", "stdout"))


class TestProcessScanner(unittest.TestCase):
    """Verify ps parsing, secret scrubbing, procfs fallback, and rankings."""

    def test_parsePsLine(self) -> None:
        """Parse one ps row, normalize exe, and scrub inline CLI secrets."""
        line = (
            "  412    1 wmh  42.5 512000 /usr/bin/curl "
            "curl --token=supersecret999 https://api.example.com"
        )
        row = node.ProcessScanner.parsePsLine(line)
        self.assertIsNotNone(row)
        self.assertEqual(row["pid"], 412)
        self.assertEqual(row["ppid"], 1)
        self.assertEqual(row["user"], "wmh")
        self.assertEqual(row["cpu_pct"], 42.5)
        self.assertEqual(row["rss_kb"], 512000)
        self.assertEqual(row["exe"], "curl")
        self.assertEqual(row["redacted_count"], 1)
        self.assertFalse("supersecret999" in row["cmdline"])

    def test_parsePsOutput(self) -> None:
        """Skip malformed ps rows while parsing valid process entries."""
        raw = (
            "101 1 root 1.5 12000 /usr/sbin/sshd sshd -D\n"
            "bad header line\n"
            "202 101 wmh 88.2 900000 /usr/bin/python3 python3 train.py\n"
        )
        rows = node.ProcessScanner.parsePsOutput(raw)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["exe"], "sshd")
        self.assertEqual(rows[1]["exe"], "python3")

    def test_scanProcfs(self) -> None:
        """Read synthetic /proc/<pid> entries and scrub cmdline secrets."""
        with tempfile.TemporaryDirectory() as tmp:
            proc_dir = Path(tmp).resolve()
            p_dir = proc_dir / "777"
            p_dir.mkdir()
            (p_dir / "status").write_text(
                "Name:\tworker\nPPid:\t1\nUid:\t1000\t1000\nVmRSS:\t   64000 kB\n",
                encoding="utf-8",
            )
            (p_dir / "cmdline").write_bytes(
                b"/opt/bin/worker\x00--api-key=sk-proj-AbCdEf012345678901234567\x00"
            )
            scanner = node.ProcessScanner(
                platform_name="linux", proc_root=proc_dir
            )
            rows = scanner.scanProcfs()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["pid"], 777)
            self.assertEqual(rows[0]["rss_kb"], 64000)
            self.assertEqual(rows[0]["exe"], "worker")
            self.assertEqual(rows[0]["redacted_count"], 1)
            self.assertFalse("AbCdEf0123456789" in rows[0]["cmdline"])

    def test_summarize(self) -> None:
        """Compute aggregate CPU/RSS totals and distinct top-N rankings."""
        rows = [
            {"pid": 1, "cpu_pct": 5.0, "rss_kb": 900000, "redacted_count": 0},
            {"pid": 2, "cpu_pct": 92.0, "rss_kb": 100000, "redacted_count": 1},
            {"pid": 3, "cpu_pct": 12.0, "rss_kb": 400000, "redacted_count": 0},
        ]
        summary = node.ProcessScanner.summarize(rows, top_n=2)
        self.assertEqual(summary["total_count"], 3)
        self.assertEqual(summary["total_cpu_pct"], 109.0)
        self.assertEqual(summary["total_rss_kb"], 1400000)
        self.assertEqual(summary["redacted_total"], 1)
        self.assertEqual([r["pid"] for r in summary["top_cpu"]], [2, 3])
        self.assertEqual([r["pid"] for r in summary["top_rss"]], [1, 3])

    def test_scan_ps(self) -> None:
        """Run ps via injectable seam and return bounded top-N snapshot."""
        raw = (
            "10 1 root 1.0 10000 /sbin/launchd /sbin/launchd\n"
            "20 10 wmh 95.0 250000 /usr/bin/python3 python3 sim.py\n"
            "30 10 wmh 4.0 800000 /Applications/Emacs.app/Contents/MacOS/Emacs Emacs\n"
        )
        scanner = node.ProcessScanner(
            platform_name="darwin",
            run_cmd=lambda _argv, timeout=5.0: _ProcRes(0, raw),
        )
        snap = scanner.scan(top_n=1)
        self.assertEqual(snap["source"], "ps")
        self.assertEqual(snap["total_count"], 3)
        self.assertEqual(snap["top_cpu"][0]["pid"], 20)
        self.assertEqual(snap["top_rss"][0]["pid"], 30)
        self.assertEqual(len(snap["processes"]), 2)

    def test_scan_fallback(self) -> None:
        """Fall back to Linux /proc when ps exits non-zero."""
        with tempfile.TemporaryDirectory() as tmp:
            proc_dir = Path(tmp).resolve()
            p_dir = proc_dir / "42"
            p_dir.mkdir()
            (p_dir / "status").write_text(
                "Name:\tllama\nPPid:\t1\nUid:\t1000\nVmRSS:\t 204800 kB\n",
                encoding="utf-8",
            )
            (p_dir / "cmdline").write_bytes(b"/usr/local/bin/llama\x00--port\x008080\x00")
            scanner = node.ProcessScanner(
                platform_name="linux",
                proc_root=proc_dir,
                run_cmd=lambda _argv, timeout=5.0: _ProcRes(127, ""),
            )
            snap = scanner.scan(top_n=5)
            self.assertEqual(snap["source"], "procfs")
            self.assertEqual(snap["total_count"], 1)
            self.assertEqual(snap["processes"][0]["exe"], "llama")

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps ProcessScanner cleanly."""
        importlib.import_module("mxy.node.ProcessScanner")
        self.assertTrue(isinstance(node.ProcessScanner, type))


if __name__ == "__main__":
    unittest.main()
