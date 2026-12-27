"""Continuous 1-2s USB-C PD, E-Marker, link-speed, and voltage-drop watcher."""

import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, TextIO

from mxy import node  # Paths
from .KasaMeter import KasaMeter
from .MacPdProbe import MacPdProbe


class UsbcWatch:
    """Samples live USB-C telemetry continuously and tracks PDO/V-drop deltas."""

    DEFAULT_INTERVAL_SEC = 1.5
    DEFAULT_DROP_V = 0.3
    PDO_VOLT_STEP_V = 1.5
    MAX_WIDTH = 80

    def __init__(
        self,
        probe_fn: Optional[Callable[..., Dict[str, Any]]] = None,
        clock_fn: Optional[Callable[[], float]] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
        kasa_meter: Optional[KasaMeter] = None,
        tz_name: Optional[str] = None,
    ) -> None:
        """Bind probe callable, clock, sleep, optional KasaMeter, and tz."""
        self._probe_fn = (
            probe_fn if callable(probe_fn) else MacPdProbe().probe
        )
        self._clock_fn = clock_fn if callable(clock_fn) else time.time
        self._sleep_fn = sleep_fn if callable(sleep_fn) else time.sleep
        self.kasa_meter = kasa_meter
        self.tz_name = tz_name

    @staticmethod
    def _optFloat(val: Any) -> Optional[float]:
        """Convert optional numeric value into float or return None."""
        if val is None or isinstance(val, bool):
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _fmtNum(val: Any, fmt: str = ".1f", dash: str = "-") -> str:
        """Format optional float concisely or return dash placeholder."""
        if val is None:
            return dash
        return format(float(val), fmt)

    @staticmethod
    def _shortTime(iso_text: str) -> str:
        """Extract HH:MM:SS clock token from an ISO-8601 timestamp string."""
        text = str(iso_text or "")
        if len(text) >= 19 and "T" in text:
            return text[11:19]
        return text[:8] or "00:00:00"

    @classmethod
    def _isPdoChange(
        cls,
        prev: Optional[Mapping[str, Any]],
        curr: Mapping[str, Any],
        dv: Optional[float],
    ) -> bool:
        """Return True when PDO contract voltage, tier, EPR, or link changes."""
        if prev is None:
            return False
        p_pd = prev.get("pd") or {}
        c_pd = curr.get("pd") or {}
        if bool(p_pd.get("connected")) != bool(c_pd.get("connected")):
            return True
        if (p_pd.get("voltage_v") is None) != (c_pd.get("voltage_v") is None):
            return True
        if dv is not None and abs(dv) >= cls.PDO_VOLT_STEP_V:
            return True
        if prev.get("power_tier") != curr.get("power_tier"):
            return True
        p_em = prev.get("emarker") or {}
        c_em = curr.get("emarker") or {}
        return bool(p_em.get("epr")) != bool(c_em.get("epr"))

    @classmethod
    def diffSample(
        cls,
        prev: Optional[Mapping[str, Any]],
        curr: Mapping[str, Any],
        peak_v: Optional[float] = None,
        drop_v_threshold: float = DEFAULT_DROP_V,
    ) -> Dict[str, Any]:
        """Compute per-tick V/A/W deltas, peak sag, PDO changes, and alerts."""
        c_pd = curr.get("pd") or {}
        p_pd = (prev.get("pd") or {}) if prev is not None else {}
        curr_v = cls._optFloat(c_pd.get("voltage_v"))
        curr_a = cls._optFloat(c_pd.get("current_a"))
        curr_w = cls._optFloat(c_pd.get("watts"))
        prev_v = cls._optFloat(p_pd.get("voltage_v"))
        prev_a = cls._optFloat(p_pd.get("current_a"))
        prev_w = cls._optFloat(p_pd.get("watts"))

        dv = (
            round(curr_v - prev_v, 4)
            if curr_v is not None and prev_v is not None
            else None
        )
        di = (
            round(curr_a - prev_a, 4)
            if curr_a is not None and prev_a is not None
            else None
        )
        dw = (
            round(curr_w - prev_w, 4)
            if curr_w is not None and prev_w is not None
            else None
        )
        eff_peak = peak_v
        if curr_v is not None:
            eff_peak = curr_v if eff_peak is None else max(eff_peak, curr_v)
        peak_drop_v = (
            round(max(0.0, eff_peak - curr_v), 4)
            if eff_peak is not None and curr_v is not None
            else None
        )
        pdo_changed = cls._isPdoChange(prev, curr, dv)
        thresh = abs(float(drop_v_threshold))
        v_drop = bool(
            (dv is not None and dv <= -thresh)
            or (peak_drop_v is not None and peak_drop_v >= thresh)
        )
        events: List[str] = []
        if pdo_changed:
            events.append("PDO")
        if v_drop:
            events.append("V-DROP")
        warns = [str(w) for w in (curr.get("warnings") or ())]
        if any(w.startswith("downgraded_ssd") for w in warns):
            events.append("SSD-DOWN")
        return {
            "dv": dv,
            "di": di,
            "dw": dw,
            "peak_v": round(eff_peak, 4) if eff_peak is not None else None,
            "peak_drop_v": peak_drop_v,
            "pdo_changed": pdo_changed,
            "v_drop": v_drop,
            "events": events,
        }

    @classmethod
    def formatRow(cls, sample: Mapping[str, Any]) -> str:
        """Format one timestamped <=80-column watch sample line."""
        pd = sample.get("pd") or {}
        em = sample.get("emarker") or {}
        delta = sample.get("delta") or {}
        ac = sample.get("ac") or {}
        ts_tok = cls._shortTime(str(sample.get("iso") or ""))
        v_s = f"{cls._fmtNum(pd.get('voltage_v'), '.2f')}V"
        a_s = f"{cls._fmtNum(pd.get('current_a'), '.2f')}A"
        w_s = f"{cls._fmtNum(pd.get('watts'), '.1f')}W"
        dv_val = delta.get("dv")
        dv_s = f"{float(dv_val):+.2f}V" if dv_val is not None else "-"
        em_s = (
            str(em.get("power_tier") or "em")
            if em.get("present")
            else "no-em"
        )
        lnk_s = str(sample.get("link_tier") or "none")
        ev_list = list(delta.get("events") or ())
        parts = [ts_tok, f"{v_s:>6}", f"{a_s:>6}", f"{w_s:>6}", f"dV={dv_s}"]
        if ac.get("net_w") is not None:
            parts.append(f"ac={cls._fmtNum(ac.get('net_w'), '.1f')}W")
        parts.append(f"em={em_s}")
        parts.append(f"lnk={lnk_s}")
        if ev_list:
            parts.append("[" + ",".join(ev_list) + "]")
        line = " ".join(parts)
        return line[: cls.MAX_WIDTH]

    @classmethod
    def summarize(
        cls,
        samples: Sequence[Mapping[str, Any]],
        interrupted: bool = False,
    ) -> Dict[str, Any]:
        """Aggregate voltage range, max sag, peak watts, and PDO changes."""
        volts: List[float] = []
        watts: List[float] = []
        ac_watts: List[float] = []
        drops: List[float] = []
        pdo_changes = 0
        v_drop_events = 0
        warnings: List[str] = []
        for rec in samples:
            pd = rec.get("pd") or {}
            delta = rec.get("delta") or {}
            ac = rec.get("ac") or {}
            v_val = cls._optFloat(pd.get("voltage_v"))
            w_val = cls._optFloat(pd.get("watts"))
            ac_val = cls._optFloat(ac.get("net_w"))
            d_val = cls._optFloat(delta.get("peak_drop_v"))
            if v_val is not None:
                volts.append(v_val)
            if w_val is not None:
                watts.append(w_val)
            if ac_val is not None:
                ac_watts.append(ac_val)
            if d_val is not None:
                drops.append(d_val)
            if delta.get("pdo_changed"):
                pdo_changes += 1
            if delta.get("v_drop"):
                v_drop_events += 1
            for warn in rec.get("warnings") or ():
                w_str = str(warn)
                if w_str and w_str not in warnings:
                    warnings.append(w_str)
        return {
            "count": len(samples),
            "interrupted": bool(interrupted),
            "min_v": round(min(volts), 4) if volts else None,
            "max_v": round(max(volts), 4) if volts else None,
            "max_v_drop": round(max(drops), 4) if drops else 0.0,
            "peak_w": round(max(watts), 4) if watts else None,
            "peak_ac_w": round(max(ac_watts), 4) if ac_watts else None,
            "pdo_changes": pdo_changes,
            "v_drop_events": v_drop_events,
            "warnings": warnings,
            "started_iso": str(samples[0].get("iso") or "") if samples else "",
            "ended_iso": str(samples[-1].get("iso") or "") if samples else "",
        }

    def _sampleAc(
        self, outlet: int | str, tare_w: float
    ) -> Optional[Dict[str, Any]]:
        """Read one optional Kasa AC outlet sample and subtract tare_w."""
        if self.kasa_meter is None:
            return None
        reading = self.kasa_meter.readOutlet(outlet)
        gross_w = float(reading["watts"])
        return {
            "outlet": outlet,
            "gross_w": round(gross_w, 4),
            "tare_w": round(float(tare_w), 4),
            "net_w": round(gross_w - float(tare_w), 4),
            "source": str(reading.get("source") or ""),
        }

    def watch(
        self,
        interval_sec: float = DEFAULT_INTERVAL_SEC,
        count: int = 0,
        device_match: str = "",
        drop_v_threshold: float = DEFAULT_DROP_V,
        outlet: int | str = 0,
        tare_w: float = 0.0,
        out_stream: Optional[TextIO] = None,
        quiet: bool = False,
        json_mode: bool = False,
    ) -> Dict[str, Any]:
        """Stream live USB-C samples every interval_sec until count or Ctrl-C."""
        step = max(0.0, float(interval_sec))
        target = int(count)
        samples: List[Dict[str, Any]] = []
        prev: Optional[Dict[str, Any]] = None
        peak_v: Optional[float] = None
        interrupted = False
        try:
            while target <= 0 or len(samples) < target:
                raw = dict(self._probe_fn(device_match=device_match))
                stamp = node.Paths.stampNow(
                    epoch=self._clock_fn(), tz_name=self.tz_name
                )
                raw["ts"] = stamp["ts"]
                raw["iso"] = stamp["iso"]
                raw["utc"] = stamp["utc"]
                ac_rec = self._sampleAc(outlet=outlet, tare_w=tare_w)
                if ac_rec is not None:
                    raw["ac"] = ac_rec
                delta = self.diffSample(
                    prev,
                    raw,
                    peak_v=peak_v,
                    drop_v_threshold=drop_v_threshold,
                )
                peak_v = delta["peak_v"]
                raw["delta"] = delta
                samples.append(raw)
                prev = raw
                if out_stream is not None and not quiet and not json_mode:
                    out_stream.write(self.formatRow(raw) + "\n")
                    out_stream.flush()
                if target > 0 and len(samples) >= target:
                    break
                if step > 0.0:
                    self._sleep_fn(step)
        except KeyboardInterrupt:
            interrupted = True
        return {
            "interval_sec": step,
            "drop_v_threshold": abs(float(drop_v_threshold)),
            "samples": samples,
            "summary": self.summarize(samples, interrupted=interrupted),
        }
