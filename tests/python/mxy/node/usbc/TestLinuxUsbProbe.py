#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.LinuxUsbProbe."""

import importlib
from pathlib import Path
import sys
import tempfile
import types
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECTS_ROOT = PROJECT_ROOT.parent
for _cand in (
    PROJECT_ROOT / "lib" / "python",
    PROJECTS_ROOT / "core" / "lib" / "python",
):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from mxy.node import usbc  # noqa: E402  # LinuxUsbProbe


class TestLinuxUsbProbe(unittest.TestCase):
    """Verify Linux sysfs scanning, lsusb parsing, and SSD downgrade alerts."""

    @staticmethod
    def _writeDev(
        root: Path,
        dev_name: str,
        attrs: dict,
        iface_class: str = "",
        iface_proto: str = "",
    ) -> None:
        """Create a synthetic /sys/bus/usb/devices node and optional iface."""
        dev_dir = root / dev_name
        dev_dir.mkdir(parents=True, exist_ok=True)
        for key, val in attrs.items():
            (dev_dir / key).write_text(str(val) + "\n", encoding="utf-8")
        if iface_class:
            if_dir = root / f"{dev_name}:1.0"
            if_dir.mkdir(parents=True, exist_ok=True)
            (if_dir / "bInterfaceClass").write_text(
                iface_class + "\n", encoding="utf-8"
            )
            if iface_proto:
                (if_dir / "bInterfaceProtocol").write_text(
                    iface_proto + "\n", encoding="utf-8"
                )

    def test_scanSysfs(self) -> None:
        """Read attached USB devices, skipping root hubs and interface dirs."""
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = (Path(tmp).resolve() / "usb_devices").resolve()
            sysfs.mkdir()
            self._writeDev(
                sysfs, "usb2", {"speed": "10000", "product": "xHCI Root Hub"}
            )
            self._writeDev(
                sysfs,
                "2-1",
                {
                    "busnum": "2",
                    "devnum": "4",
                    "speed": "10000",
                    "version": " 3.20",
                    "idVendor": "04e8",
                    "idProduct": "4001",
                    "manufacturer": "Samsung",
                    "product": "PSSD T7 Shield",
                    "tx_lanes": "1",
                    "rx_lanes": "1",
                },
                iface_class="08",
                iface_proto="62",
            )
            probe = usbc.LinuxUsbProbe(sysfs_root=sysfs)
            devs = probe.scanSysfs()
            self.assertEqual(len(devs), 1)
            self.assertEqual(devs[0]["name"], "PSSD T7 Shield")
            self.assertEqual(devs[0]["speed_mbps"], 10000.0)
            self.assertEqual(devs[0]["link_tier"], "USB3-10G")
            self.assertEqual(devs[0]["protocol"], "uas")
            self.assertTrue(devs[0]["is_storage"])

    def test_parseLsusb(self) -> None:
        """Parse lsusb -t topology lines and classify storage drivers."""
        raw = (
            "/:  Bus 02.Port 1: Dev 1, Class=root_hub, Driver=xhci_hcd/4p, 10000M\n"
            "    |__ Port 2: Dev 5, If 0, Class=Mass Storage, Driver=uas, 10000M\n"
            "/:  Bus 01.Port 1: Dev 1, Class=root_hub, Driver=xhci_hcd/6p, 480M\n"
            "    |__ Port 3: Dev 7, If 0, Class=Mass Storage, Driver=usb-storage, 480M\n"
        )
        devs = usbc.LinuxUsbProbe.parseLsusb(raw)
        self.assertEqual(len(devs), 2)
        self.assertEqual(devs[0]["speed_mbps"], 10000.0)
        self.assertEqual(devs[0]["driver"], "uas")
        self.assertTrue(devs[0]["is_storage"])
        self.assertEqual(devs[1]["speed_mbps"], 480.0)
        self.assertEqual(devs[1]["driver"], "usb-storage")

    def test_detectDowngrades(self) -> None:
        """Flag USB2-fallback SSDs and 5G-degraded USB 3.2 SSD cables."""
        sample = [
            {
                "name": "PSSD T9",
                "vendor": "Samsung",
                "speed_mbps": 480.0,
                "usb_version": 2.1,
                "is_storage": True,
            },
            {
                "name": "OWC NVMe",
                "vendor": "OWC",
                "speed_mbps": 5000.0,
                "usb_version": 3.2,
                "is_storage": True,
            },
            {
                "name": "USB Keyboard",
                "vendor": "Logitech",
                "speed_mbps": 12.0,
                "usb_version": 2.0,
                "is_storage": False,
            },
        ]
        flagged, warns = usbc.LinuxUsbProbe.detectDowngrades(sample)
        self.assertTrue(flagged[0]["downgraded"])
        self.assertEqual(flagged[0]["downgrade_reason"], "downgraded_ssd_usb2")
        self.assertTrue(flagged[1]["downgraded"])
        self.assertEqual(flagged[1]["downgrade_reason"], "downgraded_ssd_cable")
        self.assertFalse(flagged[2]["downgraded"])
        self.assertEqual(warns, ["downgraded_ssd_usb2", "downgraded_ssd_cable"])

    def test_probe(self) -> None:
        """Combine sysfs and lsusb data and emit downgraded SSD warnings."""
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = (Path(tmp).resolve() / "usb_devices").resolve()
            sysfs.mkdir()
            self._writeDev(
                sysfs,
                "1-2",
                {
                    "busnum": "1",
                    "devnum": "6",
                    "speed": "480",
                    "version": " 2.10",
                    "idVendor": "04e8",
                    "idProduct": "4002",
                    "manufacturer": "Samsung",
                    "product": "PSSD T9",
                },
                iface_class="08",
            )

            def fake_cmd(_argv, **_kwargs):
                return types.SimpleNamespace(
                    returncode=0,
                    stdout=(
                        "/:  Bus 01.Port 1: Dev 1, Class=root_hub, "
                        "Driver=xhci_hcd/4p, 480M\n"
                        "    |__ Port 2: Dev 6, If 0, Class=Mass Storage, "
                        "Driver=usb-storage, 480M\n"
                    ),
                )

            probe = usbc.LinuxUsbProbe(sysfs_root=sysfs, run_cmd=fake_cmd)
            res = probe.probe(device_match="t9")
            self.assertTrue(res["supported"])
            self.assertEqual(res["link_tier"], "USB2-480M")
            self.assertEqual(res["devices"][0]["driver"], "usb-storage")
            self.assertTrue(res["devices"][0]["downgraded"])
            self.assertIn("downgraded_ssd_usb2", res["warnings"])

    def test_probe_fallback(self) -> None:
        """Fall back to lsusb -t when sysfs_root is absent."""
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp).resolve() / "no_sysfs"

            def fake_cmd(_argv, **_kwargs):
                return types.SimpleNamespace(
                    returncode=0,
                    stdout=(
                        "/:  Bus 02.Port 1: Dev 1, Class=root_hub, "
                        "Driver=xhci_hcd/4p, 20000M\n"
                        "    |__ Port 1: Dev 3, If 0, Class=Mass Storage, "
                        "Driver=uas, 20000M\n"
                    ),
                )

            probe = usbc.LinuxUsbProbe(sysfs_root=missing, run_cmd=fake_cmd)
            res = probe.probe()
            self.assertTrue(res["supported"])
            self.assertEqual(res["max_speed_mbps"], 20000.0)
            self.assertEqual(res["link_tier"], "USB3-20G")
            self.assertEqual(res["warnings"], [])

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps LinuxUsbProbe class cleanly."""
        importlib.import_module("mxy.node.usbc.LinuxUsbProbe")
        self.assertTrue(isinstance(usbc.LinuxUsbProbe, type))


if __name__ == "__main__":
    unittest.main()
