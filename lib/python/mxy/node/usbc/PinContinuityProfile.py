"""Treedix 24-LED USB-C pin continuity model and SSD link cross-checker."""

from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


class PinContinuityProfile:
    """Models Treedix 24-LED USB-C pin continuity and SSD link cross-checks."""

    CLASS_CHARGE_ONLY = "charge_only"
    CLASS_USB2_480M = "usb2_480m"
    CLASS_USB3_SS = "usb3_superspeed"
    CLASS_FAULT = "short_or_open_fault"

    VALID_CLASSES = (
        CLASS_CHARGE_ONLY,
        CLASS_USB2_480M,
        CLASS_USB3_SS,
        CLASS_FAULT,
    )

    GND_PINS = ("A1", "A12", "B1", "B12")
    VBUS_PINS = ("A4", "A9", "B4", "B9")
    CC_PINS = ("CC1", "CC2")
    USB2_PAIR1 = ("DP1", "DN1")
    USB2_PAIR2 = ("DP2", "DN2")
    SS_TX1 = ("TX1P", "TX1N")
    SS_RX1 = ("RX1P", "RX1N")
    SS_TX2 = ("TX2P", "TX2N")
    SS_RX2 = ("RX2P", "RX2N")
    SBU_PINS = ("SBU1", "SBU2")

    ALL_24_PINS = (
        GND_PINS
        + VBUS_PINS
        + CC_PINS
        + USB2_PAIR1
        + USB2_PAIR2
        + SS_TX1
        + SS_RX1
        + SS_TX2
        + SS_RX2
        + SBU_PINS
    )

    PIN_ALIASES: Dict[str, str] = {
        "A1": "A1", "GND1": "A1", "A1_GND": "A1",
        "A12": "A12", "GND2": "A12", "A12_GND": "A12",
        "B1": "B1", "GND3": "B1", "B1_GND": "B1",
        "B12": "B12", "GND4": "B12", "B12_GND": "B12",
        "A4": "A4", "VBUS1": "A4", "A4_VBUS": "A4",
        "A9": "A9", "VBUS2": "A9", "A9_VBUS": "A9",
        "B4": "B4", "VBUS3": "B4", "B4_VBUS": "B4",
        "B9": "B9", "VBUS4": "B9", "B9_VBUS": "B9",
        "A5": "CC1", "CC1": "CC1", "CC": "CC1",
        "B5": "CC2", "CC2": "CC2", "VCONN": "CC2",
        "A6": "DP1", "DP1": "DP1", "D+1": "DP1", "D+": "DP1", "DP": "DP1",
        "A7": "DN1", "DN1": "DN1", "D-1": "DN1", "D-": "DN1", "DN": "DN1",
        "B6": "DP2", "DP2": "DP2", "D+2": "DP2",
        "B7": "DN2", "DN2": "DN2", "D-2": "DN2",
        "A2": "TX1P", "TX1P": "TX1P", "TX1+": "TX1P", "SSTX1+": "TX1P",
        "A3": "TX1N", "TX1N": "TX1N", "TX1-": "TX1N", "SSTX1-": "TX1N",
        "B11": "RX1P", "RX1P": "RX1P", "RX1+": "RX1P", "SSRX1+": "RX1P",
        "B10": "RX1N", "RX1N": "RX1N", "RX1-": "RX1N", "SSRX1-": "RX1N",
        "B2": "TX2P", "TX2P": "TX2P", "TX2+": "TX2P", "SSTX2+": "TX2P",
        "B3": "TX2N", "TX2N": "TX2N", "TX2-": "TX2N", "SSTX2-": "TX2N",
        "A11": "RX2P", "RX2P": "RX2P", "RX2+": "RX2P", "SSRX2+": "RX2P",
        "A10": "RX2N", "RX2N": "RX2N", "RX2-": "RX2N", "SSRX2-": "RX2N",
        "A8": "SBU1", "SBU1": "SBU1",
        "B8": "SBU2", "SBU2": "SBU2",
    }

    PRESETS: Dict[str, Tuple[str, ...]] = {
        "charge_only": GND_PINS + VBUS_PINS + ("CC1",),
        "usb2": GND_PINS + VBUS_PINS + ("CC1",) + USB2_PAIR1,
        "usb2_480m": GND_PINS + VBUS_PINS + ("CC1",) + USB2_PAIR1,
        "usb3_1lane": (
            GND_PINS + VBUS_PINS + ("CC1",) + USB2_PAIR1 + SS_TX1 + SS_RX1
        ),
        "usb3_full": (
            GND_PINS + VBUS_PINS + ("CC1",) + USB2_PAIR1
            + SS_TX1 + SS_RX1 + SS_TX2 + SS_RX2
        ),
        "usb3_superspeed": (
            GND_PINS + VBUS_PINS + ("CC1",) + USB2_PAIR1
            + SS_TX1 + SS_RX1 + SS_TX2 + SS_RX2
        ),
        "tb4_24pin": ALL_24_PINS,
    }

    STORAGE_HINTS = (
        "ssd", "nvme", "t7", "t9", "samsung", "sandisk", "crucial",
        "owc", "sabrent", "storage", "mass storage", "uas", "disk",
    )

    @classmethod
    def normalizePin(cls, raw_pin: str) -> str:
        """Normalize a USB-C pin label or Treedix silkscreen alias."""
        token = str(raw_pin or "").strip().upper().replace(" ", "")
        if token in cls.PIN_ALIASES:
            return cls.PIN_ALIASES[token]
        raise ValueError(f"Unknown USB-C pin token: {raw_pin!r}")

    @classmethod
    def normalizePins(cls, pins: Optional[Iterable[str]]) -> List[str]:
        """Return sorted unique canonical pin tokens from an iterable."""
        if not pins:
            return []
        order = {pin: idx for idx, pin in enumerate(cls.ALL_24_PINS)}
        seen = {cls.normalizePin(pin) for pin in pins if str(pin).strip()}
        return sorted(seen, key=lambda p: order.get(p, 999))

    @classmethod
    def presetPins(cls, preset: str) -> List[str]:
        """Return canonical lit pin list for a named Treedix LED preset."""
        key = str(preset or "").strip().lower().replace("-", "_")
        if key not in cls.PRESETS:
            valid = ", ".join(sorted(cls.PRESETS))
            raise ValueError(f"Unknown preset {preset!r}; choose from: {valid}")
        return cls.normalizePins(cls.PRESETS[key])

    @classmethod
    def analyzeLanes(
        cls,
        lit_pins: Iterable[str],
        missing_pins: Iterable[str] = (),
        short_pins: Iterable[str] = (),
    ) -> Dict[str, Any]:
        """Analyze power rails, CC, USB 2.0 pairs, and SuperSpeed lanes."""
        lit = set(cls.normalizePins(lit_pins))
        missing = set(cls.normalizePins(missing_pins))
        shorts = set(cls.normalizePins(short_pins))
        lit -= missing

        gnd_ok = any(p in lit for p in cls.GND_PINS) and not any(
            p in missing for p in cls.GND_PINS
        )
        vbus_ok = any(p in lit for p in cls.VBUS_PINS) and not any(
            p in missing for p in cls.VBUS_PINS
        )
        cc_ok = any(p in lit for p in cls.CC_PINS)

        u2_p1 = cls._pairState(lit, missing, cls.USB2_PAIR1)
        u2_p2 = cls._pairState(lit, missing, cls.USB2_PAIR2)
        tx1 = cls._pairState(lit, missing, cls.SS_TX1)
        rx1 = cls._pairState(lit, missing, cls.SS_RX1)
        tx2 = cls._pairState(lit, missing, cls.SS_TX2)
        rx2 = cls._pairState(lit, missing, cls.SS_RX2)

        ss_pairs = {"tx1": tx1, "rx1": rx1, "tx2": tx2, "rx2": rx2}
        lane1_ok = tx1 == "intact" and rx1 == "intact"
        lane2_ok = tx2 == "intact" and rx2 == "intact"
        ss_lanes = int(lane1_ok) + int(lane2_ok)
        ss_any = any(v != "absent" for v in ss_pairs.values())
        ss_broken = cls._findBrokenSsWires(ss_pairs, lane1_ok, lane2_ok)

        return {
            "gnd_ok": gnd_ok,
            "vbus_ok": vbus_ok,
            "power_ok": gnd_ok and vbus_ok,
            "cc_ok": cc_ok,
            "usb2_pairs": {"pair1": u2_p1, "pair2": u2_p2},
            "usb2_ok": u2_p1 == "intact" or u2_p2 == "intact",
            "usb2_broken": u2_p1 == "broken" or u2_p2 == "broken",
            "ss_pairs": ss_pairs,
            "ss_lanes": ss_lanes,
            "ss_any": ss_any,
            "ss_broken_wires": ss_broken,
            "sbu_ok": all(p in lit for p in cls.SBU_PINS),
            "short_pins": sorted(shorts),
        }

    @classmethod
    def classify(
        cls,
        lit_pins: Iterable[str],
        missing_pins: Iterable[str] = (),
        short_pins: Iterable[str] = (),
    ) -> Tuple[str, List[str]]:
        """Classify Treedix LED continuity into one of 4 cable classes."""
        info = cls.analyzeLanes(lit_pins, missing_pins, short_pins)
        faults: List[str] = []
        if info["short_pins"]:
            faults.append("short:" + ",".join(info["short_pins"]))
        if not info["gnd_ok"]:
            faults.append("open_gnd")
        if not info["vbus_ok"]:
            faults.append("open_vbus")
        if not info["cc_ok"]:
            faults.append("open_cc")
        if info["usb2_broken"]:
            faults.append("broken_usb2_pair")
        if info["ss_broken_wires"]:
            faults.append("broken_ss:" + ",".join(info["ss_broken_wires"]))

        if faults:
            return cls.CLASS_FAULT, faults
        if info["ss_lanes"] >= 1:
            if not info["usb2_ok"]:
                return cls.CLASS_FAULT, ["ss_without_usb2"]
            return cls.CLASS_USB3_SS, []
        if info["usb2_ok"]:
            return cls.CLASS_USB2_480M, []
        return cls.CLASS_CHARGE_ONLY, []

    @classmethod
    def buildProfile(
        cls,
        cable_id: str,
        preset: str = "",
        lit_pins: Optional[Iterable[str]] = None,
        missing_pins: Optional[Iterable[str]] = None,
        short_pins: Optional[Iterable[str]] = None,
        shield_ok: Optional[bool] = None,
        notes: str = "",
        recorded_at: str = "",
    ) -> Dict[str, Any]:
        """Build a normalized Treedix 24-LED continuity profile dictionary."""
        cid = str(cable_id or "").strip().lower()
        if not cid:
            raise ValueError("cable_id must be non-empty.")
        base_lit: List[str] = []
        if preset:
            base_lit.extend(cls.presetPins(preset))
        if lit_pins:
            base_lit.extend(cls.normalizePins(lit_pins))
        miss = cls.normalizePins(missing_pins)
        shorts = cls.normalizePins(short_pins)
        lit = [p for p in cls.normalizePins(base_lit) if p not in set(miss)]

        info = cls.analyzeLanes(lit, miss, shorts)
        pin_class, faults = cls.classify(lit, miss, shorts)
        return {
            "cable_id": cid,
            "preset": str(preset or "").strip().lower(),
            "pin_class": pin_class,
            "lit_pins": lit,
            "missing_pins": miss,
            "short_pins": shorts,
            "lit_count": len(lit),
            "ss_lanes": info["ss_lanes"],
            "usb2_ok": info["usb2_ok"],
            "power_ok": info["power_ok"],
            "cc_ok": info["cc_ok"],
            "sbu_ok": info["sbu_ok"],
            "shield_ok": shield_ok,
            "broken_ss_wires": info["ss_broken_wires"],
            "faults": faults,
            "notes": str(notes or "").strip(),
            "recorded_at": str(recorded_at or "").strip(),
        }

    @classmethod
    def extractLinkInfo(
        cls,
        probe_result: Mapping[str, Any],
        device_match: str = "",
    ) -> Dict[str, Any]:
        """Extract negotiated SSD link speed from macOS or Linux probe data."""
        platform = str(probe_result.get("platform") or "unknown").lower()
        raw_devs = (
            probe_result.get("usb_devices")
            or probe_result.get("devices")
            or []
        )
        alerts = [str(a) for a in (probe_result.get("alerts") or [])]
        downgrades = probe_result.get("downgrades") or []
        chosen = cls._selectDevice(raw_devs, device_match)
        if chosen is None:
            return {
                "platform": platform,
                "device_name": "",
                "speed_mbps": None,
                "is_storage": False,
                "downgraded": bool(downgrades),
                "alerts": alerts,
            }
        name = str(
            chosen.get("name")
            or chosen.get("product")
            or chosen.get("label")
            or ""
        )
        speed = cls._toFloat(chosen.get("speed_mbps"))
        is_storage = bool(chosen.get("is_storage")) or cls._looksStorage(name)
        is_down = bool(chosen.get("downgraded")) or any(
            str(d.get("name") or d.get("product") or "") == name
            for d in downgrades
            if isinstance(d, Mapping)
        )
        return {
            "platform": platform,
            "device_name": name,
            "speed_mbps": speed,
            "is_storage": is_storage,
            "downgraded": is_down,
            "alerts": alerts,
        }

    @classmethod
    def crossCheckLink(
        cls,
        profile: Mapping[str, Any],
        probe_result: Mapping[str, Any],
        device_match: str = "",
    ) -> Dict[str, Any]:
        """Cross-check Treedix continuity against macOS/Linux SSD link rate."""
        pin_class = str(profile.get("pin_class") or cls.CLASS_FAULT)
        cable_id = str(profile.get("cable_id") or "")
        broken_ss = list(profile.get("broken_ss_wires") or [])
        link = cls.extractLinkInfo(probe_result, device_match=device_match)
        speed = link["speed_mbps"]
        expected_min = 5000.0 if pin_class == cls.CLASS_USB3_SS else 480.0

        verdict, detail = cls._evaluateVerdict(
            pin_class, broken_ss, speed, link["downgraded"]
        )
        return {
            "cable_id": cable_id,
            "pin_class": pin_class,
            "platform": link["platform"],
            "device_name": link["device_name"],
            "speed_mbps": speed,
            "expected_min_mbps": expected_min,
            "downgraded": link["downgraded"],
            "broken_ss_wires": broken_ss,
            "verdict": verdict,
            "detail": detail,
        }

    @classmethod
    def _pairState(
        cls,
        lit: set,
        missing: set,
        pair: Tuple[str, str],
    ) -> str:
        """Classify a differential pair as intact, absent, or broken."""
        p0, p1 = pair
        if p0 in missing or p1 in missing:
            return "broken"
        h0, h1 = p0 in lit, p1 in lit
        if h0 and h1:
            return "intact"
        if not h0 and not h1:
            return "absent"
        return "broken"

    @classmethod
    def _findBrokenSsWires(
        cls,
        ss_pairs: Mapping[str, str],
        lane1_ok: bool,
        lane2_ok: bool,
    ) -> List[str]:
        """Return list of broken or half-wired SuperSpeed differential pairs."""
        broken: List[str] = []
        for name in ("tx1", "rx1", "tx2", "rx2"):
            if ss_pairs[name] == "broken":
                broken.append(name)
        if not lane1_ok and (
            ss_pairs["tx1"] != "absent" or ss_pairs["rx1"] != "absent"
        ):
            for name in ("tx1", "rx1"):
                if ss_pairs[name] != "intact" and name not in broken:
                    broken.append(name)
        if not lane2_ok and (
            ss_pairs["tx2"] != "absent" or ss_pairs["rx2"] != "absent"
        ):
            for name in ("tx2", "rx2"):
                if ss_pairs[name] != "intact" and name not in broken:
                    broken.append(name)
        return broken

    @classmethod
    def _selectDevice(
        cls,
        devices: Sequence[Any],
        device_match: str,
    ) -> Optional[Mapping[str, Any]]:
        """Pick matching USB device, preferring storage/SSD over hubs."""
        needle = str(device_match or "").strip().lower()
        cands = [d for d in devices if isinstance(d, Mapping)]
        if needle:
            matched = [
                d for d in cands
                if needle in str(
                    d.get("name") or d.get("product") or ""
                ).lower()
            ]
            if matched:
                cands = matched
            else:
                return None
        if not cands:
            return None
        storage = [
            d for d in cands
            if d.get("is_storage")
            or cls._looksStorage(str(d.get("name") or d.get("product") or ""))
        ]
        pool = storage if storage else cands
        return max(pool, key=lambda d: cls._toFloat(d.get("speed_mbps")) or -1.0)

    @classmethod
    def _looksStorage(cls, name: str) -> bool:
        """Return True when device name matches common USB-C SSD hints."""
        low = name.lower()
        return any(hint in low for hint in cls.STORAGE_HINTS)

    @classmethod
    def _toFloat(cls, val: Any) -> Optional[float]:
        """Convert numeric value to float or return None."""
        if val is None or isinstance(val, bool):
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    @classmethod
    def _evaluateVerdict(
        cls,
        pin_class: str,
        broken_ss: Sequence[str],
        speed_mbps: Optional[float],
        downgraded: bool,
    ) -> Tuple[str, str]:
        """Resolve diagnostic verdict combining continuity class and link."""
        if speed_mbps is None:
            return (
                "no_device_detected",
                "No USB device speed found in probe payload.",
            )
        if pin_class == cls.CLASS_FAULT:
            wires = ",".join(broken_ss) if broken_ss else "pin_fault"
            if speed_mbps <= 480.0 or downgraded:
                return (
                    "bad_superspeed_wire",
                    f"Link fell back to {speed_mbps:.0f} Mbps ({wires}).",
                )
            return (
                "bad_superspeed_wire",
                f"Faulty continuity ({wires}) despite {speed_mbps:.0f} Mbps.",
            )
        if pin_class in (cls.CLASS_CHARGE_ONLY, cls.CLASS_USB2_480M):
            if speed_mbps >= 5000.0:
                return (
                    "pinout_mismatch",
                    f"Profile is {pin_class} but link hit {speed_mbps:.0f} Mbps.",
                )
            return (
                "expected_usb2_cable",
                f"Cable is {pin_class}; {speed_mbps:.0f} Mbps is expected.",
            )
        if speed_mbps <= 480.0 or downgraded:
            return (
                "signal_or_port_degraded",
                f"SS wires intact, but link degraded to {speed_mbps:.0f} Mbps.",
            )
        return (
            "superspeed_verified",
            f"SS continuity intact and link verified at {speed_mbps:.0f} Mbps.",
        )
