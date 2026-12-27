#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.MacPdProbe."""

import importlib
import json
from pathlib import Path
import sys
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

from mxy.node import usbc  # noqa: E402  # MacPdProbe


class TestMacPdProbe(unittest.TestCase):
    """Verify macOS USB-PD, EPR VDO, PDO, link-speed parsing, and fallback."""

    def test_parseCableVdo(self) -> None:
        """Decode 32-bit SPR 3A/5A and 240W EPR Cable VDO bitfields."""
        epr_vdo = usbc.MacPdProbe.parseCableVdo("0x00020043")
        self.assertTrue(epr_vdo["epr"])
        self.assertEqual(epr_vdo["max_v"], 48.0)
        self.assertEqual(epr_vdo["max_a"], 5.0)
        self.assertEqual(epr_vdo["max_w"], 240.0)
        self.assertEqual(epr_vdo["power_tier"], "240W-EPR")
        self.assertEqual(epr_vdo["speed_mbps"], 40000.0)
        self.assertEqual(epr_vdo["link_tier"], "USB4-40G")

        spr_vdo = usbc.MacPdProbe.parseCableVdo((1 << 5) | 2)
        self.assertFalse(spr_vdo["epr"])
        self.assertEqual(spr_vdo["max_a"], 3.0)
        self.assertEqual(spr_vdo["max_w"], 60.0)
        self.assertEqual(spr_vdo["link_tier"], "USB3-10G")
        self.assertEqual(usbc.MacPdProbe.parseCableVdo("bad"), {})

    def test_parsePdoWord(self) -> None:
        """Decode 32-bit Fixed SPR, 48V EPR, and PPS APDO words."""
        fixed_100 = usbc.MacPdProbe.parsePdoWord((400 << 10) | 500)
        self.assertEqual(fixed_100["kind"], "fixed")
        self.assertEqual(fixed_100["voltage_v"], 20.0)
        self.assertEqual(fixed_100["current_a"], 5.0)
        self.assertEqual(fixed_100["watts"], 100.0)
        self.assertFalse(fixed_100["epr"])

        epr_240 = usbc.MacPdProbe.parsePdoWord(hex((960 << 10) | 500))
        self.assertTrue(epr_240["epr"])
        self.assertEqual(epr_240["voltage_v"], 48.0)
        self.assertEqual(epr_240["watts"], 240.0)

        pps = usbc.MacPdProbe.parsePdoWord((3 << 30) | (210 << 17) | 100)
        self.assertEqual(pps["kind"], "pps")
        self.assertEqual(pps["voltage_v"], 21.0)
        self.assertEqual(pps["current_a"], 5.0)
        self.assertEqual(usbc.MacPdProbe.parsePdoWord(0), {})

    def test_parsePortState(self) -> None:
        """Extract nested AppleRawAdapterDetails, CableCharacteristics, VDO."""
        raw = (
            '"AppleRawAdapterDetails" = ({"Watts"=67,'
            '"AdapterVoltage"=20000,"Current"=3350,"Name"="Anker 67W"})\n'
            '"CableCharacteristics" = {"CableVDO"=0x00020040}\n'
            '"PortCapabilities" = {"ActivePDO"=0x0008c1f4}\n'
        )
        st = usbc.MacPdProbe.parsePortState(raw)
        self.assertEqual(st["raw_adapter"]["Watts"], 67)
        self.assertEqual(st["raw_adapter"]["Current"], 3350)
        self.assertTrue(st["vdo"]["epr"])
        self.assertEqual(st["vdo"]["max_w"], 240.0)
        self.assertEqual(st["pdo"]["voltage_v"], 28.0)
        self.assertEqual(st["pdo"]["current_a"], 5.0)

    def test_parseIoregPd(self) -> None:
        """Extract negotiated PD watts, volts, amps, and 100W E-Marker."""
        raw = (
            '"ExternalConnected" = Yes\n'
            '"IsCharging" = Yes\n'
            '"AdapterDetails" = {"Watts"=96,"AdapterVoltage"=20000,'
            '"Current"=4800,"Description"="pd charger","Manufacturer"="Apple"}\n'
            '"CableMaxVoltage" = 20000\n'
            '"CableMaxCurrent" = 5000\n'
        )
        res = usbc.MacPdProbe.parseIoregPd(raw)
        self.assertTrue(res["pd"]["connected"])
        self.assertEqual(res["pd"]["watts"], 96.0)
        self.assertEqual(res["pd"]["voltage_v"], 20.0)
        self.assertEqual(res["pd"]["current_a"], 4.8)
        self.assertTrue(res["emarker"]["present"])
        self.assertEqual(res["emarker"]["max_w"], 100.0)
        self.assertEqual(res["emarker"]["power_tier"], "100W-5A")
        self.assertFalse(res["emarker"]["epr"])

    def test_parseIoregPd_epr(self) -> None:
        """Classify 48V 5A 240W Extended Power Range E-Marker cables."""
        raw = (
            '"CableMaxVoltage" = 48000\n'
            '"CableMaxCurrent" = 5000\n'
            '"EPRSupported" = Yes\n'
        )
        res = usbc.MacPdProbe.parseIoregPd(raw)
        self.assertTrue(res["emarker"]["epr"])
        self.assertEqual(res["emarker"]["max_w"], 240.0)
        self.assertEqual(res["emarker"]["power_tier"], "240W-EPR")

    def test_parseIoregPd_wall(self) -> None:
        """Resolve Amps via InstantAmperage or W/V and EPR VDO on wall AC."""
        raw_inst = (
            '"ExternalConnected" = Yes\n'
            '"InstantAmperage" = 3250\n'
            '"AppleRawAdapterDetails" = ({"AdapterVoltage"=20000,"Watts"=65})\n'
            '"CableCharacteristics" = {"CableVDO"=0x00020040}\n'
        )
        res = usbc.MacPdProbe.parseIoregPd(raw_inst)
        self.assertEqual(res["pd"]["voltage_v"], 20.0)
        self.assertEqual(res["pd"]["current_a"], 3.25)
        self.assertEqual(res["pd"]["pdo_source"], "instant_amperage")
        self.assertTrue(res["emarker"]["epr"])
        self.assertEqual(res["emarker"]["max_w"], 240.0)

        raw_derived = (
            '"ExternalConnected" = Yes\n'
            '"AdapterDetails" = {"AdapterVoltage"=20000,"Watts"=67}\n'
        )
        res2 = usbc.MacPdProbe.parseIoregPd(raw_derived)
        self.assertEqual(res2["pd"]["current_a"], 3.35)
        self.assertEqual(res2["pd"]["pdo_source"], "derived")

    def test_parseSpPower(self) -> None:
        """Parse SPPowerDataType JSON for charger wattage and connection."""
        payload = json.dumps(
            {
                "SPPowerDataType": [
                    {
                        "_name": "sppower_ac_charger_information",
                        "sppower_battery_charger_connected": "TRUE",
                        "sppower_ac_charger_wattage": 140,
                        "sppower_ac_charger_name": "140W USB-C Power Adapter",
                        "sppower_ac_charger_manufacturer": "Apple Inc.",
                    }
                ]
            }
        )
        res = usbc.MacPdProbe.parseSpPower(payload)
        self.assertTrue(res["connected"])
        self.assertEqual(res["watts"], 140.0)
        self.assertEqual(res["adapter_desc"], "140W USB-C Power Adapter")

    def test_parseSpeedMbps(self) -> None:
        """Normalize Gb/s, Mb/s, and kb/s speed strings into float Mbps."""
        fn = usbc.MacPdProbe.parseSpeedMbps
        self.assertEqual(fn("Up to 40 Gb/s"), 40000.0)
        self.assertEqual(fn("Up to 10 Gb/s"), 10000.0)
        self.assertEqual(fn("Up to 480 Mb/s"), 480.0)
        self.assertEqual(fn("12 Mb/s"), 12.0)
        self.assertIsNone(fn("unknown"))

    def test_parseSpUsb(self) -> None:
        """Walk nested SPUSBDataType _items trees and classify link tiers."""
        payload = json.dumps(
            {
                "SPUSBDataType": [
                    {
                        "_name": "USB31Bus",
                        "_items": [
                            {
                                "_name": "Samsung T7 Shield",
                                "manufacturer": "Samsung",
                                "vendor_id": "0x04e8",
                                "product_id": "0x4001",
                                "device_speed": "Up to 10 Gb/s",
                            },
                            {
                                "_name": "USB2 Hub",
                                "product_id": "0x0002",
                                "device_speed": "Up to 480 Mb/s",
                            },
                        ],
                    }
                ]
            }
        )
        devs = usbc.MacPdProbe.parseSpUsb(payload)
        self.assertEqual(len(devs), 2)
        self.assertEqual(devs[0]["speed_mbps"], 10000.0)
        self.assertEqual(devs[0]["link_tier"], "USB3-10G")
        self.assertEqual(devs[1]["link_tier"], "USB2-480M")

    def test_probe_darwin(self) -> None:
        """Merge ioreg and system_profiler outputs and filter by device_match."""
        def fake_cmd(argv, **_kwargs):
            cmd = " ".join(argv)
            if "AppleSmartBattery" in cmd:
                out = '"ExternalConnected" = Yes\n"AdapterDetails" = {"AdapterVoltage"=28000,"Current"=5000}\n'
            elif "IOPortTransportState" in cmd:
                out = '"CableCharacteristics" = {"CableVDO"=0x00020043}\n'
            elif "AppleTypeC" in cmd:
                out = '"PortCapabilities" = {"OperatingCurrent"=5000}\n'
            elif "IOPort" in cmd:
                out = '"CableMaxPower" = 140000\n"EPRSupported" = Yes\n'
            elif "SPPowerDataType" in cmd:
                out = json.dumps(
                    {
                        "SPPowerDataType": [
                            {
                                "_name": "sppower_ac_charger_information",
                                "sppower_ac_charger_wattage": 140,
                                "sppower_ac_charger_name": "GaN 140W",
                            }
                        ]
                    }
                )
            else:
                out = json.dumps(
                    {
                        "SPUSBDataType": [
                            {
                                "_name": "USB4Bus",
                                "_items": [
                                    {
                                        "_name": "NVMe Enclosure",
                                        "manufacturer": "OWC",
                                        "product_id": "0x1234",
                                        "device_speed": "Up to 40 Gb/s",
                                    }
                                ],
                            }
                        ]
                    }
                )
            return types.SimpleNamespace(returncode=0, stdout=out)

        probe = usbc.MacPdProbe(platform_name="darwin", run_cmd=fake_cmd)
        res = probe.probe(device_match="nvme")
        self.assertTrue(res["supported"])
        self.assertEqual(res["pd"]["watts"], 140.0)
        self.assertEqual(res["power_tier"], "140W-EPR")
        self.assertEqual(res["emarker"]["power_tier"], "240W-EPR")
        self.assertEqual(res["max_speed_mbps"], 40000.0)
        self.assertEqual(res["link_tier"], "USB4-40G")
        self.assertEqual(len(res["devices"]), 1)

    def test_probe_wall(self) -> None:
        """Resolve 240W EPR E-Marker and AppleTypeC Amps when link_tier=none."""
        seen = []

        def fake_cmd(argv, **_kwargs):
            cmd = " ".join(argv)
            seen.append(cmd)
            if "AppleSmartBattery" in cmd:
                out = '"ExternalConnected" = Yes\n"IsCharging" = Yes\n'
            elif "IOPortTransportState" in cmd:
                out = '"CableCharacteristics" = {"CableVDO"=0x00020043}\n'
            elif "AppleTypeC" in cmd:
                out = (
                    '"PortCapabilities" = {"OperatingVoltage"=20000,'
                    '"OperatingCurrent"=3350}\n'
                )
            elif "SPPowerDataType" in cmd:
                out = json.dumps(
                    {
                        "SPPowerDataType": [
                            {
                                "_name": "sppower_ac_charger_information",
                                "sppower_battery_charger_connected": "TRUE",
                                "sppower_ac_charger_wattage": 67,
                                "sppower_ac_charger_name": "Anker Prime 67W",
                            }
                        ]
                    }
                )
            elif "SPUSBDataType" in cmd:
                out = json.dumps({"SPUSBDataType": []})
            else:
                out = ""
            return types.SimpleNamespace(returncode=0, stdout=out)

        probe = usbc.MacPdProbe(platform_name="darwin", run_cmd=fake_cmd)
        res = probe.probe()
        self.assertTrue(any("IOPortTransportState" in c for c in seen))
        self.assertTrue(any("AppleTypeC" in c for c in seen))
        self.assertEqual(res["link_tier"], "none")
        self.assertEqual(res["pd"]["watts"], 67.0)
        self.assertEqual(res["pd"]["voltage_v"], 20.0)
        self.assertEqual(res["pd"]["current_a"], 3.35)
        self.assertTrue(res["emarker"]["present"])
        self.assertTrue(res["emarker"]["epr"])
        self.assertEqual(res["emarker"]["max_w"], 240.0)
        self.assertEqual(res["emarker"]["power_tier"], "240W-EPR")

    def test_probe_linux(self) -> None:
        """Delegate Linux hosts to LinuxUsbProbe with supported=True."""
        def fake_cmd(_argv, **_kwargs):
            return types.SimpleNamespace(
                returncode=0,
                stdout=(
                    "/:  Bus 01.Port 1: Dev 1, Class=root_hub, "
                    "Driver=xhci_hcd/4p, 480M\n"
                    "    |__ Port 2: Dev 4, If 0, Class=Mass Storage, "
                    "Driver=usb-storage, 480M\n"
                ),
            )

        linux_probe = usbc.LinuxUsbProbe(
            sysfs_root=Path("/nonexistent_sysfs_test"), run_cmd=fake_cmd
        )
        probe = usbc.MacPdProbe(platform_name="linux", linux_probe=linux_probe)
        res = probe.probe()
        self.assertTrue(res["supported"])
        self.assertEqual(res["platform"], "linux")
        self.assertEqual(res["link_tier"], "USB2-480M")
        self.assertIn("downgraded_ssd_usb2", res["warnings"])

    def test_probe_unknown(self) -> None:
        """Degrade cleanly with supported=False on unsupported platforms."""
        probe = usbc.MacPdProbe(platform_name="freebsd")
        res = probe.probe()
        self.assertFalse(res["supported"])
        self.assertEqual(res["link_tier"], "none")
        self.assertEqual(res["warnings"], ["unsupported_platform"])

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps MacPdProbe class cleanly."""
        importlib.import_module("mxy.node.usbc.MacPdProbe")
        self.assertTrue(isinstance(usbc.MacPdProbe, type))


if __name__ == "__main__":
    unittest.main()
