#!/usr/bin/env python3
"""Unit tests for mxy.node.NetFlowScanner."""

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

from mxy import node  # noqa: E402  # NetFlowScanner

_ProcRes = namedtuple("_ProcRes", ("returncode", "stdout"))


class TestNetFlowScanner(unittest.TestCase):
    """Verify traffic counter deltas, socket parsing, and listener diffs."""

    def test_parseProcNetDev(self) -> None:
        """Parse Linux /proc/net/dev rx/tx byte and packet counters."""
        raw = (
            "Inter-| Receive | Transmit\n"
            " face |bytes packets errs drop fifo frame compressed multicast"
            "|bytes packets errs drop fifo colls carrier compressed\n"
            "    lo: 1000 10 0 0 0 0 0 0 2000 20 0 0 0 0 0 0\n"
            "  eth0: 50000 400 0 0 0 0 0 0 90000 700 0 0 0 0 0 0\n"
        )
        res = node.NetFlowScanner.parseProcNetDev(raw)
        self.assertEqual(res["eth0"]["rx_bytes"], 50000)
        self.assertEqual(res["eth0"]["tx_packets"], 700)
        self.assertEqual(res["lo"]["rx_packets"], 10)

    def test_parseNetstatIb(self) -> None:
        """Parse macOS netstat -ib Link rows with and without MAC columns."""
        raw = (
            "Name  Mtu   Network       Address            Ipkts Ierrs     Ibytes    Opkts Oerrs     Obytes  Coll\n"
            "lo0   16384 <Link#1>                         1000     0     120000     1000     0     120000     0\n"
            "en0   1500  <Link#14>     aa:bb:cc:dd:ee:ff  5000     0    4000000     3000     0    2000000     0\n"
            "en0   1500  192.168.1/24  192.168.1.50       5000     0    4000000     3000     0    2000000     0\n"
        )
        res = node.NetFlowScanner.parseNetstatIb(raw)
        self.assertEqual(res["lo0"]["rx_bytes"], 120000)
        self.assertEqual(res["en0"]["rx_packets"], 5000)
        self.assertEqual(res["en0"]["tx_bytes"], 2000000)

    def test_computeDeltas(self) -> None:
        """Compute non-negative deltas and zero out unseen interfaces."""
        prev = {"en0": {"rx_bytes": 1000, "rx_packets": 10, "tx_bytes": 500, "tx_packets": 5}}
        curr = {
            "en0": {"rx_bytes": 2500, "rx_packets": 22, "tx_bytes": 900, "tx_packets": 9},
            "utun0": {"rx_bytes": 800, "rx_packets": 4, "tx_bytes": 200, "tx_packets": 2},
        }
        deltas = node.NetFlowScanner.computeDeltas(prev, curr)
        self.assertEqual(deltas["en0"]["rx_bytes"], 1500)
        self.assertEqual(deltas["en0"]["tx_packets"], 4)
        self.assertEqual(deltas["utun0"]["rx_bytes"], 0)

    def test_computeDeltas_wrap(self) -> None:
        """Handle counter wrap or interface reset without negative deltas."""
        prev = {"eth0": {"rx_bytes": 9000, "rx_packets": 90, "tx_bytes": 4000, "tx_packets": 40}}
        curr = {"eth0": {"rx_bytes": 300, "rx_packets": 3, "tx_bytes": 5000, "tx_packets": 50}}
        deltas = node.NetFlowScanner.computeDeltas(prev, curr)
        self.assertEqual(deltas["eth0"]["rx_bytes"], 300)
        self.assertEqual(deltas["eth0"]["tx_bytes"], 1000)

    def test_classifyBind(self) -> None:
        """Classify loopback versus exposed wildcard and LAN bind hosts."""
        cls = node.NetFlowScanner
        self.assertEqual(cls.classifyBind("127.0.0.1"), "loopback")
        self.assertEqual(cls.classifyBind("[::1]"), "loopback")
        self.assertEqual(cls.classifyBind("0.0.0.0"), "exposed")
        self.assertEqual(cls.classifyBind("*"), "exposed")

    def test_parseSsOutput(self) -> None:
        """Parse Linux ss -tunap listeners, process tags, and peers."""
        raw = (
            "Netid State Recv-Q Send-Q Local Address:Port Peer Address:Port Process\n"
            'tcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=42,fd=3))\n'
            'tcp LISTEN 0 128 127.0.0.1:8766 0.0.0.0:* users:(("python3",pid=99,fd=4))\n'
            'tcp ESTAB 0 0 100.64.0.2:50000 100.64.0.1:22 users:(("ssh",pid=101,fd=5))\n'
        )
        res = node.NetFlowScanner.parseSsOutput(raw)
        self.assertEqual(len(res["listeners"]), 2)
        self.assertEqual(res["listeners"][0]["port"], 22)
        self.assertEqual(res["listeners"][0]["bind_scope"], "exposed")
        self.assertEqual(res["listeners"][0]["process"], "sshd")
        self.assertEqual(res["listeners"][1]["bind_scope"], "loopback")
        self.assertEqual(res["established"][0]["remote_host"], "100.64.0.1")

    def test_parseLsofOutput(self) -> None:
        """Parse macOS lsof TCP listeners, UDP binds, and established peers."""
        raw = (
            "COMMAND PID USER FD TYPE DEVICE SIZE/OFF NODE NAME\n"
            "python3 88 wmh 5u IPv4 0x1 0t0 TCP 127.0.0.1:8766 (LISTEN)\n"
            "sshd 12 root 6u IPv4 0x2 0t0 TCP *:22 (LISTEN)\n"
            "Chrome 50 wmh 9u IPv4 0x3 0t0 TCP 192.168.1.5:51000->142.250.1.1:443 (ESTABLISHED)\n"
        )
        res = node.NetFlowScanner.parseLsofOutput(raw)
        self.assertEqual(len(res["listeners"]), 2)
        self.assertEqual(res["listeners"][0]["port"], 22)
        self.assertEqual(res["listeners"][0]["bind_scope"], "exposed")
        self.assertEqual(res["established"][0]["remote_port"], 443)

    def test_parseNetstatSock(self) -> None:
        """Parse BSD netstat -an fallback lines for listeners and peers."""
        raw = (
            "tcp4 0 0 127.0.0.1.7704 *.* LISTEN\n"
            "tcp4 0 0 192.168.1.5.52000 1.1.1.1.443 ESTABLISHED\n"
        )
        res = node.NetFlowScanner.parseNetstatSock(raw)
        self.assertEqual(res["listeners"][0]["port"], 7704)
        self.assertEqual(res["established"][0]["remote_host"], "1.1.1.1")

    def test_diffListeners(self) -> None:
        """Detect added exposed sockets and removed baseline sockets."""
        prev = [{"proto": "tcp", "host": "127.0.0.1", "port": 8766, "bind_scope": "loopback"}]
        curr = [{"proto": "tcp", "host": "0.0.0.0", "port": 8080, "bind_scope": "exposed"}]
        diff = node.NetFlowScanner.diffListeners(prev, curr)
        self.assertTrue(diff["changed"])
        self.assertEqual(len(diff["added"]), 1)
        self.assertEqual(len(diff["exposed_added"]), 1)
        self.assertEqual(diff["removed"][0]["port"], 8766)

    def test_scan_linux(self) -> None:
        """Combine /proc/net/dev deltas and ss sockets with baseline diff."""
        with tempfile.TemporaryDirectory() as tmp:
            proc_net = Path(tmp).resolve() / "net"
            proc_net.mkdir(parents=True)
            (proc_net / "dev").write_text(
                "Inter-|R|T\n face|b|b\n eth0: 5000 50 0 0 0 0 0 0 3000 30 0 0 0 0 0 0\n",
                encoding="utf-8",
            )
            ss_out = 'tcp LISTEN 0 128 0.0.0.0:9000 0.0.0.0:* users:(("vllm",pid=7,fd=3))\n'
            scanner = node.NetFlowScanner(
                platform_name="linux",
                proc_root=Path(tmp).resolve(),
                run_cmd=lambda _argv, timeout=5.0: _ProcRes(0, ss_out),
            )
            prev_c = {"eth0": {"rx_bytes": 1000, "rx_packets": 10, "tx_bytes": 1000, "tx_packets": 10}}
            snap = scanner.scan(prev_counters=prev_c, prev_listeners=[])
            self.assertEqual(snap["total_rx_delta"], 4000)
            self.assertEqual(snap["exposed_count"], 1)
            self.assertTrue(snap["listener_diff"]["changed"])

    def test_scan_darwin(self) -> None:
        """Combine netstat -ib and lsof via injectable seam on Darwin."""
        def _fake(argv, timeout=5.0):
            if argv[0] == "netstat":
                return _ProcRes(
                    0,
                    "Name Mtu Network Address Ipkts Ierrs Ibytes Opkts Oerrs Obytes Coll\n"
                    "en0 1500 <Link#4> aa:bb:cc:dd:ee:ff 100 0 50000 80 0 20000 0\n",
                )
            if argv[0] == "lsof":
                return _ProcRes(
                    0,
                    "COMMAND PID USER FD TYPE DEVICE SIZE/OFF NODE NAME\n"
                    "python3 9 wmh 3u IPv4 0x1 0t0 TCP 127.0.0.1:8766 (LISTEN)\n",
                )
            return _ProcRes(1, "")

        scanner = node.NetFlowScanner(platform_name="darwin", run_cmd=_fake)
        snap = scanner.scan()
        self.assertEqual(snap["counter_source"], "darwin_netstat")
        self.assertEqual(snap["socket_source"], "lsof")
        self.assertEqual(snap["primary_iface"], "en0")
        self.assertEqual(snap["listener_count"], 1)

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps NetFlowScanner cleanly."""
        importlib.import_module("mxy.node.NetFlowScanner")
        self.assertTrue(isinstance(node.NetFlowScanner, type))


if __name__ == "__main__":
    unittest.main()
