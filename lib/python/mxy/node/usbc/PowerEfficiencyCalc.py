"""Loaded DC resistance and tared AC-to-DC charger efficiency calculator."""

from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .PowerMath import PowerMath


class PowerEfficiencyCalc:
    """Computes cable mOhm resistance, charger efficiency, and run rollups."""

    PASS_MOHM = 250.0
    WARN_MOHM = 500.0
    PASS_VDROP_V = 0.50
    WARN_VDROP_V = 0.75
    MIN_VALID_CURRENT_A = 0.05
    LOW_EFF_PCT = 60.0

    GRADE_ORDER = {"unknown": 0, "pass": 1, "warn": 2, "fail": 3}

    @classmethod
    def gradeResistance(
        cls,
        loop_mohm: Optional[float],
        v_drop_v: Optional[float],
        dc_i: Optional[float] = None,
    ) -> Tuple[str, List[str]]:
        """Grade cable loop resistance (mOhm) and voltage drop per USB-IF."""
        warnings: List[str] = []
        if dc_i is not None and dc_i <= 0.0:
            warnings.append("invalid_current")
            return "fail", warnings
        if dc_i is not None and dc_i < cls.MIN_VALID_CURRENT_A:
            warnings.append("low_current")
        if v_drop_v is not None and v_drop_v < 0.0:
            warnings.append("negative_vdrop")
            return "fail", warnings
        if loop_mohm is None or v_drop_v is None:
            return "unknown", warnings
        if loop_mohm > cls.WARN_MOHM or v_drop_v > cls.WARN_VDROP_V:
            warnings.append("high_resistance_or_drop")
            return "fail", warnings
        if loop_mohm > cls.PASS_MOHM or v_drop_v > cls.PASS_VDROP_V:
            warnings.append("elevated_resistance_or_drop")
            return "warn", warnings
        return "pass", warnings

    @classmethod
    def calcResistance(
        cls,
        load_v: float,
        dc_i: float,
        src_v: Optional[float] = None,
        idle_v: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Compute loaded DC cable loop resistance (mOhm) and I2R loss."""
        ref_v = src_v if src_v is not None else idle_v
        mode = (
            "dual_point"
            if src_v is not None
            else ("idle_sag" if idle_v is not None else "missing_ref")
        )
        if ref_v is None:
            grade, warns = cls.gradeResistance(None, None, dc_i)
            warns.append("missing_reference_voltage")
            return {
                "mode": mode,
                "ref_v": None,
                "load_v": round(float(load_v), 4),
                "dc_i": round(float(dc_i), 4),
                "v_drop_v": None,
                "loop_ohms": None,
                "loop_mohm": None,
                "wire_mohm": None,
                "cable_loss_w": None,
                "grade": grade,
                "warnings": warns,
            }

        v_drop = PowerMath.voltageDrop(float(ref_v), float(load_v))
        loop_ohms: Optional[float] = None
        loop_mohm: Optional[float] = None
        wire_mohm: Optional[float] = None
        loss_w: Optional[float] = None

        if v_drop >= 0.0 and float(dc_i) > 0.0:
            loop_ohms = PowerMath.loopResistance(v_drop, float(dc_i))
            if loop_ohms is not None:
                raw_ohms = v_drop / float(dc_i)
                loop_mohm = round(raw_ohms * 1000.0, 2)
                wire_mohm = round(loop_mohm / 2.0, 2)
                loss_w = round(PowerMath.cableLoss(float(dc_i), raw_ohms), 3)

        grade, warns = cls.gradeResistance(loop_mohm, v_drop, float(dc_i))
        return {
            "mode": mode,
            "ref_v": round(float(ref_v), 4),
            "load_v": round(float(load_v), 4),
            "dc_i": round(float(dc_i), 4),
            "v_drop_v": round(v_drop, 4),
            "loop_ohms": round(loop_ohms, 5) if loop_ohms is not None else None,
            "loop_mohm": loop_mohm,
            "wire_mohm": wire_mohm,
            "cable_loss_w": loss_w,
            "grade": grade,
            "warnings": warns,
        }

    @classmethod
    def calcEfficiency(
        cls,
        load_v: float,
        dc_i: float,
        ac_w: Optional[float] = None,
        tare_w: Optional[float] = None,
        net_ac_w: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Compute tared Kasa HS300 + YOJOCK AC-to-DC charger efficiency."""
        warnings: List[str] = []
        dc_w = round(PowerMath.dcWatts(float(load_v), float(dc_i)), 3)
        resolved_net = cls._toFloat(net_ac_w)
        raw_ac = cls._toFloat(ac_w)
        tare = cls._toFloat(tare_w)

        if resolved_net is None and raw_ac is not None:
            if tare is None:
                warnings.append("missing_tare")
                resolved_net = raw_ac
            else:
                resolved_net = raw_ac - tare

        eff_ratio: Optional[float] = None
        eff_pct: Optional[float] = None
        loss_w: Optional[float] = None

        if resolved_net is None:
            warnings.append("missing_ac_watts")
        elif resolved_net <= 0.0:
            warnings.append("non_positive_net_ac")
        else:
            eff_ratio = PowerMath.efficiency(dc_w, resolved_net)
            if eff_ratio is not None:
                eff_pct = round(eff_ratio * 100.0, 2)
                loss_w = round(resolved_net - dc_w, 3)
                if eff_pct > 100.0:
                    warnings.append("efficiency_over_100")
                elif eff_pct < cls.LOW_EFF_PCT:
                    warnings.append("low_efficiency")

        return {
            "ac_w": cls._roundOpt(raw_ac, 3),
            "tare_w": cls._roundOpt(tare, 3),
            "net_ac_w": cls._roundOpt(resolved_net, 3),
            "dc_w": dc_w,
            "efficiency_ratio": cls._roundOpt(eff_ratio, 4),
            "efficiency_pct": eff_pct,
            "conv_loss_w": loss_w,
            "warnings": warnings,
        }

    @classmethod
    def evaluatePair(
        cls,
        charger_id: str,
        cable_id: str,
        load_v: float,
        dc_i: float,
        src_v: Optional[float] = None,
        idle_v: Optional[float] = None,
        ac_w: Optional[float] = None,
        tare_w: Optional[float] = None,
        net_ac_w: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Evaluate combined cable mOhm resistance and charger efficiency."""
        chg = str(charger_id or "").strip().lower()
        cbl = str(cable_id or "").strip().lower()
        if not chg or not cbl:
            raise ValueError("charger_id and cable_id must be non-empty.")
        res = cls.calcResistance(
            load_v=load_v, dc_i=dc_i, src_v=src_v, idle_v=idle_v
        )
        eff = cls.calcEfficiency(
            load_v=load_v,
            dc_i=dc_i,
            ac_w=ac_w,
            tare_w=tare_w,
            net_ac_w=net_ac_w,
        )
        warnings = list(dict.fromkeys(res["warnings"] + eff["warnings"]))
        return {
            "pair_id": f"{chg}+{cbl}",
            "charger_id": chg,
            "cable_id": cbl,
            "load_v": res["load_v"],
            "dc_i": res["dc_i"],
            "dc_w": eff["dc_w"],
            "v_drop_v": res["v_drop_v"],
            "loop_mohm": res["loop_mohm"],
            "wire_mohm": res["wire_mohm"],
            "cable_loss_w": res["cable_loss_w"],
            "grade": res["grade"],
            "ac_w": eff["ac_w"],
            "tare_w": eff["tare_w"],
            "net_ac_w": eff["net_ac_w"],
            "efficiency_pct": eff["efficiency_pct"],
            "conv_loss_w": eff["conv_loss_w"],
            "resistance": res,
            "efficiency": eff,
            "warnings": warnings,
        }

    @classmethod
    def summarizeCableResistance(
        cls,
        runs: Iterable[Mapping[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Aggregate loaded mOhm resistance and max V-drop per cable ID."""
        buckets: Dict[str, Dict[str, Any]] = {}
        for row in runs:
            if not isinstance(row, Mapping):
                continue
            cid = str(row.get("cable_id") or row.get("item_id") or "").strip()
            if not cid:
                continue
            mohm = cls._extractMohm(row)
            vdrop = cls._extractVdrop(row)
            grade = cls._extractGrade(row)
            if mohm is None and vdrop is None:
                continue
            bkt = buckets.setdefault(
                cid, {"mohms": [], "vdrops": [], "grades": [], "runs": 0}
            )
            bkt["runs"] += 1
            if mohm is not None:
                bkt["mohms"].append(mohm)
            if vdrop is not None:
                bkt["vdrops"].append(vdrop)
            if grade:
                bkt["grades"].append(grade)

        out: List[Dict[str, Any]] = []
        for cid in sorted(buckets):
            bkt = buckets[cid]
            ms = bkt["mohms"]
            vs = bkt["vdrops"]
            out.append({
                "cable_id": cid,
                "runs": bkt["runs"],
                "avg_mohm": round(sum(ms) / len(ms), 1) if ms else None,
                "min_mohm": round(min(ms), 1) if ms else None,
                "max_mohm": round(max(ms), 1) if ms else None,
                "max_vdrop_v": round(max(vs), 3) if vs else None,
                "worst_grade": cls._worstGrade(bkt["grades"]),
            })
        return out

    @classmethod
    def summarizePairEfficiency(
        cls,
        runs: Iterable[Mapping[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Aggregate AC-to-DC charger efficiency and V-drop per pair."""
        buckets: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for row in runs:
            if not isinstance(row, Mapping):
                continue
            chg = str(row.get("charger_id") or "").strip()
            cbl = str(row.get("cable_id") or "").strip()
            if not chg or not cbl:
                continue
            key = (chg, cbl)
            bkt = buckets.setdefault(
                key,
                {
                    "ac": [],
                    "dc": [],
                    "eff": [],
                    "loss": [],
                    "mohm": [],
                    "vdrop": [],
                    "runs": 0,
                },
            )
            bkt["runs"] += 1
            cls._appendOpt(bkt["ac"], row.get("net_ac_w"))
            cls._appendOpt(bkt["dc"], row.get("dc_w"))
            cls._appendOpt(bkt["eff"], row.get("efficiency_pct"))
            cls._appendOpt(bkt["loss"], row.get("conv_loss_w"))
            cls._appendOpt(bkt["mohm"], cls._extractMohm(row))
            cls._appendOpt(bkt["vdrop"], cls._extractVdrop(row))

        out: List[Dict[str, Any]] = []
        for chg, cbl in sorted(buckets):
            bkt = buckets[(chg, cbl)]
            out.append({
                "pair_id": f"{chg}+{cbl}",
                "charger_id": chg,
                "cable_id": cbl,
                "runs": bkt["runs"],
                "avg_ac_w": cls._meanOpt(bkt["ac"], 2),
                "avg_dc_w": cls._meanOpt(bkt["dc"], 2),
                "avg_eff_pct": cls._meanOpt(bkt["eff"], 1),
                "avg_loss_w": cls._meanOpt(bkt["loss"], 2),
                "avg_mohm": cls._meanOpt(bkt["mohm"], 1),
                "max_vdrop_v": (
                    round(max(bkt["vdrop"]), 3) if bkt["vdrop"] else None
                ),
            })
        return out

    @classmethod
    def _extractMohm(cls, row: Mapping[str, Any]) -> Optional[float]:
        """Extract loop_mohm from flat pair row or nested resistance/dc."""
        direct = cls._toFloat(row.get("loop_mohm"))
        if direct is not None:
            return direct
        res = row.get("resistance")
        if isinstance(res, Mapping):
            val = cls._toFloat(res.get("loop_mohm"))
            if val is not None:
                return val
        dc = row.get("dc")
        if isinstance(dc, Mapping):
            ohms = cls._toFloat(dc.get("loop_ohms"))
            if ohms is not None:
                return round(ohms * 1000.0, 2)
        return None

    @classmethod
    def _extractVdrop(cls, row: Mapping[str, Any]) -> Optional[float]:
        """Extract voltage drop in volts from flat or nested run dict."""
        for src in (row, row.get("resistance"), row.get("dc")):
            if isinstance(src, Mapping):
                for key in ("v_drop_v", "v_drop"):
                    val = cls._toFloat(src.get(key))
                    if val is not None:
                        return val
        return None

    @classmethod
    def _extractGrade(cls, row: Mapping[str, Any]) -> str:
        """Extract resistance grade string from flat or nested run dict."""
        for src in (row, row.get("resistance")):
            if isinstance(src, Mapping):
                val = str(src.get("grade") or "").strip().lower()
                if val in cls.GRADE_ORDER:
                    return val
        return ""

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
    def _roundOpt(
        cls,
        val: Optional[float],
        digits: int = 2,
    ) -> Optional[float]:
        """Round an optional float or return None."""
        return round(val, digits) if val is not None else None

    @classmethod
    def _appendOpt(cls, target: List[float], raw: Any) -> None:
        """Append numeric value to target list when convertible to float."""
        val = cls._toFloat(raw)
        if val is not None:
            target.append(val)

    @classmethod
    def _meanOpt(
        cls,
        vals: Sequence[float],
        digits: int = 2,
    ) -> Optional[float]:
        """Return rounded arithmetic mean or None when sequence is empty."""
        if not vals:
            return None
        return round(sum(vals) / len(vals), digits)

    @classmethod
    def _worstGrade(cls, grades: Sequence[str]) -> str:
        """Return the highest-severity resistance grade observed."""
        if not grades:
            return "unknown"
        return max(grades, key=lambda g: cls.GRADE_ORDER.get(g, 0))
