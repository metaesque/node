"""Orchestrates USB-C cable/charger benchmarks across PD, Kasa, and storage."""

import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, TextIO

from mxy import node  # Paths
from .CableCatalog import CableCatalog
from .KasaMeter import KasaMeter
from .MacPdProbe import MacPdProbe
from .PinContinuityProfile import PinContinuityProfile
from .PortCableMatrix import PortCableMatrix
from .PowerEfficiencyCalc import PowerEfficiencyCalc
from .PowerMath import PowerMath
from .StorageBench import StorageBench
from .UsbcWatch import UsbcWatch


class BenchRunner:
    """Coordinates USB-C registration, taring, probing, benchmarks, and reports."""

    def __init__(
        self,
        paths: Optional[node.Paths] = None,
        catalog: Optional[CableCatalog] = None,
        pd_probe: Optional[MacPdProbe] = None,
        storage_bench: Optional[StorageBench] = None,
        kasa_factory: Optional[Callable[..., KasaMeter]] = None,
        tz_name: Optional[str] = None,
        clock_fn: Optional[Callable[[], float]] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
    ) -> None:
        """Bind Paths, CableCatalog, collectors, clock, and sleep seams."""
        self.paths = paths if paths is not None else node.Paths()
        self.tz_name = tz_name
        self._clock_fn = clock_fn if callable(clock_fn) else time.time
        self._sleep_fn = sleep_fn if callable(sleep_fn) else time.sleep
        self.catalog = (
            catalog
            if catalog is not None
            else CableCatalog(
                paths=self.paths, tz_name=tz_name, clock_fn=self._clock_fn
            )
        )
        self.pd_probe = pd_probe if pd_probe is not None else MacPdProbe()
        self.storage_bench = (
            storage_bench if storage_bench is not None else StorageBench()
        )
        self._kasa_factory = kasa_factory if callable(kasa_factory) else KasaMeter

    def _buildMeter(
        self,
        kasa_host: str = "",
        kasa_port: int = KasaMeter.DEFAULT_PORT,
        mock_watts: Optional[float] = None,
        mock_series: Optional[Sequence[float]] = None,
    ) -> Optional[KasaMeter]:
        """Construct a KasaMeter when host or mock wattage is configured."""
        host_s = str(kasa_host or "").strip()
        if not host_s and mock_watts is None and not mock_series:
            return None
        return self._kasa_factory(
            host=host_s,
            port=int(kasa_port),
            clock_fn=self._clock_fn,
            mock_watts=mock_watts,
            mock_series=mock_series,
        )

    def _resolveTare(
        self, outlet: int | str, tare_w: Optional[float]
    ) -> float:
        """Return explicit tare_w or cached catalog baseline for outlet."""
        if tare_w is not None:
            return float(tare_w)
        cached = self.catalog.loadTare(outlet)
        return float(cached["tare_w"]) if cached else 0.0

    def registerItem(
        self,
        item_id: str,
        kind: str = "cable",
        label: str = "",
        brand: str = "",
        length_m: Optional[float] = None,
        claimed_w: Optional[float] = None,
        claimed_gbps: Optional[float] = None,
        notes: str = "",
    ) -> Dict[str, Any]:
        """Register or update a cable or charger in CableCatalog."""
        item = self.catalog.upsertItem(
            item_id=item_id,
            kind=kind,
            label=label,
            brand=brand,
            length_m=length_m,
            claimed_w=claimed_w,
            claimed_gbps=claimed_gbps,
            notes=notes,
        )
        return {
            "item": item,
            "catalog_rel": self.paths.formatRel(self.catalog.catalogPath()),
        }

    def tareOutlet(
        self,
        outlet: int | str = 0,
        kasa_host: str = "",
        kasa_port: int = KasaMeter.DEFAULT_PORT,
        samples: int = 5,
        interval_sec: float = 0.25,
        mock_watts: Optional[float] = None,
        mock_series: Optional[Sequence[float]] = None,
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Measure idle AC baseline watts on a Kasa outlet and optionally save."""
        meter = self._buildMeter(
            kasa_host=kasa_host,
            kasa_port=kasa_port,
            mock_watts=mock_watts,
            mock_series=mock_series,
        )
        if meter is None:
            raise ValueError(
                "tareOutlet requires kasa_host, mock_watts, or mock_series"
            )
        tare = meter.tareBaseline(
            outlet=outlet, samples=samples, interval_sec=interval_sec
        )
        if persist:
            self.catalog.saveTare(outlet, tare)
        return {
            "tare": tare,
            "persisted": bool(persist),
            "catalog_rel": self.paths.formatRel(self.catalog.catalogPath()),
        }

    def probeLive(self, device_match: str = "") -> Dict[str, Any]:
        """Run one macOS USB-PD, E-Marker, and USB link-speed probe."""
        probe = self.pd_probe.probe(device_match=device_match)
        stamp = node.Paths.stampNow(
            epoch=self._clock_fn(), tz_name=self.tz_name
        )
        out = dict(probe)
        out["ts"] = stamp["ts"]
        out["iso"] = stamp["iso"]
        out["utc"] = stamp["utc"]
        return out

    def watchLive(
        self,
        interval_sec: float = UsbcWatch.DEFAULT_INTERVAL_SEC,
        count: int = 0,
        device_match: str = "",
        drop_v_threshold: float = UsbcWatch.DEFAULT_DROP_V,
        outlet: int | str = 0,
        kasa_host: str = "",
        kasa_port: int = KasaMeter.DEFAULT_PORT,
        tare_w: Optional[float] = None,
        mock_watts: Optional[float] = None,
        mock_series: Optional[Sequence[float]] = None,
        out_stream: Optional[TextIO] = None,
        quiet: bool = False,
        json_mode: bool = False,
    ) -> Dict[str, Any]:
        """Continuously watch live USB-C PD, V-drop deltas, and optional AC."""
        meter = self._buildMeter(
            kasa_host=kasa_host,
            kasa_port=kasa_port,
            mock_watts=mock_watts,
            mock_series=mock_series,
        )
        eff_tare = (
            self._resolveTare(outlet, tare_w) if meter is not None else 0.0
        )
        watcher = UsbcWatch(
            probe_fn=self.pd_probe.probe,
            clock_fn=self._clock_fn,
            sleep_fn=self._sleep_fn,
            kasa_meter=meter,
            tz_name=self.tz_name,
        )
        return watcher.watch(
            interval_sec=interval_sec,
            count=count,
            device_match=device_match,
            drop_v_threshold=drop_v_threshold,
            outlet=outlet,
            tare_w=eff_tare,
            out_stream=out_stream,
            quiet=quiet,
            json_mode=json_mode,
        )

    def _pollAc(
        self,
        outlet: int | str,
        kasa_host: str,
        kasa_port: int,
        tare_w: Optional[float],
        samples: int,
        interval_sec: float,
        mock_watts: Optional[float],
        mock_series: Optional[Sequence[float]],
    ) -> Optional[Dict[str, Any]]:
        """Poll tared AC outlet watts if Kasa host or mock feed is configured."""
        meter = self._buildMeter(
            kasa_host=kasa_host,
            kasa_port=kasa_port,
            mock_watts=mock_watts,
            mock_series=mock_series,
        )
        if meter is None:
            return None
        eff_tare = self._resolveTare(outlet, tare_w)
        return meter.pollDelta(
            outlet=outlet,
            tare_w=eff_tare,
            samples=samples,
            interval_sec=interval_sec,
        )

    def _finalizeBench(
        self,
        item_id: str,
        kind: str,
        payload: Dict[str, Any],
        persist: bool,
    ) -> Dict[str, Any]:
        """Persist or stamp one completed benchmark payload with receipts."""
        if persist:
            rec = self.catalog.recordRun(item_id, payload, kind=kind)
            item = self.catalog.getItem(rec["item_id"])
        else:
            stamp = node.Paths.stampNow(
                epoch=self._clock_fn(), tz_name=self.tz_name
            )
            rec = dict(payload)
            rec["item_id"] = CableCatalog.normalizeId(item_id)
            rec["ts"] = stamp["ts"]
            rec["iso"] = stamp["iso"]
            rec["utc"] = stamp["utc"]
            item = self.catalog.getItem(rec["item_id"])
        return {
            "record": rec,
            "item": item,
            "persisted": bool(persist),
            "runs_rel": self.paths.formatRel(self.catalog.runsPath()),
            "catalog_rel": self.paths.formatRel(self.catalog.catalogPath()),
        }

    def runBench(
        self,
        item_id: str,
        kind: str = "cable",
        outlet: int | str = 0,
        kasa_host: str = "",
        kasa_port: int = KasaMeter.DEFAULT_PORT,
        tare_w: Optional[float] = None,
        samples: int = 5,
        interval_sec: float = 0.25,
        mock_watts: Optional[float] = None,
        mock_series: Optional[Sequence[float]] = None,
        device_match: str = "",
        volume_dir: str = "",
        size_mb: int = StorageBench.DEFAULT_SIZE_MB,
        allow_any_path: bool = False,
        dc_v: Optional[float] = None,
        dc_i: Optional[float] = None,
        src_v: Optional[float] = None,
        load_v: Optional[float] = None,
        notes: str = "",
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Run combined USB-PD, AC, storage, and DC math benchmark for item."""
        probe = self.pd_probe.probe(device_match=device_match)
        ac_res = self._pollAc(
            outlet=outlet,
            kasa_host=kasa_host,
            kasa_port=kasa_port,
            tare_w=tare_w,
            samples=samples,
            interval_sec=interval_sec,
            mock_watts=mock_watts,
            mock_series=mock_series,
        )
        stor_res = (
            self.storage_bench.run(
                volume_dir, size_mb=size_mb, allow_any_path=allow_any_path
            )
            if str(volume_dir or "").strip()
            else None
        )
        pd_dict = probe.get("pd") or {}
        em_dict = probe.get("emarker") or {}
        pd_w = pd_dict.get("watts")
        eff_pd_w = pd_w if pd_w is not None else em_dict.get("max_w")
        math_res = PowerMath.evaluate(
            net_ac_w=ac_res.get("net_w") if ac_res else None,
            dc_v=dc_v,
            dc_i=dc_i,
            src_v=src_v,
            load_v=load_v,
            pd_w=eff_pd_w,
            speed_mbps=probe.get("max_speed_mbps"),
        )
        warnings: List[str] = list(probe.get("warnings") or ()) + list(
            math_res.get("warnings") or ()
        )
        payload: Dict[str, Any] = {
            "kind": str(kind or "cable").strip().lower(),
            "supported": bool(probe.get("supported", False)),
            "pd": pd_dict,
            "emarker": em_dict,
            "max_speed_mbps": probe.get("max_speed_mbps"),
            "device_count": len(probe.get("devices") or ()),
            "ac": ac_res,
            "storage": stor_res,
            "dc_input": {
                "dc_v": dc_v,
                "dc_i": dc_i,
                "src_v": src_v,
                "load_v": load_v,
            },
            "math": math_res,
            "notes": str(notes or "").strip(),
            "warnings": warnings,
        }
        return self._finalizeBench(item_id, kind, payload, persist)

    def scorecard(self, kind: str = "") -> Dict[str, Any]:
        """Return aggregated scorecard rows across cataloged USB-C items."""
        return {
            "kind": str(kind or "").strip().lower() or "all",
            "rows": self.catalog.buildScorecard(kind=kind),
            "catalog_rel": self.paths.formatRel(self.catalog.catalogPath()),
        }

    def history(self, item_id: str = "", limit: int = 20) -> Dict[str, Any]:
        """Return recent timestamped benchmark run records from runs.jsonl."""
        runs = list(self.catalog.iterRuns(item_id=item_id, limit=limit))
        return {
            "item_id": str(item_id or "").strip(),
            "runs": runs,
            "runs_rel": self.paths.formatRel(self.catalog.runsPath()),
        }

    def recordPinout(
        self,
        cable_id: str,
        preset: str = "",
        lit_pins: Optional[Iterable[str]] = None,
        missing_pins: Optional[Iterable[str]] = None,
        short_pins: Optional[Iterable[str]] = None,
        shield_ok: Optional[bool] = None,
        notes: str = "",
        run_probe: bool = False,
        device_match: str = "",
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Record Treedix 24-LED pinout and optional SSD link cross-check."""
        slug = CableCatalog.normalizeId(cable_id)
        stamp = node.Paths.stampNow(
            epoch=self._clock_fn(), tz_name=self.tz_name
        )
        profile = PinContinuityProfile.buildProfile(
            cable_id=slug,
            preset=preset,
            lit_pins=lit_pins,
            missing_pins=missing_pins,
            short_pins=short_pins,
            shield_ok=shield_ok,
            notes=notes,
            recorded_at=stamp["iso"],
        )
        probe_res: Optional[Dict[str, Any]] = None
        xchk: Optional[Dict[str, Any]] = None
        if run_probe:
            probe_res = self.pd_probe.probe(device_match=device_match)
            xchk = PinContinuityProfile.crossCheckLink(
                profile, probe_res, device_match=device_match
            )
            profile["last_crosscheck"] = xchk
        if persist:
            self.catalog.savePinout(slug, profile)
        return {
            "profile": profile,
            "crosscheck": xchk,
            "probe": probe_res,
            "persisted": bool(persist),
            "catalog_rel": self.paths.formatRel(self.catalog.catalogPath()),
        }

    def _resolvePairAc(
        self,
        outlet: int | str,
        kasa_host: str,
        kasa_port: int,
        ac_w: Optional[float],
        tare_w: Optional[float],
        net_ac_w: Optional[float],
        samples: int,
        interval_sec: float,
        mock_watts: Optional[float],
        mock_series: Optional[Sequence[float]],
    ) -> Dict[str, Any]:
        """Resolve Kasa HS300 AC watts, cached tare, and net AC input."""
        ac_res = self._pollAc(
            outlet=outlet,
            kasa_host=kasa_host,
            kasa_port=kasa_port,
            tare_w=tare_w,
            samples=samples,
            interval_sec=interval_sec,
            mock_watts=mock_watts,
            mock_series=mock_series,
        )
        if ac_res is not None:
            raw_ac = (
                ac_res.get("gross_w")
                if ac_res.get("gross_w") is not None
                else ac_res.get("avg_w")
            )
            return {
                "ac_res": ac_res,
                "ac_w": raw_ac,
                "tare_w": ac_res.get("tare_w"),
                "net_ac_w": ac_res.get("net_w"),
            }
        eff_tare = tare_w
        if eff_tare is None and ac_w is not None and net_ac_w is None:
            cached = self.catalog.loadTare(outlet)
            if cached is not None:
                eff_tare = float(cached["tare_w"])
        return {
            "ac_res": None,
            "ac_w": ac_w,
            "tare_w": eff_tare,
            "net_ac_w": net_ac_w,
        }

    def runPair(
        self,
        charger_id: str,
        cable_id: str,
        load_v: float,
        dc_i: float,
        src_v: Optional[float] = None,
        idle_v: Optional[float] = None,
        ac_w: Optional[float] = None,
        tare_w: Optional[float] = None,
        net_ac_w: Optional[float] = None,
        outlet: int | str = 0,
        kasa_host: str = "",
        kasa_port: int = KasaMeter.DEFAULT_PORT,
        samples: int = 5,
        interval_sec: float = 0.25,
        mock_watts: Optional[float] = None,
        mock_series: Optional[Sequence[float]] = None,
        run_probe: bool = False,
        device_match: str = "",
        notes: str = "",
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Run paired charger+cable DC drop and tared AC-to-DC benchmark."""
        chg_slug = CableCatalog.normalizeId(charger_id)
        cbl_slug = CableCatalog.normalizeId(cable_id)
        ac_ctx = self._resolvePairAc(
            outlet=outlet,
            kasa_host=kasa_host,
            kasa_port=kasa_port,
            ac_w=ac_w,
            tare_w=tare_w,
            net_ac_w=net_ac_w,
            samples=samples,
            interval_sec=interval_sec,
            mock_watts=mock_watts,
            mock_series=mock_series,
        )
        ev = PowerEfficiencyCalc.evaluatePair(
            charger_id=chg_slug,
            cable_id=cbl_slug,
            load_v=load_v,
            dc_i=dc_i,
            src_v=src_v,
            idle_v=idle_v,
            ac_w=ac_ctx["ac_w"],
            tare_w=ac_ctx["tare_w"],
            net_ac_w=ac_ctx["net_ac_w"],
        )
        probe_res: Optional[Dict[str, Any]] = None
        xchk: Optional[Dict[str, Any]] = None
        if run_probe:
            probe_res = self.pd_probe.probe(device_match=device_match)
            pin_prof = self.catalog.getPinout(cbl_slug)
            if pin_prof is not None:
                xchk = PinContinuityProfile.crossCheckLink(
                    pin_prof, probe_res, device_match=device_match
                )
        payload: Dict[str, Any] = dict(ev)
        payload["run_kind"] = "pair"
        payload["kind"] = "cable"
        payload["ac"] = ac_ctx["ac_res"]
        payload["crosscheck"] = xchk
        payload["notes"] = str(notes or "").strip()
        payload["math"] = {
            "dc_w": ev["dc_w"],
            "ac_dc_eta": ev["efficiency"]["efficiency_ratio"],
            "loop_ohm": ev["resistance"]["loop_ohms"],
            "v_drop": ev["v_drop_v"],
        }
        fin = self._finalizeBench(cbl_slug, "cable", payload, persist)
        fin["evaluation"] = ev
        fin["crosscheck"] = xchk
        fin["probe"] = probe_res
        return fin

    def _buildCableReportRows(
        self,
        cable_filter: str,
        runs: Sequence[Dict[str, Any]],
        probe_res: Optional[Dict[str, Any]],
        device_match: str,
    ) -> List[Dict[str, Any]]:
        """Join catalog cables, pinouts, link cross-checks, and mOhm stats."""
        res_by_id = {
            r["cable_id"]: r
            for r in PowerEfficiencyCalc.summarizeCableResistance(runs)
        }
        cable_ids = {
            item["id"] for item in self.catalog.listItems(kind="cable")
        }
        cable_ids.update(res_by_id.keys())
        if cable_filter:
            cable_ids = {cid for cid in cable_ids if cid == cable_filter}

        rows: List[Dict[str, Any]] = []
        for cid in sorted(cable_ids):
            pin = self.catalog.getPinout(cid)
            res = res_by_id.get(cid) or {}
            xchk = None
            if pin is not None and probe_res is not None:
                xchk = PinContinuityProfile.crossCheckLink(
                    pin, probe_res, device_match=device_match
                )
            elif pin is not None:
                xchk = pin.get("last_crosscheck")
            rows.append(
                {
                    "cable_id": cid,
                    "pin_class": (pin or {}).get("pin_class") or "untested",
                    "ss_lanes": (pin or {}).get("ss_lanes"),
                    "link_mbps": (xchk or {}).get("speed_mbps"),
                    "verdict": (xchk or {}).get("verdict") or "",
                    "avg_mohm": res.get("avg_mohm"),
                    "max_vdrop_v": res.get("max_vdrop_v"),
                    "grade": res.get("worst_grade") or "unknown",
                    "runs": int(res.get("runs", 0)),
                }
            )
        return rows

    def buildReport(
        self,
        cable_id: str = "",
        charger_id: str = "",
        run_probe: bool = False,
        device_match: str = "",
    ) -> Dict[str, Any]:
        """Build combined cable continuity, mOhm, and pair efficiency report."""
        cbl_filt = CableCatalog.normalizeId(cable_id) if cable_id else ""
        chg_filt = CableCatalog.normalizeId(charger_id) if charger_id else ""
        runs = list(self.catalog.iterRuns())
        probe_res = (
            self.pd_probe.probe(device_match=device_match)
            if run_probe
            else None
        )
        cable_rows = self._buildCableReportRows(
            cbl_filt, runs, probe_res, device_match
        )
        pair_rows = PowerEfficiencyCalc.summarizePairEfficiency(runs)
        if cbl_filt:
            pair_rows = [r for r in pair_rows if r["cable_id"] == cbl_filt]
        if chg_filt:
            pair_rows = [r for r in pair_rows if r["charger_id"] == chg_filt]
        return {
            "cables": cable_rows,
            "pairs": pair_rows,
            "probe": probe_res,
            "catalog_rel": self.paths.formatRel(self.catalog.catalogPath()),
            "runs_rel": self.paths.formatRel(self.catalog.runsPath()),
        }

    def runMatrix(
        self,
        cables: Optional[Iterable[str]] = None,
        ports: Optional[Iterable[str]] = None,
        host_id: str = "",
        samples: int = PortCableMatrix.DEFAULT_SAMPLES,
        interval_sec: float = PortCableMatrix.DEFAULT_INTERVAL,
        device_match: str = "",
        expected_w: Optional[float] = None,
        expected_mbps: Optional[float] = None,
        fixture_path: str = "",
        interactive: bool = True,
        input_fn: Optional[Callable[[], str]] = None,
        out_stream: Optional[TextIO] = None,
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Run or load a multi-sample Cable x Port matrix and optionally persist."""
        matrix = PortCableMatrix(
            paths=self.paths,
            probe_fn=self.pd_probe.probe,
            clock_fn=self._clock_fn,
            sleep_fn=self._sleep_fn,
            input_fn=input_fn,
            out_stream=out_stream,
            tz_name=self.tz_name,
        )
        if str(fixture_path or "").strip():
            report = PortCableMatrix.loadFixture(
                fixture_path,
                expected_w=expected_w,
                expected_mbps=expected_mbps,
            )
        else:
            c_list = (
                list(cables)
                if cables is not None
                else [item["id"] for item in self.catalog.listItems(kind="cable")]
            )
            p_list = (
                list(ports) if ports is not None else ["port-1", "port-2"]
            )
            report = matrix.runWalk(
                cables=c_list,
                ports=p_list,
                host_id=host_id,
                samples=samples,
                interval_sec=interval_sec,
                device_match=device_match,
                expected_w=expected_w,
                expected_mbps=expected_mbps,
                interactive=interactive,
            )
        saved = matrix.saveRun(report) if persist else None
        return {
            "report": report,
            "record": saved["record"] if saved else None,
            "persisted": bool(persist),
            "matrix_rel": (
                saved["matrix_rel"]
                if saved
                else self.paths.formatRel(matrix.matrixPath())
            ),
        }
