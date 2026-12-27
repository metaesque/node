"""Linux sysfs and lsusb USB link-speed inspector for downgraded SSD cables."""

from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .PowerMath import PowerMath


class LinuxUsbProbe:
    """Inspects Linux USB link speeds via sysfs and lsusb to flag slow cables."""

    DEFAULT_SYSFS = Path("/sys/bus/usb/devices")
    _LSUSB_BUS_RE = re.compile(r"/:\s+Bus\s+(\d+)\.")
    _LSUSB_DEV_RE = re.compile(
        r"Port\s+(\d+):\s+Dev\s+(\d+),"
        r"(?:\s+If\s+(\d+),)?"
        r"\s+Class=([^,]+),\s+Driver=([^,]*),\s+([0-9.]+[GMK]?)",
        re.IGNORECASE,
    )
    _SPEED_NUM_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([gmk])?", re.IGNORECASE)
    _STORAGE_HINTS = (
        "ssd",
        "nvme",
        "t7",
        "t9",
        "t5",
        "shield",
        "enclosure",
        "sandisk",
        "crucial",
        "sabrent",
        "owc",
        "samsung",
        "pssd",
        "storage",
        "disk",
        "drive",
    )

    def __init__(
        self,
        sysfs_root: Optional[str | Path] = None,
        run_cmd: Optional[Callable[..., Any]] = None,
    ) -> None:
        """Bind injectable sysfs root directory and subprocess execution seam."""
        self.sysfs_root = (
            Path(sysfs_root) if sysfs_root is not None else self.DEFAULT_SYSFS
        )
        self._run_cmd = run_cmd if callable(run_cmd) else subprocess.run

    def _exec(self, argv: Sequence[str], timeout: float = 5.0) -> str:
        """Execute one read-only Linux probe command and return stdout text."""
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

    @staticmethod
    def _readText(path: Path) -> str:
        """Read a single-line sysfs attribute file safely, or return empty."""
        try:
            return path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return ""

    @classmethod
    def _parseSpeedVal(cls, raw: Any) -> Optional[float]:
        """Convert sysfs numeric Mbps or lsusb 480M/5000M/10G tokens to Mbps."""
        if raw is None:
            return None
        if isinstance(raw, (int, float)):
            return round(float(raw), 2) if raw > 0 else None
        match = cls._SPEED_NUM_RE.match(str(raw))
        if not match:
            return None
        val = float(match.group(1))
        unit = (match.group(2) or "m").lower()
        if val <= 0.0:
            return None
        if unit == "g":
            return round(val * 1000.0, 2)
        if unit == "k":
            return round(val / 1000.0, 4)
        return round(val, 2)

    @staticmethod
    def _parseFloat(raw: str) -> Optional[float]:
        """Parse an optional float string such as USB version 3.20."""
        try:
            return float(raw.strip())
        except (ValueError, AttributeError):
            return None

    @staticmethod
    def _parseInt(raw: str) -> Optional[int]:
        """Parse an optional integer string such as busnum or tx_lanes."""
        try:
            return int(raw.strip())
        except (ValueError, AttributeError):
            return None

    @classmethod
    def _hasStorageHint(cls, name: str, vendor: str) -> bool:
        """Return True when product or vendor strings suggest external storage."""
        hay = f"{name} {vendor}".lower()
        return any(tok in hay for tok in cls._STORAGE_HINTS)

    @classmethod
    def _readInterfaces(
        cls, root: Path, dev_name: str
    ) -> Tuple[bool, str, str]:
        """Inspect sysfs interface siblings for Mass Storage class 08 and UAS."""
        is_storage = False
        protocol = ""
        driver = ""
        prefix = f"{dev_name}:"
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name)
        except OSError:
            return False, "", ""
        for entry in entries:
            if not entry.name.startswith(prefix) or not entry.is_dir():
                continue
            iface_cls = cls._readText(entry / "bInterfaceClass").lower()
            iface_proto = cls._readText(entry / "bInterfaceProtocol").lower()
            drv_link = entry / "driver"
            drv_name = ""
            if drv_link.exists():
                try:
                    drv_name = drv_link.resolve().name.lower()
                except OSError:
                    drv_name = ""
            if drv_name in ("uas", "usb-storage") or iface_cls == "08":
                is_storage = True
                if drv_name:
                    driver = drv_name
                if iface_proto == "62" or drv_name == "uas":
                    protocol = "uas"
                elif iface_proto == "50" or drv_name == "usb-storage":
                    protocol = protocol or "bot"
        return is_storage, protocol, driver

    def scanSysfs(self) -> List[Dict[str, Any]]:
        """Scan /sys/bus/usb/devices for attached devices and link speeds."""
        if not self.sysfs_root.is_dir():
            return []
        try:
            entries = sorted(self.sysfs_root.iterdir(), key=lambda p: p.name)
        except OSError:
            return []
        devices: List[Dict[str, Any]] = []
        for entry in entries:
            name = entry.name
            if ":" in name or name.startswith("usb") or not entry.is_dir():
                continue
            speed_raw = self._readText(entry / "speed")
            mbps = self._parseSpeedVal(speed_raw)
            vid = self._readText(entry / "idVendor")
            pid = self._readText(entry / "idProduct")
            if mbps is None and not pid:
                continue
            prod = self._readText(entry / "product")
            mfr = self._readText(entry / "manufacturer")
            ver_raw = self._readText(entry / "version")
            is_stor, proto, drv = self._readInterfaces(self.sysfs_root, name)
            if not is_stor:
                is_stor = self._hasStorageHint(prod, mfr)
            devices.append(
                {
                    "bus_path": name,
                    "busnum": self._parseInt(self._readText(entry / "busnum")),
                    "devnum": self._parseInt(self._readText(entry / "devnum")),
                    "name": prod or name,
                    "vendor": mfr,
                    "vendor_id": f"0x{vid}" if vid else "",
                    "product_id": f"0x{pid}" if pid else "",
                    "usb_version": self._parseFloat(ver_raw),
                    "speed_raw": f"{speed_raw}M" if speed_raw else "",
                    "speed_mbps": mbps,
                    "link_tier": PowerMath.linkTier(mbps),
                    "tx_lanes": self._parseInt(self._readText(entry / "tx_lanes")),
                    "rx_lanes": self._parseInt(self._readText(entry / "rx_lanes")),
                    "max_power": self._readText(entry / "bMaxPower"),
                    "driver": drv,
                    "protocol": proto,
                    "is_storage": is_stor,
                }
            )
        return devices

    @classmethod
    def parseLsusb(cls, raw_text: str) -> List[Dict[str, Any]]:
        """Parse lsusb -t tree output into device speed and driver records."""
        devices: List[Dict[str, Any]] = []
        busnum: Optional[int] = None
        for line in (raw_text or "").splitlines():
            m_bus = cls._LSUSB_BUS_RE.search(line)
            if m_bus:
                busnum = int(m_bus.group(1))
            m_dev = cls._LSUSB_DEV_RE.search(line)
            if not m_dev:
                continue
            usb_cls = m_dev.group(4).strip()
            if usb_cls.lower() == "root_hub":
                continue
            port = int(m_dev.group(1))
            devnum = int(m_dev.group(2))
            drv = m_dev.group(5).strip().lower()
            spd_raw = m_dev.group(6).strip()
            mbps = cls._parseSpeedVal(spd_raw)
            is_stor = usb_cls.lower() == "mass storage" or drv in (
                "uas",
                "usb-storage",
            )
            proto = "uas" if drv == "uas" else ("bot" if drv == "usb-storage" else "")
            label = f"Bus{busnum or 0}-Port{port} ({usb_cls})"
            devices.append(
                {
                    "bus_path": f"{busnum or 0}-{port}",
                    "busnum": busnum,
                    "devnum": devnum,
                    "name": label,
                    "vendor": "",
                    "vendor_id": "",
                    "product_id": "",
                    "usb_version": None,
                    "speed_raw": spd_raw,
                    "speed_mbps": mbps,
                    "link_tier": PowerMath.linkTier(mbps),
                    "tx_lanes": None,
                    "rx_lanes": None,
                    "max_power": "",
                    "driver": drv,
                    "protocol": proto,
                    "is_storage": is_stor,
                }
            )
        return devices

    @staticmethod
    def _mergeDevices(
        sysfs_devs: List[Dict[str, Any]], lsusb_devs: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Enrich sysfs entries with lsusb drivers or fall back to lsusb list."""
        if not sysfs_devs:
            return lsusb_devs
        by_key = {
            (d.get("busnum"), d.get("devnum")): d
            for d in lsusb_devs
            if d.get("busnum") is not None and d.get("devnum") is not None
        }
        merged: List[Dict[str, Any]] = []
        for dev in sysfs_devs:
            item = dict(dev)
            extra = by_key.get((item.get("busnum"), item.get("devnum")))
            if extra:
                if not item.get("driver") and extra.get("driver"):
                    item["driver"] = extra["driver"]
                if not item.get("protocol") and extra.get("protocol"):
                    item["protocol"] = extra["protocol"]
                if extra.get("is_storage"):
                    item["is_storage"] = True
                if item.get("speed_mbps") is None and extra.get("speed_mbps"):
                    item["speed_mbps"] = extra["speed_mbps"]
                    item["link_tier"] = extra["link_tier"]
            merged.append(item)
        return merged

    @classmethod
    def detectDowngrades(
        cls, devices: Sequence[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], List[str]]:
        """Flag storage/SSD devices running on USB2 or degraded 5G links."""
        out: List[Dict[str, Any]] = []
        warnings: List[str] = []
        for raw_dev in devices:
            dev = dict(raw_dev)
            mbps = dev.get("speed_mbps")
            ver = dev.get("usb_version")
            is_stor = bool(dev.get("is_storage")) or cls._hasStorageHint(
                str(dev.get("name") or ""), str(dev.get("vendor") or "")
            )
            reason = ""
            if is_stor and mbps is not None:
                if float(mbps) <= 480.0:
                    reason = "downgraded_ssd_usb2"
                elif float(mbps) <= 5000.0 and ver is not None and ver >= 3.1:
                    reason = "downgraded_ssd_cable"
            dev["downgraded"] = bool(reason)
            dev["downgrade_reason"] = reason
            if reason and reason not in warnings:
                warnings.append(reason)
            out.append(dev)
        return out, warnings

    def probe(self, device_match: str = "") -> Dict[str, Any]:
        """Collect Linux USB link speeds and flag downgraded SSD cables."""
        sysfs_devs = self.scanSysfs()
        lsusb_raw = self._exec(["lsusb", "-t"])
        lsusb_devs = self.parseLsusb(lsusb_raw)
        devices = self._mergeDevices(sysfs_devs, lsusb_devs)
        needle = str(device_match or "").strip().lower()
        if needle:
            devices = [
                d
                for d in devices
                if needle in str(d.get("name") or "").lower()
                or needle in str(d.get("vendor") or "").lower()
                or needle in str(d.get("driver") or "").lower()
            ]
        flagged, warnings = self.detectDowngrades(devices)
        speeds = [
            float(d["speed_mbps"])
            for d in flagged
            if d.get("speed_mbps") is not None
        ]
        max_mbps = max(speeds) if speeds else None
        return {
            "supported": True,
            "platform": sys.platform if sys.platform.startswith("linux") else "linux",
            "pd": {},
            "emarker": {"present": False, "power_tier": "unknown"},
            "devices": flagged,
            "max_speed_mbps": max_mbps,
            "link_tier": PowerMath.linkTier(max_mbps),
            "power_tier": "unknown",
            "warnings": warnings,
        }
