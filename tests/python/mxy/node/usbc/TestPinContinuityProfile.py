#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.PinContinuityProfile."""

from pathlib import Path
import sys
import unittest

_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_LIB_DIR = _PROJECT_ROOT / "lib" / "python"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

from mxy.node import usbc  # noqa: E402  # PinContinuityProfile


class TestPinContinuityProfile(unittest.TestCase):
    """Tests Treedix 24-LED continuity classification and SSD cross-checks."""

    def test_normalizePin_aliases(self) -> None:
        """Normalize silkscreen, physical, and differential pin aliases."""
        cls = usbc.PinContinuityProfile
        self.assertEqual(cls.normalizePin("a2"), "TX1P")
        self.assertEqual(cls.normalizePin("TX1+"), "TX1P")
        self.assertEqual(cls.normalizePin("sstx1-"), "TX1N")
        self.assertEqual(cls.normalizePin("D+"), "DP1")
        self.assertEqual(cls.normalizePin("B11"), "RX1P")
        with self.assertRaises(ValueError):
            cls.normalizePin("INVALID_PIN")

    def test_normalizePins_dedup(self) -> None:
        """Deduplicate and canonically order mixed alias pin lists."""
        cls = usbc.PinContinuityProfile
        out = cls.normalizePins(["D+", "A6", "tx1+", "A1", "GND1"])
        self.assertEqual(out, ["A1", "DP1", "TX1P"])

    def test_presetPins_valid(self) -> None:
        """Expand named Treedix presets and reject unknown preset names."""
        cls = usbc.PinContinuityProfile
        self.assertEqual(len(cls.presetPins("charge_only")), 9)
        self.assertEqual(len(cls.presetPins("usb2_480m")), 11)
        self.assertEqual(len(cls.presetPins("usb3_1lane")), 15)
        self.assertEqual(len(cls.presetPins("usb3_full")), 19)
        self.assertEqual(len(cls.presetPins("tb4_24pin")), 24)
        with self.assertRaises(ValueError):
            cls.presetPins("unknown_preset")

    def test_analyzeLanes_asymmetric(self) -> None:
        """Detect half-wired SuperSpeed differential pairs and lanes."""
        cls = usbc.PinContinuityProfile
        pins = list(cls.presetPins("usb3_1lane"))
        pins.remove("RX1N")
        info = cls.analyzeLanes(pins)
        self.assertTrue(info["power_ok"])
        self.assertTrue(info["usb2_ok"])
        self.assertEqual(info["ss_lanes"], 0)
        self.assertEqual(info["ss_pairs"]["rx1"], "broken")
        self.assertIn("rx1", info["ss_broken_wires"])

    def test_classify_classes(self) -> None:
        """Classify charge_only, usb2_480m, usb3_superspeed, and faults."""
        cls = usbc.PinContinuityProfile
        c1, f1 = cls.classify(cls.presetPins("charge_only"))
        self.assertEqual((c1, f1), (cls.CLASS_CHARGE_ONLY, []))

        c2, f2 = cls.classify(cls.presetPins("usb2_480m"))
        self.assertEqual((c2, f2), (cls.CLASS_USB2_480M, []))

        c3, f3 = cls.classify(cls.presetPins("usb3_full"))
        self.assertEqual((c3, f3), (cls.CLASS_USB3_SS, []))

        c4, f4 = cls.classify(
            cls.presetPins("usb3_full"),
            short_pins=["VBUS1", "CC1"],
        )
        self.assertEqual(c4, cls.CLASS_FAULT)
        self.assertTrue(any(f.startswith("short:") for f in f4))

    def test_classify_openrail(self) -> None:
        """Flag open VBUS or broken SuperSpeed wire as short_or_open_fault."""
        cls = usbc.PinContinuityProfile
        c_open, f_open = cls.classify(
            cls.presetPins("usb2_480m"),
            missing_pins=["A4"],
        )
        self.assertEqual(c_open, cls.CLASS_FAULT)
        self.assertIn("open_vbus", f_open)

        c_ss, f_ss = cls.classify(
            cls.presetPins("usb3_full"),
            missing_pins=["TX2+"],
        )
        self.assertEqual(c_ss, cls.CLASS_FAULT)
        self.assertTrue(any(f.startswith("broken_ss:") for f in f_ss))

    def test_buildProfile_fields(self) -> None:
        """Build complete cable continuity record with subtractive missing."""
        cls = usbc.PinContinuityProfile
        prof = cls.buildProfile(
            "OWC-1M",
            preset="usb3_full",
            missing_pins=["TX1-"],
            shield_ok=True,
            notes="TX1- LED dark on Treedix",
            recorded_at="2026-12-24T10:00:00Z",
        )
        self.assertEqual(prof["cable_id"], "owc-1m")
        self.assertEqual(prof["pin_class"], cls.CLASS_FAULT)
        self.assertEqual(prof["ss_lanes"], 1)
        self.assertIn("tx1", prof["broken_ss_wires"])
        self.assertEqual(prof["shield_ok"], True)
        with self.assertRaises(ValueError):
            cls.buildProfile("")

    def test_extractLinkInfo_platforms(self) -> None:
        """Normalize both macOS MacPdProbe and Linux LinuxUsbProbe payloads."""
        cls = usbc.PinContinuityProfile
        mac_probe = {
            "platform": "darwin",
            "usb_devices": [
                {"name": "USB3.1 Hub", "speed_mbps": 5000.0},
                {"name": "Samsung PSSD T9", "speed_mbps": 10000.0},
            ],
        }
        mac_info = cls.extractLinkInfo(mac_probe)
        self.assertEqual(mac_info["platform"], "darwin")
        self.assertEqual(mac_info["device_name"], "Samsung PSSD T9")
        self.assertEqual(mac_info["speed_mbps"], 10000.0)
        self.assertTrue(mac_info["is_storage"])

        lin_probe = {
            "platform": "linux",
            "devices": [
                {
                    "product": "Samsung PSSD T7",
                    "speed_mbps": 480.0,
                    "is_storage": True,
                }
            ],
            "downgrades": [{"product": "Samsung PSSD T7"}],
            "alerts": ["SSD downgraded to USB2 480M"],
        }
        lin_info = cls.extractLinkInfo(lin_probe, device_match="T7")
        self.assertEqual(lin_info["platform"], "linux")
        self.assertEqual(lin_info["speed_mbps"], 480.0)
        self.assertTrue(lin_info["downgraded"])

    def test_crossCheckLink_verdicts(self) -> None:
        """Isolate bad SuperSpeed wires vs expected USB2 vs port issues."""
        cls = usbc.PinContinuityProfile
        bad_prof = cls.buildProfile(
            "bad-ss", preset="usb3_1lane", missing_pins=["RX1+"]
        )
        slow_linux = {
            "platform": "linux",
            "devices": [
                {"product": "Samsung PSSD T7", "speed_mbps": 480.0,
                 "is_storage": True}
            ],
            "downgrades": [{"product": "Samsung PSSD T7"}],
        }
        r_bad = cls.crossCheckLink(bad_prof, slow_linux)
        self.assertEqual(r_bad["verdict"], "bad_superspeed_wire")

        u2_prof = cls.buildProfile("anker-u2", preset="usb2_480m")
        r_u2 = cls.crossCheckLink(u2_prof, slow_linux)
        self.assertEqual(r_u2["verdict"], "expected_usb2_cable")

        good_prof = cls.buildProfile("owc-ok", preset="usb3_full")
        r_deg = cls.crossCheckLink(good_prof, slow_linux)
        self.assertEqual(r_deg["verdict"], "signal_or_port_degraded")

        fast_mac = {
            "platform": "darwin",
            "usb_devices": [
                {"name": "Samsung PSSD T9", "speed_mbps": 10000.0}
            ],
        }
        r_ok = cls.crossCheckLink(good_prof, fast_mac)
        self.assertEqual(r_ok["verdict"], "superspeed_verified")

        r_mis = cls.crossCheckLink(u2_prof, fast_mac)
        self.assertEqual(r_mis["verdict"], "pinout_mismatch")

    def test_flow_macos_linux_crosscheck(self) -> None:
        """Verify end-to-end no-device and device-match filtering flows."""
        cls = usbc.PinContinuityProfile
        prof = cls.buildProfile("tb4-1m", preset="tb4_24pin")
        empty = {"platform": "darwin", "usb_devices": []}
        res_empty = cls.crossCheckLink(prof, empty)
        self.assertEqual(res_empty["verdict"], "no_device_detected")
        self.assertIsNone(res_empty["speed_mbps"])

        probe = {
            "platform": "darwin",
            "usb_devices": [
                {"name": "Samsung PSSD T9", "speed_mbps": 10000.0},
            ],
        }
        res_nomatch = cls.crossCheckLink(prof, probe, device_match="Missing")
        self.assertEqual(res_nomatch["verdict"], "no_device_detected")


if __name__ == "__main__":
    unittest.main()
