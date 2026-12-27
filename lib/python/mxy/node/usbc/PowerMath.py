"""Inline DC V/I efficiency, cable resistance, and USB-C tier math."""

import math
from typing import Any, Dict, List, Optional


class PowerMath:
    """Computes USB-C DC power, efficiency, loop resistance, and tier labels."""

    HIGH_RESISTANCE_OHM = 0.35
    MAX_PLAUSIBLE_ETA = 1.0
    MIN_CURRENT_A = 0.05

    @classmethod
    def _cleanFloat(cls, val: Any, name: str) -> float:
        """Convert val to a finite float or raise ValueError."""
        num = float(val)
        if not math.isfinite(num):
            raise ValueError(f"{name} must be finite, got {val!r}")
        return num

    @classmethod
    def dcWatts(cls, volts: float, amps: float) -> float:
        """Compute inline DC power in watts from non-negative voltage and amps."""
        v_num = cls._cleanFloat(volts, "volts")
        a_num = cls._cleanFloat(amps, "amps")
        if v_num < 0.0 or a_num < 0.0:
            raise ValueError("volts and amps must be non-negative")
        return round(v_num * a_num, 4)

    @classmethod
    def efficiency(cls, dc_w: float, ac_w: float) -> Optional[float]:
        """Compute AC-to-DC efficiency ratio (dc_w / ac_w), or None if <= 0."""
        d_num = cls._cleanFloat(dc_w, "dc_w")
        a_num = cls._cleanFloat(ac_w, "ac_w")
        if d_num < 0.0 or a_num <= 0.0:
            return None
        return round(d_num / a_num, 4)

    @classmethod
    def voltageDrop(cls, src_v: float, load_v: float) -> float:
        """Compute cable voltage drop (src_v - load_v) in volts."""
        s_num = cls._cleanFloat(src_v, "src_v")
        l_num = cls._cleanFloat(load_v, "load_v")
        return round(s_num - l_num, 4)

    @classmethod
    def loopResistance(cls, v_drop: float, amps: float) -> Optional[float]:
        """Compute round-trip cable loop resistance (ohms) from V drop and A."""
        d_num = cls._cleanFloat(v_drop, "v_drop")
        a_num = cls._cleanFloat(amps, "amps")
        if d_num < 0.0 or a_num < cls.MIN_CURRENT_A:
            return None
        return round(d_num / a_num, 4)

    @classmethod
    def cableLoss(cls, amps: float, ohms: float) -> float:
        """Compute resistive I2R power dissipation in watts along a cable."""
        a_num = cls._cleanFloat(amps, "amps")
        r_num = cls._cleanFloat(ohms, "ohms")
        if a_num < 0.0 or r_num < 0.0:
            raise ValueError("amps and ohms must be non-negative")
        return round((a_num * a_num) * r_num, 4)

    @classmethod
    def powerTier(cls, watts: Optional[float]) -> str:
        """Classify USB-PD wattage into a concise standard capability tier."""
        if watts is None:
            return "unknown"
        w_num = cls._cleanFloat(watts, "watts")
        if w_num <= 0.0:
            return "unknown"
        if w_num >= 240.0:
            return "240W-EPR"
        if w_num >= 140.0:
            return "140W-EPR"
        if w_num >= 100.0:
            return "100W-5A"
        if w_num >= 60.0:
            return "60W-3A"
        if w_num >= 30.0:
            return "30W-PD"
        if w_num >= 15.0:
            return "15W-5V"
        return "<15W"

    @classmethod
    def linkTier(cls, speed_mbps: Optional[float]) -> str:
        """Classify negotiated USB/Thunderbolt link speed (Mbps) into a tier."""
        if speed_mbps is None:
            return "none"
        mbps = cls._cleanFloat(speed_mbps, "speed_mbps")
        if mbps <= 0.0:
            return "none"
        if mbps >= 80000.0:
            return "USB4-80G"
        if mbps >= 40000.0:
            return "USB4-40G"
        if mbps >= 20000.0:
            return "USB3-20G"
        if mbps >= 10000.0:
            return "USB3-10G"
        if mbps >= 5000.0:
            return "USB3-5G"
        if mbps >= 480.0:
            return "USB2-480M"
        return "USB1"

    @classmethod
    def evaluate(
        cls,
        net_ac_w: Optional[float] = None,
        dc_v: Optional[float] = None,
        dc_i: Optional[float] = None,
        src_v: Optional[float] = None,
        load_v: Optional[float] = None,
        pd_w: Optional[float] = None,
        speed_mbps: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Compute inline DC metrics, efficiencies, tiers, and anomaly flags."""
        warnings: List[str] = []
        eff_v = load_v if load_v is not None else dc_v
        dc_w = (
            cls.dcWatts(eff_v, dc_i)
            if eff_v is not None and dc_i is not None
            else None
        )
        ac_dc_eta = (
            cls.efficiency(dc_w, net_ac_w)
            if dc_w is not None and net_ac_w is not None
            else None
        )
        if ac_dc_eta is not None and ac_dc_eta > cls.MAX_PLAUSIBLE_ETA:
            warnings.append(
                f"implausible_efficiency: eta={ac_dc_eta:.4f} > 1.0"
            )
        v_drop_v: Optional[float] = None
        loop_ohm: Optional[float] = None
        i2r_w: Optional[float] = None
        delivery_eta: Optional[float] = None
        if src_v is not None and load_v is not None:
            v_drop_v = cls.voltageDrop(src_v, load_v)
            if v_drop_v < 0.0:
                warnings.append(
                    f"negative_v_drop: load_v={load_v} > src_v={src_v}"
                )
            elif dc_i is not None:
                loop_ohm = cls.loopResistance(v_drop_v, dc_i)
                if loop_ohm is not None:
                    i2r_w = cls.cableLoss(dc_i, loop_ohm)
                    if loop_ohm > cls.HIGH_RESISTANCE_OHM:
                        warnings.append(
                            f"high_resistance: {loop_ohm:.4f} ohm > "
                            f"{cls.HIGH_RESISTANCE_OHM:.2f}"
                        )
            src_num = cls._cleanFloat(src_v, "src_v")
            if src_num > 0.0 and load_v >= 0.0:
                delivery_eta = round(float(load_v) / src_num, 4)
        tier_watts = pd_w if pd_w is not None else dc_w
        return {
            "dc_w": dc_w,
            "ac_dc_eta": ac_dc_eta,
            "v_drop_v": v_drop_v,
            "loop_ohm": loop_ohm,
            "i2r_w": i2r_w,
            "delivery_eta": delivery_eta,
            "power_tier": cls.powerTier(tier_watts),
            "link_tier": cls.linkTier(speed_mbps),
            "warnings": warnings,
        }
