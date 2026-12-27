"""Cross-platform stdlib CPU, memory, and disk load telemetry collector."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


class HostLoadSampler:
    """Samples CPU load, memory pressure, disk capacity, and block IO."""

    DEFAULT_TIMEOUT_SEC = 5.0
    SECTOR_BYTES = 512

    _VM_PAGE_RE = re.compile(r"page size of (\d+) bytes", re.IGNORECASE)
    _VM_STAT_RE = re.compile(r"^([^:]+):\s+(\d+)\.?$")
    _MEMINFO_RE = re.compile(r"^([A-Za-z0-9_()]+):\s+(\d+)")
    _LINUX_PART_RE = re.compile(r"^(?:sd[a-z]+\d+|nvme\d+n\d+p\d+|vd[a-z]+\d+)$")

    def __init__(
        self,
        platform_name: Optional[str] = None,
        proc_root: Optional[str | Path] = None,
        disk_path: str = "/",
        run_cmd: Optional[Callable[..., Any]] = None,
        loadavg_fn: Optional[Callable[[], Tuple[float, float, float]]] = None,
        cpu_count_fn: Optional[Callable[[], Optional[int]]] = None,
        disk_usage_fn: Optional[Callable[[str], Any]] = None,
    ) -> None:
        """Bind platform family, procfs root, and injectable OS seams."""
        self.platform_name: str = str(platform_name or sys.platform).lower()
        self.proc_root: Path = Path(proc_root) if proc_root else Path("/proc")
        self.disk_path: str = str(disk_path or "/")
        self._run_cmd = run_cmd
        self._loadavg_fn = loadavg_fn or getattr(os, "getloadavg", None)
        self._cpu_count_fn = cpu_count_fn or os.cpu_count
        self._disk_usage_fn = disk_usage_fn or shutil.disk_usage

    def _exec(self, argv: Sequence[str]) -> Tuple[int, str]:
        """Run a short read-only host command and return (rc, stdout)."""
        try:
            if callable(self._run_cmd):
                proc = self._run_cmd(list(argv), timeout=self.DEFAULT_TIMEOUT_SEC)
                return int(getattr(proc, "returncode", 1)), str(
                    getattr(proc, "stdout", "") or ""
                )
            proc = subprocess.run(
                list(argv),
                capture_output=True,
                text=True,
                timeout=self.DEFAULT_TIMEOUT_SEC,
                check=False,
            )
            return int(proc.returncode), str(proc.stdout or "")
        except (OSError, subprocess.SubprocessError):
            return 127, ""

    @classmethod
    def parseMeminfo(cls, raw_text: str) -> Dict[str, Any]:
        """Parse Linux /proc/meminfo text into memory and pressure summary."""
        vals_kb: Dict[str, int] = {}
        for line in str(raw_text or "").splitlines():
            match = cls._MEMINFO_RE.match(line.strip())
            if match:
                vals_kb[match.group(1)] = int(match.group(2))
        total = vals_kb.get("MemTotal", 0) * 1024
        avail = vals_kb.get("MemAvailable", 0) * 1024
        if avail <= 0 and total > 0:
            free_kb = (
                vals_kb.get("MemFree", 0)
                + vals_kb.get("Buffers", 0)
                + vals_kb.get("Cached", 0)
            )
            avail = free_kb * 1024
        avail = min(total, max(0, avail)) if total > 0 else 0
        used = max(0, total - avail)
        pressure = round((used / total) * 100.0, 2) if total > 0 else 0.0
        return {
            "total_bytes": total,
            "used_bytes": used,
            "avail_bytes": avail,
            "pressure_pct": pressure,
            "source": "proc_meminfo",
        }

    @classmethod
    def parseVmStat(
        cls, raw_text: str, total_bytes: int = 0
    ) -> Dict[str, Any]:
        """Parse macOS vm_stat output with hw.memsize into memory summary."""
        page_size = 4096
        counts: Dict[str, int] = {}
        for line in str(raw_text or "").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            page_m = cls._VM_PAGE_RE.search(stripped)
            if page_m:
                page_size = int(page_m.group(1))
                continue
            stat_m = cls._VM_STAT_RE.match(stripped)
            if stat_m:
                counts[stat_m.group(1).strip().lower()] = int(stat_m.group(2))
        free_pages = (
            counts.get("pages free", 0)
            + counts.get("pages inactive", 0)
            + counts.get("pages speculative", 0)
            + counts.get("pages purgeable", 0)
        )
        active_pages = (
            counts.get("pages active", 0)
            + counts.get("pages wired down", 0)
            + counts.get("pages occupied by compressor", 0)
        )
        avail = free_pages * page_size
        total = int(total_bytes) if int(total_bytes) > 0 else (
            (free_pages + active_pages) * page_size
        )
        avail = min(total, max(0, avail)) if total > 0 else 0
        used = max(0, total - avail)
        pressure = round((used / total) * 100.0, 2) if total > 0 else 0.0
        return {
            "total_bytes": total,
            "used_bytes": used,
            "avail_bytes": avail,
            "pressure_pct": pressure,
            "page_size": page_size,
            "source": "darwin_vm_stat",
        }

    @classmethod
    def parseDiskstats(cls, raw_text: str) -> Dict[str, Any]:
        """Parse Linux /proc/diskstats into cumulative block IO counters."""
        read_ops = 0
        write_ops = 0
        read_bytes = 0
        write_bytes = 0
        devices: List[str] = []
        for line in str(raw_text or "").splitlines():
            parts = line.split()
            if len(parts) < 10:
                continue
            dev = parts[2]
            if dev.startswith(("loop", "ram", "dm-")) or cls._LINUX_PART_RE.match(dev):
                continue
            try:
                r_ops = int(parts[3])
                r_sec = int(parts[5])
                w_ops = int(parts[7])
                w_sec = int(parts[9])
            except ValueError:
                continue
            devices.append(dev)
            read_ops += r_ops
            write_ops += w_ops
            read_bytes += r_sec * cls.SECTOR_BYTES
            write_bytes += w_sec * cls.SECTOR_BYTES
        return {
            "read_ops": read_ops,
            "write_ops": write_ops,
            "read_bytes": read_bytes,
            "write_bytes": write_bytes,
            "devices": sorted(devices),
            "source": "proc_diskstats",
        }

    @classmethod
    def parseIostat(cls, raw_text: str) -> Dict[str, Any]:
        """Parse macOS iostat -Id output into cumulative disk IO counters."""
        lines = [ln.strip() for ln in str(raw_text or "").splitlines() if ln.strip()]
        if len(lines) < 3:
            return {
                "transfers": 0,
                "io_bytes": 0,
                "devices": [],
                "source": "darwin_iostat",
            }
        devices = [tok for tok in lines[0].split() if tok.startswith("disk")]
        nums = lines[-1].split()
        transfers = 0
        total_mb = 0.0
        for idx, _dev in enumerate(devices):
            base = idx * 3
            if base + 2 >= len(nums):
                break
            try:
                transfers += int(round(float(nums[base + 1])))
                total_mb += float(nums[base + 2])
            except ValueError:
                continue
        return {
            "transfers": transfers,
            "io_bytes": int(round(total_mb * 1024.0 * 1024.0)),
            "devices": sorted(devices),
            "source": "darwin_iostat",
        }

    def sampleCpu(self) -> Dict[str, Any]:
        """Collect 1m/5m/15m CPU load averages and logical core count."""
        cores = max(1, int(self._cpu_count_fn() or 1))
        load1 = load5 = load15 = 0.0
        if callable(self._loadavg_fn):
            try:
                l1, l5, l15 = self._loadavg_fn()
                load1, load5, load15 = round(float(l1), 3), round(float(l5), 3), round(float(l15), 3)
            except OSError:
                load1 = load5 = load15 = 0.0
        return {
            "load1": load1,
            "load5": load5,
            "load15": load15,
            "core_count": cores,
            "load_per_core": round(load1 / float(cores), 3),
        }

    def sampleMemory(self) -> Dict[str, Any]:
        """Collect host memory capacity, usage, and pressure percentage."""
        if self.platform_name.startswith("linux"):
            mem_path = self.proc_root / "meminfo"
            if mem_path.is_file():
                try:
                    return self.parseMeminfo(mem_path.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
        if self.platform_name == "darwin":
            rc_sz, out_sz = self._exec(["sysctl", "-n", "hw.memsize"])
            total_b = int(out_sz.strip()) if rc_sz == 0 and out_sz.strip().isdigit() else 0
            rc_vm, out_vm = self._exec(["vm_stat"])
            if rc_vm == 0 and out_vm.strip():
                return self.parseVmStat(out_vm, total_bytes=total_b)
        return {
            "total_bytes": 0,
            "used_bytes": 0,
            "avail_bytes": 0,
            "pressure_pct": 0.0,
            "source": "unavailable",
        }

    def sampleDisk(self) -> Dict[str, Any]:
        """Collect filesystem free capacity and cumulative block IO counters."""
        total = used = free = 0
        try:
            usage = self._disk_usage_fn(self.disk_path)
            total = int(usage.total)
            used = int(usage.used)
            free = int(usage.free)
        except OSError:
            total = used = free = 0
        free_pct = round((free / total) * 100.0, 2) if total > 0 else 0.0
        io_stats: Dict[str, Any] = {"source": "unavailable"}
        if self.platform_name.startswith("linux"):
            ds_path = self.proc_root / "diskstats"
            if ds_path.is_file():
                try:
                    io_stats = self.parseDiskstats(
                        ds_path.read_text(encoding="utf-8", errors="replace")
                    )
                except OSError:
                    pass
        elif self.platform_name == "darwin":
            rc_io, out_io = self._exec(["iostat", "-Id"])
            if rc_io == 0 and out_io.strip():
                io_stats = self.parseIostat(out_io)
        return {
            "path": self.disk_path,
            "total_bytes": total,
            "used_bytes": used,
            "free_bytes": free,
            "free_pct": free_pct,
            "io": io_stats,
        }

    def sample(self) -> Dict[str, Any]:
        """Return a complete CPU, memory, and disk telemetry snapshot."""
        return {
            "platform": self.platform_name,
            "cpu": self.sampleCpu(),
            "memory": self.sampleMemory(),
            "disk": self.sampleDisk(),
        }
