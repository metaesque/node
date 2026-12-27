"""TP-Link Kasa HS300 tared AC outlet poller with deterministic mock mode."""

import json
import socket
import statistics
import struct
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence


class KasaMeter:
    """Polls TP-Link Kasa HS300 AC outlets via XOR-TCP or mock wattage feeds."""

    DEFAULT_PORT = 9999
    DEFAULT_TIMEOUT_SEC = 2.0
    XOR_SEED = 171
    NOMINAL_AC_VOLTS = 120.0

    def __init__(
        self,
        host: str = "",
        port: int = DEFAULT_PORT,
        timeout_sec: float = DEFAULT_TIMEOUT_SEC,
        transport_fn: Optional[Callable[[str, int, bytes], bytes]] = None,
        clock_fn: Optional[Callable[[], float]] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
        mock_watts: Optional[float] = None,
        mock_series: Optional[Sequence[float]] = None,
    ) -> None:
        """Bind Kasa host, mock wattage feeds, and injectable I/O seams."""
        self.host = str(host or "").strip()
        self.port = int(port)
        self.timeout_sec = float(timeout_sec)
        self._transport_fn = transport_fn
        self._clock_fn = clock_fn if callable(clock_fn) else time.time
        self._sleep_fn = sleep_fn if callable(sleep_fn) else time.sleep
        self._mock_watts = (
            float(mock_watts) if mock_watts is not None else None
        )
        self._mock_series: List[float] = (
            [float(x) for x in mock_series] if mock_series is not None else []
        )
        self._mock_idx = 0
        self._tare_w = 0.0

    @classmethod
    def xorEncode(cls, payload: Any) -> bytes:
        """Encode JSON dict or text into 4-byte framed Kasa XOR-autokey bytes."""
        if isinstance(payload, bytes):
            raw = payload
        elif isinstance(payload, str):
            raw = payload.encode("utf-8")
        else:
            raw = json.dumps(
                payload, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
        key = cls.XOR_SEED
        out = bytearray(len(raw))
        for idx, byte in enumerate(raw):
            enc = byte ^ key
            out[idx] = enc
            key = enc
        return struct.pack(">I", len(out)) + bytes(out)

    @classmethod
    def xorDecode(cls, framed: bytes) -> Dict[str, Any]:
        """Decode 4-byte framed Kasa XOR-autokey response into a JSON dict."""
        if len(framed) < 4:
            raise ValueError("Kasa frame shorter than 4-byte length header")
        size = struct.unpack(">I", framed[:4])[0]
        body = framed[4 : 4 + size]
        if len(body) < size:
            raise ValueError(
                f"Truncated Kasa payload: expected {size}B, got {len(body)}B"
            )
        key = cls.XOR_SEED
        out = bytearray(size)
        for idx, byte in enumerate(body):
            out[idx] = byte ^ key
            key = byte
        parsed = json.loads(out.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("Kasa payload did not decode to a JSON object")
        return parsed

    def _isMock(self) -> bool:
        """Return True when deterministic mock wattage feeds are active."""
        return self._mock_watts is not None or bool(self._mock_series)

    def _nextMockWatts(self) -> float:
        """Return the next mock AC wattage reading without raising StopIteration."""
        if self._mock_series:
            idx = min(self._mock_idx, len(self._mock_series) - 1)
            self._mock_idx += 1
            return self._mock_series[idx]
        return float(self._mock_watts or 0.0)

    def _sendTcp(self, framed: bytes) -> bytes:
        """Send one framed Kasa request over TCP port 9999 and return frame."""
        if not self.host:
            raise ValueError("KasaMeter requires host or mock wattage input")
        with socket.create_connection(
            (self.host, self.port), timeout=self.timeout_sec
        ) as sock:
            sock.settimeout(self.timeout_sec)
            sock.sendall(framed)
            hdr = self._recvExact(sock, 4)
            size = struct.unpack(">I", hdr)[0]
            body = self._recvExact(sock, size)
            return hdr + body

    @staticmethod
    def _recvExact(sock: socket.socket, count: int) -> bytes:
        """Read exactly count bytes from sock or raise EOFError."""
        chunks: List[bytes] = []
        remaining = count
        while remaining > 0:
            chunk = sock.recv(remaining)
            if not chunk:
                raise EOFError("Socket closed before Kasa frame completed")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _query(self, cmd_obj: Dict[str, Any]) -> Dict[str, Any]:
        """Encode, transmit, and decode one Kasa smart-plug JSON command."""
        framed = self.xorEncode(cmd_obj)
        if callable(self._transport_fn):
            reply = self._transport_fn(self.host, self.port, framed)
        else:
            reply = self._sendTcp(framed)
        return self.xorDecode(reply)

    def listOutlets(self) -> List[Dict[str, Any]]:
        """Return HS300 child outlet descriptors with slot, id, alias, state."""
        if self._isMock():
            return [
                {
                    "slot": idx,
                    "id": f"MOCKHS300{idx:02d}",
                    "alias": f"Outlet {idx}",
                    "state": 1,
                }
                for idx in range(6)
            ]
        resp = self._query({"system": {"get_sysinfo": {}}})
        sysinfo = (resp.get("system") or {}).get("get_sysinfo") or {}
        children = sysinfo.get("children") or []
        out: List[Dict[str, Any]] = []
        for idx, child in enumerate(children):
            out.append(
                {
                    "slot": idx,
                    "id": str(child.get("id") or ""),
                    "alias": str(child.get("alias") or f"Outlet {idx}"),
                    "state": int(child.get("state", 0)),
                }
            )
        return out

    def _resolveChildId(self, outlet: int | str) -> str:
        """Resolve integer slot index, alias, or explicit child_id string."""
        if isinstance(outlet, str):
            raw = outlet.strip()
            if not raw:
                return ""
            if not raw.isdigit():
                for item in self.listOutlets():
                    if item["id"] == raw or item["alias"].lower() == raw.lower():
                        return item["id"]
                return raw
            slot = int(raw)
        else:
            slot = int(outlet)
        outlets = self.listOutlets()
        if 0 <= slot < len(outlets):
            return outlets[slot]["id"]
        raise ValueError(f"HS300 outlet slot out of range: {outlet!r}")

    @staticmethod
    def _extractRealtime(rt: Dict[str, Any]) -> Dict[str, float]:
        """Normalize firmware v1 (W/V/A) and v2 (mW/mV/mA) emeter payloads."""
        if "power_mw" in rt:
            watts = float(rt.get("power_mw", 0.0)) / 1000.0
            volts = float(rt.get("voltage_mv", 0.0)) / 1000.0
            amps = float(rt.get("current_ma", 0.0)) / 1000.0
            kwh = float(rt.get("total_wh", 0.0)) / 1000.0
        else:
            watts = float(rt.get("power", 0.0))
            volts = float(rt.get("voltage", 0.0))
            amps = float(rt.get("current", 0.0))
            kwh = float(rt.get("total", 0.0))
        return {
            "watts": round(watts, 4),
            "volts": round(volts, 4),
            "amps": round(amps, 4),
            "total_kwh": round(kwh, 4),
        }

    def readOutlet(self, outlet: int | str = 0) -> Dict[str, Any]:
        """Read one AC power sample from the requested HS300 outlet or mock."""
        ts = round(float(self._clock_fn()), 6)
        if self._isMock():
            watts = round(self._nextMockWatts(), 4)
            volts = self.NOMINAL_AC_VOLTS
            amps = round(watts / volts, 4) if volts > 0 else 0.0
            return {
                "outlet": outlet,
                "watts": watts,
                "volts": volts,
                "amps": amps,
                "total_kwh": 0.0,
                "source": "mock",
                "ts": ts,
            }
        child_id = self._resolveChildId(outlet)
        cmd: Dict[str, Any] = {"emeter": {"get_realtime": {}}}
        if child_id:
            cmd["context"] = {"child_ids": [child_id]}
        resp = self._query(cmd)
        rt = (resp.get("emeter") or {}).get("get_realtime") or {}
        if int(rt.get("err_code", 0)) != 0:
            raise RuntimeError(f"Kasa emeter error: {rt}")
        vals = self._extractRealtime(rt)
        return {
            "outlet": outlet,
            "child_id": child_id,
            "watts": vals["watts"],
            "volts": vals["volts"],
            "amps": vals["amps"],
            "total_kwh": vals["total_kwh"],
            "source": "kasa",
            "ts": ts,
        }

    def _collectWatts(
        self, outlet: int | str, samples: int, interval_sec: float
    ) -> tuple[List[float], str]:
        """Collect N sequential wattage samples sleeping interval_sec between."""
        count = max(1, int(samples))
        readings: List[float] = []
        source = "mock" if self._isMock() else "kasa"
        for idx in range(count):
            sample = self.readOutlet(outlet)
            readings.append(float(sample["watts"]))
            source = str(sample.get("source") or source)
            if idx + 1 < count and interval_sec > 0.0:
                self._sleep_fn(float(interval_sec))
        return readings, source

    @staticmethod
    def _summarize(values: Iterable[float]) -> Dict[str, float]:
        """Compute mean, population stdev, min, and max for a reading list."""
        nums = [float(v) for v in values]
        mean_w = statistics.fmean(nums)
        stdev_w = statistics.pstdev(nums) if len(nums) > 1 else 0.0
        return {
            "mean_w": round(mean_w, 4),
            "stdev_w": round(stdev_w, 4),
            "min_w": round(min(nums), 4),
            "max_w": round(max(nums), 4),
        }

    def tareBaseline(
        self,
        outlet: int | str = 0,
        samples: int = 5,
        interval_sec: float = 0.25,
    ) -> Dict[str, Any]:
        """Measure idle AC baseline wattage on outlet and cache tare_w."""
        readings, source = self._collectWatts(outlet, samples, interval_sec)
        stats = self._summarize(readings)
        self._tare_w = stats["mean_w"]
        return {
            "outlet": outlet,
            "tare_w": stats["mean_w"],
            "stdev_w": stats["stdev_w"],
            "min_w": stats["min_w"],
            "max_w": stats["max_w"],
            "samples": len(readings),
            "readings": readings,
            "source": source,
            "ts": round(float(self._clock_fn()), 6),
        }

    def pollDelta(
        self,
        outlet: int | str = 0,
        tare_w: Optional[float] = None,
        samples: int = 5,
        interval_sec: float = 0.25,
    ) -> Dict[str, Any]:
        """Poll AC wattage under load and subtract tare_w for net_w delta."""
        eff_tare = (
            round(float(tare_w), 4) if tare_w is not None else self._tare_w
        )
        readings, source = self._collectWatts(outlet, samples, interval_sec)
        stats = self._summarize(readings)
        gross_w = stats["mean_w"]
        net_w = round(gross_w - eff_tare, 4)
        return {
            "outlet": outlet,
            "gross_w": gross_w,
            "tare_w": eff_tare,
            "net_w": net_w,
            "min_w": stats["min_w"],
            "max_w": stats["max_w"],
            "stdev_w": stats["stdev_w"],
            "samples": len(readings),
            "source": source,
            "ts": round(float(self._clock_fn()), 6),
        }
