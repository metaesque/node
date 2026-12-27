"""macOS ioreg and system_profiler USB-PD, E-Marker, and link-speed parser."""

import json
import re
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence

from .LinuxUsbProbe import LinuxUsbProbe
from .PowerMath import PowerMath


class MacPdProbe:
    """Parses macOS USB-PD wattage, E-Marker capability, and USB link speeds."""

    _SPEED_RE = re.compile(
        r"(\d+(?:\.\d+)?)\s*(gb/s|gbps|mb/s|mbps|kb/s|kbps)",
        re.IGNORECASE,
    )
    _KV_HEX_RE = re.compile(r'"([A-Za-z0-9_]+)"\s*=\s*(0[xX][0-9a-fA-F]+)')
    _KV_INT_RE = re.compile(r'"([A-Za-z0-9_]+)"\s*=\s*(-?\d+)(?![xX0-9a-fA-F])')
    _KV_STR_RE = re.compile(r'"([A-Za-z0-9_]+)"\s*=\s*"([^"]*)"')
    _KV_BOOL_RE = re.compile(r'"([A-Za-z0-9_]+)"\s*=\s*(Yes|No|true|false)')
    _VDO_SPEED_MBPS = {
        0: 480.0,
        1: 5000.0,
        2: 10000.0,
        3: 40000.0,
        4: 80000.0,
    }
    _VDO_KEYS = (
        "CableVDO",
        "CableVDO1",
        "CableVdo",
        "PassiveCableVDO",
        "ActiveCableVDO1",
        "DiscoverIdentityCableVDO",
    )
    _PDO_KEYS = (
        "ActivePDO",
        "SelectedPDO",
        "NegotiatedPDO",
        "OperatingPDO",
        "SourcePDO",
        "AdapterPDO",
    )
    _CURR_KEYS = (
        "Current",
        "AdapterCurrent",
        "OperatingCurrent",
        "NegotiatedCurrent",
        "MaxCurrent",
    )
    _VOLT_KEYS = ("AdapterVoltage", "OperatingVoltage", "Voltage")

    def __init__(
        self,
        platform_name: Optional[str] = None,
        run_cmd: Optional[Callable[..., Any]] = None,
        linux_probe: Optional[LinuxUsbProbe] = None,
    ) -> None:
        """Bind platform family, subprocess seam, and Linux USB probe."""
        self.platform_name = str(platform_name or sys.platform).lower()
        self._run_cmd = run_cmd if callable(run_cmd) else subprocess.run
        self._linux_probe = (
            linux_probe
            if linux_probe is not None
            else LinuxUsbProbe(run_cmd=self._run_cmd)
        )

    def _exec(self, argv: Sequence[str], timeout: float = 5.0) -> str:
        """Execute one read-only macOS probe command and return stdout text."""
        try:
            proc = self._run_cmd(
                list(argv),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return ""
        if getattr(proc, "returncode", 1) != 0:
            return ""
        return str(getattr(proc, "stdout", "") or "")

    @classmethod
    def _parseKvBlock(cls, text: str) -> Dict[str, Any]:
        """Extract hex, integer, string, and boolean properties from ioreg."""
        out: Dict[str, Any] = {}
        for key, val in cls._KV_INT_RE.findall(text):
            out[key] = int(val)
        for key, val in cls._KV_HEX_RE.findall(text):
            out[key] = int(val, 16)
        for key, val in cls._KV_STR_RE.findall(text):
            out[key] = val
        for key, val in cls._KV_BOOL_RE.findall(text):
            out[key] = val.lower() in ("yes", "true")
        return out

    @staticmethod
    def _extractBlocks(text: str, key: str) -> List[str]:
        """Extract balanced brace block contents assigned to key in ioreg."""
        pat = re.compile(rf'"{re.escape(key)}"\s*=\s*\(?\s*\{{')
        blocks: List[str] = []
        for match in pat.finditer(text):
            start = match.end()
            depth = 1
            pos = start
            end_lim = len(text)
            while pos < end_lim and depth > 0:
                ch = text[pos]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                pos += 1
            if depth == 0:
                blocks.append(text[start : pos - 1])
        return blocks

    @staticmethod
    def _parseWord(raw: Any) -> Optional[int]:
        """Convert int or hex/decimal string into an unsigned 32-bit word."""
        if raw is None or isinstance(raw, bool):
            return None
        if isinstance(raw, int):
            return raw if raw > 0 else None
        text = str(raw).strip().strip("<>")
        if not text:
            return None
        try:
            val = int(text, 16) if text.lower().startswith("0x") else int(text, 0)
        except ValueError:
            return None
        return val if val > 0 else None

    @staticmethod
    def _scaleVolts(raw: Optional[int]) -> Optional[float]:
        """Normalize mV or V integer into float volts."""
        if raw is None or raw <= 0:
            return None
        return round(raw / 1000.0, 4) if raw > 100 else round(float(raw), 4)

    @staticmethod
    def _scaleAmps(raw: Optional[int]) -> Optional[float]:
        """Normalize mA or A integer into float amps."""
        if raw is None or raw <= 0:
            return None
        if raw > 100000:
            return None
        return round(raw / 1000.0, 4) if raw > 20 else round(float(raw), 4)

    @staticmethod
    def _scaleWatts(raw: Optional[int]) -> Optional[float]:
        """Normalize mW or W integer into float watts."""
        if raw is None or raw <= 0:
            return None
        return round(raw / 1000.0, 4) if raw > 500 else round(float(raw), 4)

    @staticmethod
    def _firstKey(
        sources: Sequence[Dict[str, Any]], keys: Sequence[str]
    ) -> Optional[Any]:
        """Return first non-empty value for keys across ordered dicts."""
        for src in sources:
            for key in keys:
                val = src.get(key)
                if val is not None and val != "":
                    return val
        return None

    @classmethod
    def parseCableVdo(cls, raw_vdo: Any) -> Dict[str, Any]:
        """Decode 32-bit USB-PD Cable VDO for 3A/5A, 240W EPR, and speed."""
        word = cls._parseWord(raw_vdo)
        if word is None:
            return {}
        curr_code = (word >> 5) & 0x3
        max_a = 5.0 if curr_code == 2 else (3.0 if curr_code == 1 else None)
        epr = bool((word >> 17) & 0x1)
        if epr:
            max_v: Optional[float] = 48.0
            max_a = max_a if max_a is not None else 5.0
            max_w: Optional[float] = PowerMath.dcWatts(max_v, max_a)
        elif max_a is not None:
            max_v = 20.0
            max_w = PowerMath.dcWatts(max_v, max_a)
        else:
            max_v = None
            max_w = None
        speed_mbps = cls._VDO_SPEED_MBPS.get(word & 0x7)
        return {
            "raw": f"0x{word:08x}",
            "max_a": max_a,
            "max_v": max_v,
            "max_w": max_w,
            "epr": epr,
            "speed_mbps": speed_mbps,
            "link_tier": PowerMath.linkTier(speed_mbps),
            "power_tier": PowerMath.powerTier(max_w),
        }

    @classmethod
    def parsePdoWord(cls, raw_pdo: Any) -> Dict[str, Any]:
        """Decode 32-bit USB-PD Fixed/EPR PDO or APDO into V, A, and W."""
        word = cls._parseWord(raw_pdo)
        if word is None:
            return {}
        pdo_type = (word >> 30) & 0x3
        if pdo_type == 0:
            volts = round(((word >> 10) & 0x3FF) * 0.05, 4)
            amps = round((word & 0x3FF) * 0.01, 4)
            if volts <= 0.0 or amps <= 0.0:
                return {}
            watts = PowerMath.dcWatts(volts, amps)
            return {
                "kind": "fixed",
                "voltage_v": volts,
                "current_a": amps,
                "watts": watts,
                "epr": volts > 20.5,
                "raw": f"0x{word:08x}",
            }
        if pdo_type == 3:
            sub = (word >> 28) & 0x3
            if sub == 0:
                max_v = round(((word >> 17) & 0xFF) * 0.1, 4)
                max_a = round((word & 0x7F) * 0.05, 4)
                if max_v <= 0.0 or max_a <= 0.0:
                    return {}
                return {
                    "kind": "pps",
                    "voltage_v": max_v,
                    "current_a": max_a,
                    "watts": PowerMath.dcWatts(max_v, max_a),
                    "epr": False,
                    "raw": f"0x{word:08x}",
                }
            if sub == 1:
                max_v = round(((word >> 17) & 0x1FF) * 0.1, 4)
                pdp_w = round(float(word & 0xFF), 4)
                if max_v <= 0.0 or pdp_w <= 0.0:
                    return {}
                return {
                    "kind": "epr_avs",
                    "voltage_v": max_v,
                    "current_a": round(pdp_w / max_v, 4),
                    "watts": pdp_w,
                    "epr": True,
                    "raw": f"0x{word:08x}",
                }
        return {}

    @classmethod
    def parsePortState(cls, raw_text: str) -> Dict[str, Any]:
        """Parse nested Adapter, CableCharacteristics, and PortCapabilities."""
        props = cls._parseKvBlock(raw_text)
        block_names = (
            "AdapterDetails",
            "AppleRawAdapterDetails",
            "CableCharacteristics",
            "PortCapabilities",
        )
        blocks: Dict[str, Dict[str, Any]] = {}
        for name in block_names:
            merged: Dict[str, Any] = {}
            for body in cls._extractBlocks(raw_text, name):
                merged.update(cls._parseKvBlock(body))
            blocks[name] = merged
        sources = (
            blocks["AdapterDetails"],
            blocks["AppleRawAdapterDetails"],
            blocks["PortCapabilities"],
            blocks["CableCharacteristics"],
            props,
        )
        vdo_raw = cls._firstKey(
            (blocks["CableCharacteristics"], blocks["PortCapabilities"], props),
            cls._VDO_KEYS,
        )
        pdo_raw = cls._firstKey(sources, cls._PDO_KEYS)
        return {
            "props": props,
            "adapter": blocks["AdapterDetails"],
            "raw_adapter": blocks["AppleRawAdapterDetails"],
            "cable": blocks["CableCharacteristics"],
            "port_caps": blocks["PortCapabilities"],
            "vdo": cls.parseCableVdo(vdo_raw),
            "pdo": cls.parsePdoWord(pdo_raw),
        }

    @classmethod
    def _resolveCurrent(
        cls,
        state: Dict[str, Any],
        connected: bool,
        volts: Optional[float],
        watts: Optional[float],
    ) -> tuple[Optional[float], str]:
        """Resolve current Amps from adapter, port state, PDO, or W/V."""
        named = (
            ("adapter", state["adapter"]),
            ("raw_adapter", state["raw_adapter"]),
            ("port_state", state["port_caps"]),
            ("port_state", state["props"]),
        )
        for src_name, bag in named:
            for key in cls._CURR_KEYS:
                amps = cls._scaleAmps(bag.get(key))
                if amps is not None:
                    return amps, src_name
        pdo = state["pdo"]
        if pdo.get("current_a") is not None:
            return float(pdo["current_a"]), "pdo_word"
        if connected:
            inst = state["props"].get("InstantAmperage")
            if isinstance(inst, int) and 0 < inst <= 20000:
                return cls._scaleAmps(inst), "instant_amperage"
        if watts is not None and volts is not None and volts > 0.0:
            return round(watts / volts, 4), "derived"
        return None, ""

    @classmethod
    def _mergeEmarker(cls, state: Dict[str, Any]) -> Dict[str, Any]:
        """Combine flat ioreg, CableCharacteristics, and VDO E-Marker data."""
        bags = (state["cable"], state["port_caps"], state["props"])
        vdo = state["vdo"]
        em_v = cls._scaleVolts(
            cls._firstKey(bags, ("CableMaxVoltage", "CableVoltage"))
        )
        em_a = cls._scaleAmps(
            cls._firstKey(bags, ("CableMaxCurrent", "CableCurrent"))
        )
        em_w = cls._scaleWatts(
            cls._firstKey(bags, ("CableMaxPower", "MaxCablePower"))
        )
        if vdo:
            if vdo.get("max_v") is not None:
                em_v = max(em_v or 0.0, float(vdo["max_v"]))
            if vdo.get("max_a") is not None:
                em_a = max(em_a or 0.0, float(vdo["max_a"]))
            if vdo.get("max_w") is not None:
                em_w = max(em_w or 0.0, float(vdo["max_w"]))
        if em_w is None and em_v is not None and em_a is not None:
            em_w = PowerMath.dcWatts(em_v, em_a)
        elif em_w is None and em_a is not None:
            em_w = 100.0 if em_a >= 5.0 else (60.0 if em_a >= 3.0 else None)
        epr_flag = bool(
            cls._firstKey(
                bags, ("EPRSupported", "EPRModeCapable", "CableEPRCapable")
            )
            or vdo.get("epr")
            or (em_w is not None and em_w >= 140.0)
            or (em_v is not None and em_v > 20.5)
        )
        if epr_flag and em_w is None:
            em_v = em_v or 48.0
            em_a = em_a or 5.0
            em_w = PowerMath.dcWatts(em_v, em_a)
        present = any(x is not None for x in (em_w, em_v, em_a)) or epr_flag
        out: Dict[str, Any] = {
            "present": present,
            "max_w": em_w,
            "max_v": em_v,
            "max_a": em_a,
            "epr": epr_flag,
            "power_tier": PowerMath.powerTier(em_w),
        }
        if vdo:
            out["vdo"] = vdo["raw"]
            if vdo.get("speed_mbps") is not None:
                out["cable_speed_mbps"] = vdo["speed_mbps"]
                out["cable_link_tier"] = vdo["link_tier"]
        return out

    @classmethod
    def parseIoregPd(cls, raw_text: str) -> Dict[str, Any]:
        """Parse AppleSmartBattery, IOPort, TransportState, and AppleTypeC."""
        state = cls.parsePortState(raw_text)
        props = state["props"]
        ad_bags = (state["adapter"], state["raw_adapter"], state["port_caps"])
        pdo = state["pdo"]
        volts = cls._scaleVolts(cls._firstKey(ad_bags, cls._VOLT_KEYS))
        if volts is None and pdo.get("voltage_v") is not None:
            volts = float(pdo["voltage_v"])
        watts = cls._scaleWatts(cls._firstKey(ad_bags, ("Watts", "Power")))
        if watts is None and pdo.get("watts") is not None:
            watts = float(pdo["watts"])
        connected = bool(
            props.get(
                "ExternalConnected",
                watts is not None or volts is not None,
            )
        )
        amps, pdo_src = cls._resolveCurrent(state, connected, volts, watts)
        if watts is None and volts is not None and amps is not None:
            watts = PowerMath.dcWatts(volts, amps)
        desc = str(
            cls._firstKey(ad_bags, ("Description", "Name")) or ""
        )
        mfr = str(cls._firstKey(ad_bags, ("Manufacturer",)) or "")
        return {
            "pd": {
                "connected": connected,
                "charging": bool(props.get("IsCharging", False)),
                "watts": watts,
                "voltage_v": volts,
                "current_a": amps,
                "pdo_source": pdo_src,
                "adapter_desc": desc,
                "manufacturer": mfr,
            },
            "emarker": cls._mergeEmarker(state),
        }

    @classmethod
    def parseSpPower(cls, raw_json: str) -> Dict[str, Any]:
        """Parse system_profiler SPPowerDataType JSON for AC charger fields."""
        if not raw_json.strip():
            return {}
        try:
            doc = json.loads(raw_json)
        except json.JSONDecodeError:
            return {}
        items = doc.get("SPPowerDataType") or []
        for entry in items:
            if not isinstance(entry, dict):
                continue
            if (
                "sppower_ac_charger_wattage" in entry
                or entry.get("_name") == "sppower_ac_charger_information"
            ):
                raw_w = entry.get("sppower_ac_charger_wattage")
                watts = float(raw_w) if raw_w is not None else None
                conn_raw = str(
                    entry.get("sppower_battery_charger_connected", "")
                ).upper()
                return {
                    "connected": conn_raw in ("TRUE", "YES", "1"),
                    "watts": watts,
                    "adapter_desc": str(
                        entry.get("sppower_ac_charger_name") or ""
                    ),
                    "manufacturer": str(
                        entry.get("sppower_ac_charger_manufacturer") or ""
                    ),
                }
        return {}

    @classmethod
    def parseSpeedMbps(cls, raw_speed: Any) -> Optional[float]:
        """Convert system_profiler link speed strings into float Mbps."""
        if raw_speed is None:
            return None
        if isinstance(raw_speed, (int, float)):
            return round(float(raw_speed), 2) if raw_speed > 0 else None
        match = cls._SPEED_RE.search(str(raw_speed))
        if not match:
            return None
        val = float(match.group(1))
        unit = match.group(2).lower()
        if unit.startswith("gb"):
            return round(val * 1000.0, 2)
        if unit.startswith("mb"):
            return round(val, 2)
        return round(val / 1000.0, 4)

    @classmethod
    def parseSpUsb(cls, raw_json: str) -> List[Dict[str, Any]]:
        """Walk system_profiler SPUSBDataType JSON and extract device speeds."""
        if not raw_json.strip():
            return []
        try:
            doc = json.loads(raw_json)
        except json.JSONDecodeError:
            return []
        devices: List[Dict[str, Any]] = []
        stack = list(reversed(doc.get("SPUSBDataType") or []))
        while stack:
            node = stack.pop()
            if not isinstance(node, dict):
                continue
            children = node.get("_items") or []
            for child in reversed(children):
                stack.append(child)
            speed_raw = node.get("device_speed") or node.get("speed")
            mbps = cls.parseSpeedMbps(speed_raw)
            if mbps is None and not node.get("product_id"):
                continue
            devices.append(
                {
                    "name": str(node.get("_name") or ""),
                    "vendor": str(node.get("manufacturer") or ""),
                    "vendor_id": str(node.get("vendor_id") or ""),
                    "product_id": str(node.get("product_id") or ""),
                    "speed_raw": str(speed_raw or ""),
                    "speed_mbps": mbps,
                    "link_tier": PowerMath.linkTier(mbps),
                }
            )
        return devices

    def probe(self, device_match: str = "") -> Dict[str, Any]:
        """Collect macOS USB-PD/E-Marker or Linux USB link-speed telemetry."""
        if self.platform_name.startswith("linux"):
            res = self._linux_probe.probe(device_match=device_match)
            res["platform"] = self.platform_name
            return res
        if not self.platform_name.startswith("darwin"):
            return {
                "supported": False,
                "platform": self.platform_name,
                "pd": {},
                "emarker": {"present": False, "power_tier": "unknown"},
                "devices": [],
                "max_speed_mbps": None,
                "link_tier": "none",
                "power_tier": "unknown",
                "warnings": ["unsupported_platform"],
            }
        io_chunks = [
            self._exec(["ioreg", "-rw0", "-c", cls_name])
            for cls_name in (
                "AppleSmartBattery",
                "IOPort",
                "IOPortTransportState",
                "AppleTypeC",
            )
        ]
        sp_pwr = self._exec(["system_profiler", "SPPowerDataType", "-json"])
        sp_usb = self._exec(["system_profiler", "SPUSBDataType", "-json"])

        parsed_io = self.parseIoregPd("\n".join(io_chunks))
        pd = dict(parsed_io["pd"])
        sp_pd = self.parseSpPower(sp_pwr)
        for key in ("watts", "adapter_desc", "manufacturer"):
            if not pd.get(key) and sp_pd.get(key):
                pd[key] = sp_pd[key]
        if not pd.get("connected") and sp_pd.get("connected"):
            pd["connected"] = True
        if (
            pd.get("current_a") is None
            and pd.get("watts") is not None
            and pd.get("voltage_v")
        ):
            pd["current_a"] = round(
                float(pd["watts"]) / float(pd["voltage_v"]), 4
            )
            pd["pdo_source"] = "derived"

        devices = self.parseSpUsb(sp_usb)
        needle = str(device_match or "").strip().lower()
        if needle:
            devices = [
                d
                for d in devices
                if needle in d["name"].lower() or needle in d["vendor"].lower()
            ]
        speeds = [
            float(d["speed_mbps"])
            for d in devices
            if d.get("speed_mbps") is not None
        ]
        max_mbps = max(speeds) if speeds else None
        return {
            "supported": True,
            "platform": self.platform_name,
            "pd": pd,
            "emarker": parsed_io["emarker"],
            "devices": devices,
            "max_speed_mbps": max_mbps,
            "link_tier": PowerMath.linkTier(max_mbps),
            "power_tier": PowerMath.powerTier(pd.get("watts")),
            "warnings": [],
        }
