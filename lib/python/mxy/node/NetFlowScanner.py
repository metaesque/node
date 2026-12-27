"""Cross-platform stdlib network traffic, socket, and listener scanner."""

from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


class NetFlowScanner:
    """Samples interface traffic deltas, listeners, and remote endpoints."""

    DEFAULT_TIMEOUT_SEC = 5.0
    COUNTER_KEYS = ("rx_bytes", "rx_packets", "tx_bytes", "tx_packets")

    _SS_PROC_RE = re.compile(r'users:\(\("([^"]+)",pid=(\d+)')
    _LSOF_LINK_RE = re.compile(r"^(.+?)->(.+)$")
    _DOT_PORT_RE = re.compile(r"^(.+)\.(\d+|\*)$")

    def __init__(
        self,
        platform_name: Optional[str] = None,
        proc_root: Optional[str | Path] = None,
        run_cmd: Optional[Callable[..., Any]] = None,
    ) -> None:
        """Bind platform family, procfs root, and injectable command seam."""
        self.platform_name: str = str(platform_name or sys.platform).lower()
        self.proc_root: Path = Path(proc_root) if proc_root else Path("/proc")
        self._run_cmd = run_cmd

    def _exec(self, argv: Sequence[str]) -> Tuple[int, str]:
        """Run a short read-only network command and return (rc, stdout)."""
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
    def parseProcNetDev(cls, raw_text: str) -> Dict[str, Dict[str, int]]:
        """Parse Linux /proc/net/dev into per-interface rx/tx counters."""
        counters: Dict[str, Dict[str, int]] = {}
        for line in str(raw_text or "").splitlines():
            if ":" not in line:
                continue
            iface_raw, rest = line.split(":", 1)
            iface = iface_raw.strip()
            parts = rest.split()
            if not iface or len(parts) < 10:
                continue
            try:
                counters[iface] = {
                    "rx_bytes": int(parts[0]),
                    "rx_packets": int(parts[1]),
                    "tx_bytes": int(parts[8]),
                    "tx_packets": int(parts[9]),
                }
            except ValueError:
                continue
        return counters

    @classmethod
    def parseNetstatIb(cls, raw_text: str) -> Dict[str, Dict[str, int]]:
        """Parse macOS netstat -ib Link rows into per-interface counters."""
        counters: Dict[str, Dict[str, int]] = {}
        for line in str(raw_text or "").splitlines():
            parts = line.split()
            if len(parts) < 10 or parts[0].lower() == "name":
                continue
            link_idx = next(
                (i for i, tok in enumerate(parts) if tok.startswith("<Link#")),
                -1,
            )
            if link_idx < 1:
                continue
            iface = parts[0].rstrip("*")
            num_start = link_idx + 1
            if num_start < len(parts) and not parts[num_start].isdigit():
                num_start += 1
            nums = parts[num_start:]
            if len(nums) < 6:
                continue
            try:
                counters[iface] = {
                    "rx_packets": int(nums[0]),
                    "rx_bytes": int(nums[2]),
                    "tx_packets": int(nums[3]),
                    "tx_bytes": int(nums[5]),
                }
            except ValueError:
                continue
        return counters

    @classmethod
    def computeDeltas(
        cls,
        prev: Optional[Mapping[str, Mapping[str, Any]]],
        curr: Mapping[str, Mapping[str, Any]],
    ) -> Dict[str, Dict[str, int]]:
        """Compute counter-wrap-safe interface byte and packet deltas."""
        prev_map = prev or {}
        deltas: Dict[str, Dict[str, int]] = {}
        for iface, c_row in curr.items():
            p_row = prev_map.get(iface)
            if not isinstance(p_row, Mapping):
                deltas[iface] = {k: 0 for k in cls.COUNTER_KEYS}
                continue
            row_delta: Dict[str, int] = {}
            for key in cls.COUNTER_KEYS:
                c_val = max(0, int(c_row.get(key) or 0))
                p_val = max(0, int(p_row.get(key) or 0))
                row_delta[key] = (c_val - p_val) if c_val >= p_val else c_val
            deltas[iface] = row_delta
        return deltas

    @staticmethod
    def _splitEndpoint(raw_ep: str, dot_port: bool = False) -> Tuple[str, int]:
        """Split host and numeric port from colon or BSD dot endpoint."""
        tok = str(raw_ep or "").strip()
        if not tok:
            return "", 0
        if dot_port:
            m_dot = NetFlowScanner._DOT_PORT_RE.match(tok)
            if m_dot:
                host, port_s = m_dot.group(1), m_dot.group(2)
                return host.strip("[]"), (int(port_s) if port_s.isdigit() else 0)
        if tok.startswith("[") and "]:" in tok:
            host, port_s = tok[1:].rsplit("]:", 1)
        elif ":" in tok:
            host, port_s = tok.rsplit(":", 1)
        else:
            return tok, 0
        host = host.split("%", 1)[0].strip("[]")
        return host, (int(port_s) if port_s.isdigit() else 0)

    @classmethod
    def classifyBind(cls, host: str) -> str:
        """Classify bind address as loopback or exposed."""
        norm = str(host or "").strip().strip("[]").split("%", 1)[0].lower()
        if norm in ("127.0.0.1", "::1", "localhost") or norm.startswith("127."):
            return "loopback"
        return "exposed"

    @classmethod
    def _buildListener(
        cls, proto: str, host: str, port: int, proc: str = "", pid: Optional[int] = None
    ) -> Dict[str, Any]:
        """Build a normalized listening socket descriptor with bind scope."""
        clean_host = str(host or "*").strip() or "*"
        return {
            "proto": str(proto or "tcp").lower()[:3],
            "host": clean_host,
            "port": int(port),
            "bind_scope": cls.classifyBind(clean_host),
            "process": str(proc or ""),
            "pid": int(pid) if pid is not None else None,
        }

    @classmethod
    def _dedupSockets(
        cls,
        listeners: List[Dict[str, Any]],
        established: List[Dict[str, Any]],
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Deduplicate and sort listeners and established remote endpoints."""
        seen_l = set()
        uniq_l: List[Dict[str, Any]] = []
        for item in listeners:
            key = (item["proto"], item["host"], item["port"])
            if key not in seen_l:
                seen_l.add(key)
                uniq_l.append(item)
        uniq_l.sort(key=lambda r: (r["proto"], r["port"], r["host"]))

        seen_e = set()
        uniq_e: List[Dict[str, Any]] = []
        for item in established:
            key = (item["proto"], item["remote_host"], item["remote_port"], item["process"])
            if key not in seen_e:
                seen_e.add(key)
                uniq_e.append(item)
        uniq_e.sort(key=lambda r: (r["proto"], r["remote_host"], r["remote_port"]))
        return {"listeners": uniq_l, "established": uniq_e}

    @classmethod
    def parseSsOutput(cls, raw_text: str) -> Dict[str, List[Dict[str, Any]]]:
        """Parse Linux ss -tunap output into listeners and established peers."""
        listeners: List[Dict[str, Any]] = []
        established: List[Dict[str, Any]] = []
        for line in str(raw_text or "").splitlines():
            parts = line.split()
            if len(parts) < 6 or parts[0].lower() in ("netid", "state"):
                continue
            proto = parts[0].lower()
            if not proto.startswith(("tcp", "udp")):
                continue
            state = parts[1].upper()
            l_host, l_port = cls._splitEndpoint(parts[4])
            r_host, r_port = cls._splitEndpoint(parts[5])
            proc_name, pid = "", None
            if len(parts) > 6:
                m_proc = cls._SS_PROC_RE.search(" ".join(parts[6:]))
                if m_proc:
                    proc_name, pid = m_proc.group(1), int(m_proc.group(2))
            if state == "LISTEN" or (proto.startswith("udp") and state == "UNCONN" and l_port > 0):
                listeners.append(cls._buildListener(proto, l_host, l_port, proc_name, pid))
            elif state == "ESTAB" and r_host and r_port > 0:
                established.append(
                    {
                        "proto": proto[:3],
                        "local_port": l_port,
                        "remote_host": r_host,
                        "remote_port": r_port,
                        "process": proc_name,
                        "pid": pid,
                    }
                )
        return cls._dedupSockets(listeners, established)

    @classmethod
    def parseLsofOutput(cls, raw_text: str) -> Dict[str, List[Dict[str, Any]]]:
        """Parse macOS lsof -nP -i output into listeners and remote peers."""
        listeners: List[Dict[str, Any]] = []
        established: List[Dict[str, Any]] = []
        for line in str(raw_text or "").splitlines():
            parts = line.split()
            if len(parts) < 9 or parts[0].upper() == "COMMAND":
                continue
            proc_name = parts[0]
            pid = int(parts[1]) if parts[1].isdigit() else None
            proto = parts[7].lower()
            if proto not in ("tcp", "udp"):
                continue
            name_tok = parts[8]
            state_tok = parts[9].upper() if len(parts) > 9 else ""
            if "(LISTEN)" in state_tok:
                l_host, l_port = cls._splitEndpoint(name_tok)
                if l_port > 0:
                    listeners.append(cls._buildListener(proto, l_host, l_port, proc_name, pid))
            elif "->" in name_tok and "(ESTABLISHED)" in state_tok:
                m_link = cls._LSOF_LINK_RE.match(name_tok)
                if m_link:
                    _, l_port = cls._splitEndpoint(m_link.group(1))
                    r_host, r_port = cls._splitEndpoint(m_link.group(2))
                    if r_host and r_port > 0:
                        established.append(
                            {
                                "proto": proto,
                                "local_port": l_port,
                                "remote_host": r_host,
                                "remote_port": r_port,
                                "process": proc_name,
                                "pid": pid,
                            }
                        )
            elif proto == "udp" and "->" not in name_tok:
                l_host, l_port = cls._splitEndpoint(name_tok)
                if l_port > 0:
                    listeners.append(cls._buildListener(proto, l_host, l_port, proc_name, pid))
        return cls._dedupSockets(listeners, established)

    @classmethod
    def parseNetstatSock(cls, raw_text: str) -> Dict[str, List[Dict[str, Any]]]:
        """Parse BSD/macOS netstat -an fallback for listeners and endpoints."""
        listeners: List[Dict[str, Any]] = []
        established: List[Dict[str, Any]] = []
        for line in str(raw_text or "").splitlines():
            parts = line.split()
            if len(parts) < 5:
                continue
            proto = parts[0].lower()
            if not proto.startswith(("tcp", "udp")):
                continue
            l_host, l_port = cls._splitEndpoint(parts[3], dot_port=True)
            r_host, r_port = cls._splitEndpoint(parts[4], dot_port=True)
            state = parts[5].upper() if len(parts) > 5 else ""
            if state == "LISTEN" or (proto.startswith("udp") and l_port > 0 and r_port == 0):
                listeners.append(cls._buildListener(proto, l_host, l_port))
            elif state == "ESTABLISHED" and r_host and r_port > 0:
                established.append(
                    {
                        "proto": proto[:3],
                        "local_port": l_port,
                        "remote_host": r_host,
                        "remote_port": r_port,
                        "process": "",
                        "pid": None,
                    }
                )
        return cls._dedupSockets(listeners, established)

    @classmethod
    def diffListeners(
        cls,
        prev: Iterable[Mapping[str, Any]],
        curr: Iterable[Mapping[str, Any]],
    ) -> Dict[str, Any]:
        """Detect added and removed listening sockets relative to baseline."""
        def _key(item: Mapping[str, Any]) -> Tuple[str, str, int]:
            return (
                str(item.get("proto") or "tcp").lower()[:3],
                str(item.get("host") or "*"),
                int(item.get("port") or 0),
            )

        prev_map = {_key(i): dict(i) for i in (prev or ())}
        curr_map = {_key(i): dict(i) for i in (curr or ())}
        added = [curr_map[k] for k in sorted(curr_map.keys() - prev_map.keys())]
        removed = [prev_map[k] for k in sorted(prev_map.keys() - curr_map.keys())]
        exposed_added = [r for r in added if r.get("bind_scope") == "exposed"]
        return {
            "added": added,
            "removed": removed,
            "exposed_added": exposed_added,
            "changed": bool(added or removed),
        }

    def _collectCounters(self) -> Tuple[str, Dict[str, Dict[str, int]]]:
        """Collect per-interface raw counters from Linux procfs or netstat."""
        if self.platform_name.startswith("linux"):
            dev_p = self.proc_root / "net" / "dev"
            if dev_p.is_file():
                try:
                    raw = dev_p.read_text(encoding="utf-8", errors="replace")
                    return "proc_net_dev", self.parseProcNetDev(raw)
                except OSError:
                    pass
        if self.platform_name == "darwin":
            rc, out = self._exec(["netstat", "-ib"])
            if rc == 0 and out.strip():
                return "darwin_netstat", self.parseNetstatIb(out)
        return "unavailable", {}

    def _collectSockets(self) -> Tuple[str, Dict[str, List[Dict[str, Any]]]]:
        """Collect active listeners and established remote endpoints."""
        if self.platform_name.startswith("linux"):
            rc, out = self._exec(["ss", "-tunap"])
            if rc == 0 and out.strip():
                return "ss", self.parseSsOutput(out)
        if self.platform_name == "darwin":
            rc_l, out_l = self._exec(["lsof", "-nP", "-iTCP", "-iUDP"])
            if rc_l == 0 and out_l.strip():
                return "lsof", self.parseLsofOutput(out_l)
            rc_n, out_n = self._exec(["netstat", "-an"])
            if rc_n == 0 and out_n.strip():
                return "netstat", self.parseNetstatSock(out_n)
        return "unavailable", {"listeners": [], "established": []}

    def scan(
        self,
        prev_counters: Optional[Mapping[str, Mapping[str, Any]]] = None,
        prev_listeners: Optional[Iterable[Mapping[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Sample interface deltas, sockets, exposure counts, and anomalies."""
        ctr_src, counters = self._collectCounters()
        deltas = self.computeDeltas(prev_counters, counters)
        sock_src, sockets = self._collectSockets()
        listeners = sockets["listeners"]
        established = sockets["established"]
        diff = (
            self.diffListeners(prev_listeners, listeners)
            if prev_listeners is not None
            else {"added": [], "removed": [], "exposed_added": [], "changed": False}
        )
        non_lo = [
            (ifc, row["rx_bytes"] + row["tx_bytes"])
            for ifc, row in deltas.items()
            if not ifc.startswith("lo")
        ]
        if non_lo:
            non_lo.sort(key=lambda p: (-p[1], p[0]))
            primary_if = non_lo[0][0]
        else:
            primary_if = sorted(counters.keys())[0] if counters else ""
        return {
            "counter_source": ctr_src,
            "socket_source": sock_src,
            "primary_iface": primary_if,
            "interfaces": counters,
            "deltas": deltas,
            "total_rx_delta": sum(r["rx_bytes"] for r in deltas.values()),
            "total_tx_delta": sum(r["tx_bytes"] for r in deltas.values()),
            "listeners": listeners,
            "listener_count": len(listeners),
            "exposed_count": sum(1 for r in listeners if r["bind_scope"] == "exposed"),
            "established": established,
            "established_count": len(established),
            "listener_diff": diff,
        }
