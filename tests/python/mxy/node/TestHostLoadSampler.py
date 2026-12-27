#!/usr/bin/env python3
"""Unit tests for mxy.node.HostLoadSampler."""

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

from mxy import node  # noqa: E402  # HostLoadSampler

_DiskUsage = namedtuple("_DiskUsage", ("total", "used", "free"))
_ProcRes = namedtuple("_ProcRes", ("returncode", "stdout"))


class TestHostLoadSampler(unittest.TestCase):
    """Verify Linux and Darwin CPU, memory, and disk telemetry parsing."""

    def test_parseMeminfo(self) -> None:
        """Parse Linux /proc/meminfo into bytes and pressure percentage."""
        raw = (
            "MemTotal:       16384000 kB\n"
            "MemFree:         2048000 kB\n"
            "MemAvailable:    4096000 kB\n"
        )
        res = node.HostLoadSampler.parseMeminfo(raw)
        self.assertEqual(res["total_bytes"], 16384000 * 1024)
        self.assertEqual(res["avail_bytes"], 4096000 * 1024)
        self.assertEqual(res["used_bytes"], 12288000 * 1024)
        self.assertEqual(res["pressure_pct"], 75.0)
        self.assertEqual(res["source"], "proc_meminfo")

    def test_parseVmStat(self) -> None:
        """Parse macOS vm_stat pages with hw.memsize into memory summary."""
        raw = (
            "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
            "Pages free:                               10000.\n"
            "Pages active:                             50000.\n"
            "Pages inactive:                           20000.\n"
            "Pages speculative:                         2000.\n"
            "Pages wired down:                         30000.\n"
            "Pages occupied by compressor:             10000.\n"
        )
        total = 16 * 1024 * 1024 * 1024
        res = node.HostLoadSampler.parseVmStat(raw, total_bytes=total)
        self.assertEqual(res["total_bytes"], total)
        self.assertEqual(res["page_size"], 16384)
        self.assertEqual(res["avail_bytes"], 32000 * 16384)
        self.assertEqual(res["used_bytes"], total - (32000 * 16384))
        self.assertEqual(res["source"], "darwin_vm_stat")

    def test_parseDiskstats(self) -> None:
        """Aggregate whole-disk Linux /proc/diskstats while skipping loops."""
        raw = (
            "   7       0 loop0 100 0 200 0 50 0 100 0 0 0 0\n"
            " 259       0 nvme0n1 1000 0 2000 0 500 0 1000 0 0 0 0\n"
            " 259       1 nvme0n1p1 800 0 1600 0 400 0 800 0 0 0 0\n"
        )
        res = node.HostLoadSampler.parseDiskstats(raw)
        self.assertEqual(res["devices"], ["nvme0n1"])
        self.assertEqual(res["read_ops"], 1000)
        self.assertEqual(res["write_ops"], 500)
        self.assertEqual(res["read_bytes"], 2000 * 512)
        self.assertEqual(res["write_bytes"], 1000 * 512)

    def test_parseIostat(self) -> None:
        """Parse macOS iostat -Id transfer counts and cumulative megabytes."""
        raw = (
            "              disk0               disk3\n"
            "    KB/t  xfrs   MB     KB/t  xfrs   MB\n"
            "   25.50 12000 300.00  16.00  4000  64.00\n"
        )
        res = node.HostLoadSampler.parseIostat(raw)
        self.assertEqual(res["devices"], ["disk0", "disk3"])
        self.assertEqual(res["transfers"], 16000)
        self.assertEqual(res["io_bytes"], int(364.0 * 1024 * 1024))

    def test_sampleCpu(self) -> None:
        """Return load averages, core count, and per-core load ratio."""
        sampler = node.HostLoadSampler(
            platform_name="linux",
            loadavg_fn=lambda: (4.0, 2.5, 1.25),
            cpu_count_fn=lambda: 8,
        )
        cpu = sampler.sampleCpu()
        self.assertEqual(cpu["load1"], 4.0)
        self.assertEqual(cpu["load5"], 2.5)
        self.assertEqual(cpu["load15"], 1.25)
        self.assertEqual(cpu["core_count"], 8)
        self.assertEqual(cpu["load_per_core"], 0.5)

    def test_sampleMemory_linux(self) -> None:
        """Read synthetic /proc/meminfo from an isolated temp directory."""
        with tempfile.TemporaryDirectory() as tmp:
            proc_dir = Path(tmp).resolve()
            (proc_dir / "meminfo").write_text(
                "MemTotal: 8000000 kB\nMemAvailable: 2000000 kB\n",
                encoding="utf-8",
            )
            sampler = node.HostLoadSampler(
                platform_name="linux", proc_root=proc_dir
            )
            mem = sampler.sampleMemory()
            self.assertEqual(mem["pressure_pct"], 75.0)
            self.assertEqual(mem["source"], "proc_meminfo")

    def test_sampleDisk_darwin(self) -> None:
        """Combine disk_usage and mocked iostat -Id on Darwin."""
        def _fake_cmd(argv, timeout=5.0):
            if argv[0] == "iostat":
                return _ProcRes(
                    0,
                    "disk0\nKB/t xfrs MB\n16.0 500 10.0\n",
                )
            return _ProcRes(1, "")

        sampler = node.HostLoadSampler(
            platform_name="darwin",
            run_cmd=_fake_cmd,
            disk_usage_fn=lambda _p: _DiskUsage(1000, 400, 600),
        )
        disk = sampler.sampleDisk()
        self.assertEqual(disk["free_pct"], 60.0)
        self.assertEqual(disk["io"]["transfers"], 500)

    def test_sample_darwin(self) -> None:
        """Assemble full Darwin snapshot across CPU, memory, and disk."""
        def _fake_cmd(argv, timeout=5.0):
            if argv[0] == "sysctl":
                return _ProcRes(0, str(8 * 1024 * 1024 * 1024))
            if argv[0] == "vm_stat":
                return _ProcRes(
                    0,
                    "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
                    "Pages free: 100000.\nPages active: 200000.\n",
                )
            if argv[0] == "iostat":
                return _ProcRes(0, "disk0\nKB/t xfrs MB\n16.0 250 4.0\n")
            return _ProcRes(1, "")

        sampler = node.HostLoadSampler(
            platform_name="darwin",
            run_cmd=_fake_cmd,
            loadavg_fn=lambda: (2.0, 1.5, 1.0),
            cpu_count_fn=lambda: 10,
            disk_usage_fn=lambda _p: _DiskUsage(2000, 500, 1500),
        )
        snap = sampler.sample()
        self.assertEqual(snap["platform"], "darwin")
        self.assertEqual(snap["cpu"]["core_count"], 10)
        self.assertEqual(snap["memory"]["source"], "darwin_vm_stat")
        self.assertEqual(snap["disk"]["free_pct"], 75.0)

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps HostLoadSampler cleanly."""
        importlib.import_module("mxy.node.HostLoadSampler")
        self.assertTrue(isinstance(node.HostLoadSampler, type))


if __name__ == "__main__":
    unittest.main()
