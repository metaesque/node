"""Cross-platform stdlib process table scanner with secret scrubbing."""

from pathlib import Path
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .SecretScrubber import SecretScrubber


class ProcessScanner:
    """Scans active processes, scrubs command lines, and ranks consumers."""

    DEFAULT_TIMEOUT_SEC = 5.0
    DEFAULT_TOP_N = 20
    DEFAULT_MAX_CMD_CHARS = 512

    _PS_ARGV = (
        "ps",
        "-axo",
        "pid=,ppid=,user=,pcpu=,rss=,comm=,args=",
    )

    def __init__(
        self,
        platform_name: Optional[str] = None,
        proc_root: Optional[str | Path] = None,
        run_cmd: Optional[Callable[..., Any]] = None,
        max_cmd_chars: int = DEFAULT_MAX_CMD_CHARS,
    ) -> None:
        """Bind platform family, procfs fallback root, and subprocess seam."""
        self.platform_name: str = str(platform_name or sys.platform).lower()
        self.proc_root: Path = Path(proc_root) if proc_root else Path("/proc")
        self._run_cmd = run_cmd
        self.max_cmd_chars: int = max(32, int(max_cmd_chars))

    def _exec(self, argv: Sequence[str]) -> Tuple[int, str]:
        """Execute a read-only process query command and return (rc, stdout)."""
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
    def parsePsLine(
        cls, raw_line: str, max_cmd_chars: int = DEFAULT_MAX_CMD_CHARS
    ) -> Optional[Dict[str, Any]]:
        """Parse one ps -axo row and scrub secrets from its command line."""
        text = str(raw_line or "").strip()
        if not text:
            return None
        parts = text.split(None, 6)
        if len(parts) < 6:
            return None
        try:
            pid = int(parts[0])
            ppid = int(parts[1])
            user = parts[2]
            cpu_pct = round(float(parts[3]), 2)
            rss_kb = int(round(float(parts[4])))
        except ValueError:
            return None
        raw_comm = parts[5]
        raw_args = parts[6] if len(parts) > 6 else raw_comm
        scrubbed = SecretScrubber.scrubCmdline(
            raw_args, exe=raw_comm, max_chars=max_cmd_chars
        )
        return {
            "pid": pid,
            "ppid": ppid,
            "user": user,
            "cpu_pct": cpu_pct,
            "rss_kb": max(0, rss_kb),
            "exe": scrubbed["exe"],
            "cmdline": scrubbed["cmdline"],
            "redacted_count": scrubbed["redacted_count"],
        }

    @classmethod
    def parsePsOutput(
        cls, raw_text: str, max_cmd_chars: int = DEFAULT_MAX_CMD_CHARS
    ) -> List[Dict[str, Any]]:
        """Parse full ps -axo output into scrubbed process dictionaries."""
        rows: List[Dict[str, Any]] = []
        for line in str(raw_text or "").splitlines():
            row = cls.parsePsLine(line, max_cmd_chars=max_cmd_chars)
            if row is not None:
                rows.append(row)
        return rows

    def _readProcEntry(self, pid_dir: Path) -> Optional[Dict[str, Any]]:
        """Read one /proc/<pid> directory into a scrubbed process dict."""
        if not pid_dir.name.isdigit():
            return None
        pid = int(pid_dir.name)
        ppid = 0
        rss_kb = 0
        user = "unknown"
        comm = ""
        status_p = pid_dir / "status"
        if status_p.is_file():
            try:
                for line in status_p.read_text(encoding="utf-8", errors="replace").splitlines():
                    if line.startswith("Name:"):
                        comm = line.split(":", 1)[1].strip()
                    elif line.startswith("PPid:"):
                        tok = line.split(":", 1)[1].strip()
                        ppid = int(tok) if tok.isdigit() else 0
                    elif line.startswith("VmRSS:"):
                        toks = line.split(":", 1)[1].strip().split()
                        rss_kb = int(toks[0]) if toks and toks[0].isdigit() else 0
                    elif line.startswith("Uid:"):
                        toks = line.split(":", 1)[1].strip().split()
                        user = f"uid:{toks[0]}" if toks else "unknown"
            except OSError:
                return None
        raw_cmd = comm
        cmd_p = pid_dir / "cmdline"
        if cmd_p.is_file():
            try:
                raw_bytes = cmd_p.read_bytes()
                decoded = raw_bytes.replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
                if decoded:
                    raw_cmd = decoded
            except OSError:
                pass
        scrubbed = SecretScrubber.scrubCmdline(
            raw_cmd, exe=comm, max_chars=self.max_cmd_chars
        )
        return {
            "pid": pid,
            "ppid": ppid,
            "user": user,
            "cpu_pct": 0.0,
            "rss_kb": max(0, rss_kb),
            "exe": scrubbed["exe"],
            "cmdline": scrubbed["cmdline"],
            "redacted_count": scrubbed["redacted_count"],
        }

    def scanProcfs(self) -> List[Dict[str, Any]]:
        """Fallback Linux /proc process table reader when ps is unavailable."""
        if not self.proc_root.is_dir():
            return []
        rows: List[Dict[str, Any]] = []
        try:
            entries = sorted(self.proc_root.iterdir(), key=lambda p: p.name)
        except OSError:
            return []
        for ent in entries:
            if ent.is_dir() and ent.name.isdigit():
                row = self._readProcEntry(ent)
                if row is not None:
                    rows.append(row)
        return rows

    @classmethod
    def summarize(
        cls, rows: Sequence[Dict[str, Any]], top_n: int = DEFAULT_TOP_N
    ) -> Dict[str, Any]:
        """Compute aggregate CPU/RSS totals and top-N consumer lists."""
        limit = max(1, int(top_n))
        total_cpu = round(sum(float(r.get("cpu_pct") or 0.0) for r in rows), 2)
        total_rss = sum(int(r.get("rss_kb") or 0) for r in rows)
        redacted = sum(int(r.get("redacted_count") or 0) for r in rows)
        top_cpu = sorted(
            rows,
            key=lambda r: (-float(r.get("cpu_pct") or 0.0), -int(r.get("rss_kb") or 0), int(r.get("pid") or 0)),
        )[:limit]
        top_rss = sorted(
            rows,
            key=lambda r: (-int(r.get("rss_kb") or 0), -float(r.get("cpu_pct") or 0.0), int(r.get("pid") or 0)),
        )[:limit]
        return {
            "total_count": len(rows),
            "total_cpu_pct": total_cpu,
            "total_rss_kb": total_rss,
            "redacted_total": redacted,
            "top_cpu": top_cpu,
            "top_rss": top_rss,
        }

    def scan(
        self, top_n: int = DEFAULT_TOP_N, include_all: bool = False
    ) -> Dict[str, Any]:
        """Capture active process snapshot with secret scrubbing and totals."""
        source = "ps"
        rc, out = self._exec(self._PS_ARGV)
        rows = self.parsePsOutput(out, max_cmd_chars=self.max_cmd_chars) if rc == 0 else []
        if not rows and self.platform_name.startswith("linux"):
            rows = self.scanProcfs()
            source = "procfs" if rows else "unavailable"
        elif not rows:
            source = "unavailable"
        summary = self.summarize(rows, top_n=top_n)
        if include_all:
            selected = list(rows)
        else:
            seen_pids = set()
            selected = []
            for item in (*summary["top_cpu"], *summary["top_rss"]):
                pid = item["pid"]
                if pid not in seen_pids:
                    seen_pids.add(pid)
                    selected.append(item)
        return {
            "source": source,
            "total_count": summary["total_count"],
            "total_cpu_pct": summary["total_cpu_pct"],
            "total_rss_kb": summary["total_rss_kb"],
            "redacted_total": summary["redacted_total"],
            "top_cpu": summary["top_cpu"],
            "top_rss": summary["top_rss"],
            "processes": selected,
        }
