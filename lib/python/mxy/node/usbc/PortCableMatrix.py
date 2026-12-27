"""Multi-sample Cable x Port USB-C matrix sampler and anomaly classifier."""

import json
from pathlib import Path
import statistics
import time
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, TextIO

from mxy import node  # Paths
from .CableCatalog import CableCatalog
from .MacPdProbe import MacPdProbe
from .PowerMath import PowerMath


class PortCableMatrix:
    """Runs timed Cable x Port matrices and isolates sag, cable, and port faults."""

    DEFAULT_SAMPLES = 5
    DEFAULT_INTERVAL = 1.0
    SAG_WATT_RATIO = 0.25
    SAG_VOLT_DROP = 1.5
    FAULT_MIN_PEERS = 2
    FAULT_RATIO = 0.75
    HARD_FAULTS = ("link_downgraded", "pd_low", "emarker_flaky", "no_signal")

    def __init__(
        self,
        paths: Optional[node.Paths] = None,
        probe_fn: Optional[Callable[..., Dict[str, Any]]] = None,
        clock_fn: Optional[Callable[[], float]] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
        input_fn: Optional[Callable[[], str]] = None,
        out_stream: Optional[TextIO] = None,
        tz_name: Optional[str] = None,
    ) -> None:
        """Bind Paths, probe callable, clock, sleep, input, and stream seams."""
        self.paths = paths if paths is not None else node.Paths()
        self._probe_fn = (
            probe_fn if callable(probe_fn) else MacPdProbe().probe
        )
        self._clock_fn = clock_fn if callable(clock_fn) else time.time
        self._sleep_fn = sleep_fn if callable(sleep_fn) else time.sleep
        self._input_fn = input_fn if callable(input_fn) else input
        self._out_stream = out_stream
        self.tz_name = tz_name

    def matrixPath(self) -> Path:
        """Return node/data/usbc/matrix_runs.jsonl append-only ledger path."""
        return self.paths.usbcDir() / "matrix_runs.jsonl"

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
    def _stats(vals: Sequence[float]) -> Dict[str, Optional[float]]:
        """Return rounded min, median, and max statistics for numeric series."""
        if not vals:
            return {"min": None, "median": None, "max": None}
        return {
            "min": round(min(vals), 3),
            "median": round(float(statistics.median(vals)), 3),
            "max": round(max(vals), 3),
        }

    @classmethod
    def _extractProbe(cls, raw: Mapping[str, Any]) -> Dict[str, Any]:
        """Normalize one raw probe or fixture sample into flat numeric fields."""
        pd = raw.get("pd") or {}
        em = raw.get("emarker") or {}
        devs = list(raw.get("devices") or ())
        watts = cls._optFloat(
            raw.get("pd_w") if "pd_w" in raw else pd.get("watts")
        )
        volts = cls._optFloat(
            raw.get("voltage_v") if "voltage_v" in raw else pd.get("voltage_v")
        )
        amps = cls._optFloat(
            raw.get("current_a") if "current_a" in raw else pd.get("current_a")
        )
        if watts is None and volts is not None and amps is not None:
            watts = PowerMath.dcWatts(volts, amps)
        mbps = cls._optFloat(
            raw.get("speed_mbps")
            if "speed_mbps" in raw
            else raw.get("max_speed_mbps")
        )
        if mbps is None and devs:
            d_spds = [
                cls._optFloat(d.get("speed_mbps"))
                for d in devs
                if isinstance(d, Mapping)
            ]
            d_valid = [s for s in d_spds if s is not None]
            mbps = max(d_valid) if d_valid else None
        warns = [str(w) for w in (raw.get("warnings") or ())]
        dev_down = any(
            isinstance(d, Mapping) and bool(d.get("downgraded")) for d in devs
        )
        warn_down = any(w.startswith("downgraded_ssd") for w in warns)
        em_present = (
            bool(raw.get("emarker_present"))
            if "emarker_present" in raw
            else bool(em.get("present"))
        )
        em_max_w = cls._optFloat(
            raw.get("emarker_max_w")
            if "emarker_max_w" in raw
            else em.get("max_w")
        )
        return {
            "watts": watts,
            "voltage_v": volts,
            "current_a": amps,
            "emarker_present": em_present,
            "emarker_max_w": em_max_w,
            "speed_mbps": mbps,
            "downgraded": bool(raw.get("downgraded")) or dev_down or warn_down,
            "warnings": warns,
            "ts": raw.get("ts"),
            "iso": str(raw.get("iso") or ""),
        }

    @classmethod
    def _emarkerParity(cls, items: Sequence[Mapping[str, Any]]) -> str:
        """Classify E-Marker presence parity across samples in one cell."""
        if not items:
            return "absent"
        flags = [bool(it["emarker_present"]) for it in items]
        if not any(flags):
            return "absent"
        if not all(flags):
            return "intermittent"
        caps = {
            round(float(it["emarker_max_w"]), 1)
            for it in items
            if it.get("emarker_max_w") is not None
        }
        return "intermittent" if len(caps) > 1 else "consistent"

    @classmethod
    def _cellStatus(
        cls,
        n_samples: int,
        w_stat: Mapping[str, Optional[float]],
        v_stat: Mapping[str, Optional[float]],
        sag_count: int,
        down_count: int,
        em_parity: str,
        spd_stat: Mapping[str, Optional[float]],
        expected_w: Optional[float],
    ) -> str:
        """Assign deterministic cell health status from aggregated metrics."""
        has_pd = w_stat["max"] is not None or v_stat["max"] is not None
        has_lnk = spd_stat["max"] is not None
        if n_samples == 0 or (not has_pd and not has_lnk):
            return "no_signal"
        maj = max(1, (n_samples + 1) // 2)
        if down_count >= maj:
            return "link_downgraded"
        if (
            expected_w is not None
            and w_stat["max"] is not None
            and w_stat["max"] <= float(expected_w) * (1.0 - cls.SAG_WATT_RATIO)
        ):
            return "pd_low"
        if sag_count > 0 and sag_count < n_samples:
            return "transient_sag"
        if sag_count >= n_samples and has_pd:
            return "pd_low"
        if em_parity == "intermittent":
            return "emarker_flaky"
        if down_count > 0:
            return "link_downgraded"
        return "ok"

    @staticmethod
    def _shortSpeed(mbps: Optional[float]) -> str:
        """Format link speed in Mbps into a compact badge token."""
        if mbps is None:
            return ""
        if mbps >= 1000.0:
            gbps = mbps / 1000.0
            return f"{int(round(gbps))}G"
        return f"{int(round(mbps))}M"

    @classmethod
    def _cellBadge(cls, cell: Mapping[str, Any]) -> str:
        """Build a concise <=12-char cell badge for Cable x Port tables."""
        status = str(cell.get("status") or "ok")
        n = int(cell.get("samples", 0))
        med_w = cell.get("pd_w_median")
        med_spd = cell.get("speed_mbps_median")
        spd_tok = cls._shortSpeed(med_spd)
        if status == "transient_sag":
            return f"SAG:{int(cell.get('sag_count', 0))}/{n}"
        if status == "link_downgraded":
            return f"SLOW:{spd_tok or 'LNK'}"
        if status == "pd_low":
            w_s = f"{int(round(med_w))}W" if med_w is not None else "PD"
            return f"LOW:{w_s}"
        if status == "emarker_flaky":
            return "EM-FLAKY"
        if status == "no_signal":
            return "NO-SIG"
        parts: List[str] = []
        if med_w is not None:
            parts.append(f"{int(round(med_w))}W")
        if spd_tok:
            parts.append(spd_tok)
        return "/".join(parts) if parts else "OK"

    @classmethod
    def summarizeCell(
        cls,
        cable_id: str,
        port_id: str,
        host_id: str,
        raw_samples: Sequence[Mapping[str, Any]],
        expected_w: Optional[float] = None,
        expected_mbps: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Compute multi-sample PD, voltage, E-Marker, and link cell stats."""
        c_slug = CableCatalog.normalizeId(cable_id)
        p_slug = CableCatalog.normalizeId(port_id)
        h_slug = node.Paths.normalizeHost(host_id)
        items = [cls._extractProbe(s) for s in raw_samples]
        n = len(items)
        watts_s = [float(i["watts"]) for i in items if i["watts"] is not None]
        volts_s = [
            float(i["voltage_v"]) for i in items if i["voltage_v"] is not None
        ]
        spds_s = [
            float(i["speed_mbps"]) for i in items if i["speed_mbps"] is not None
        ]
        w_stat = cls._stats(watts_s)
        v_stat = cls._stats(volts_s)
        spd_stat = cls._stats(spds_s)
        v_spread = (
            round(v_stat["max"] - v_stat["min"], 3)
            if v_stat["max"] is not None and v_stat["min"] is not None
            else None
        )
        ref_w = max(
            [v for v in (expected_w, w_stat["max"]) if v is not None],
            default=None,
        )
        ref_v = v_stat["max"]
        sag_count = 0
        down_count = 0
        for it in items:
            w_val = it["watts"]
            v_val = it["voltage_v"]
            w_sag = (
                ref_w is not None
                and ref_w > 0.0
                and w_val is not None
                and w_val <= ref_w * (1.0 - cls.SAG_WATT_RATIO)
            )
            v_sag = (
                ref_v is not None
                and v_val is not None
                and (ref_v - v_val) >= cls.SAG_VOLT_DROP
            )
            if w_sag or v_sag:
                sag_count += 1
            spd_val = it["speed_mbps"]
            exp_down = (
                expected_mbps is not None
                and spd_val is not None
                and spd_val < float(expected_mbps) * 0.8
            )
            if it["downgraded"] or exp_down:
                down_count += 1
        em_parity = cls._emarkerParity(items)
        status = cls._cellStatus(
            n, w_stat, v_stat, sag_count, down_count, em_parity, spd_stat, expected_w
        )
        cell: Dict[str, Any] = {
            "cable_id": c_slug,
            "host_id": h_slug,
            "port_id": p_slug,
            "column_id": f"{h_slug}:{p_slug}",
            "samples": n,
            "pd_w_min": w_stat["min"],
            "pd_w_median": w_stat["median"],
            "pd_w_max": w_stat["max"],
            "v_min": v_stat["min"],
            "v_median": v_stat["median"],
            "v_max": v_stat["max"],
            "v_spread": v_spread,
            "v_stable": (v_spread < cls.SAG_VOLT_DROP) if v_spread is not None else None,
            "sag_count": sag_count,
            "emarker_parity": em_parity,
            "speed_mbps_min": spd_stat["min"],
            "speed_mbps_median": spd_stat["median"],
            "speed_mbps_max": spd_stat["max"],
            "link_tier": PowerMath.linkTier(spd_stat["median"]),
            "downgrade_count": down_count,
            "status": status,
        }
        cell["badge"] = cls._cellBadge(cell)
        return cell

    def sampleCell(
        self,
        cable_id: str,
        port_id: str,
        host_id: str = "",
        samples: int = DEFAULT_SAMPLES,
        interval_sec: float = DEFAULT_INTERVAL,
        device_match: str = "",
        expected_w: Optional[float] = None,
        expected_mbps: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Collect N timed probe samples for one (cable, host, port) cell."""
        count = max(1, int(samples))
        step = max(0.0, float(interval_sec))
        h_slug = (
            node.Paths.normalizeHost(host_id)
            if str(host_id or "").strip()
            else node.Paths.localHost()
        )
        raw_samples: List[Dict[str, Any]] = []
        for idx in range(count):
            snap = dict(self._probe_fn(device_match=device_match))
            stamp = node.Paths.stampNow(
                epoch=self._clock_fn(), tz_name=self.tz_name
            )
            snap["ts"] = stamp["ts"]
            snap["iso"] = stamp["iso"]
            snap["utc"] = stamp["utc"]
            raw_samples.append(snap)
            if idx + 1 < count and step > 0.0:
                self._sleep_fn(step)
        return self.summarizeCell(
            cable_id=cable_id,
            port_id=port_id,
            host_id=h_slug,
            raw_samples=raw_samples,
            expected_w=expected_w,
            expected_mbps=expected_mbps,
        )

    @classmethod
    def _parseFixtureDoc(
        cls,
        raw_text: str,
        expected_w: Optional[float],
        expected_mbps: Optional[float],
    ) -> Tuple[List[Dict[str, Any]], Optional[float], Optional[float]]:
        """Parse JSON or JSONL fixture text into summarized matrix cell dicts."""
        text = raw_text.strip()
        if not text:
            raise ValueError("Matrix fixture file is empty")
        try:
            doc = json.loads(text)
        except json.JSONDecodeError:
            doc = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
        eff_w = expected_w
        eff_mbps = expected_mbps
        if isinstance(doc, Mapping):
            if eff_w is None:
                eff_w = cls._optFloat(doc.get("expected_w"))
            if eff_mbps is None:
                eff_mbps = cls._optFloat(doc.get("expected_mbps"))
            raw_cells = doc.get("cells")
            if isinstance(raw_cells, list):
                cells = [
                    cls.summarizeCell(
                        cable_id=c["cable_id"],
                        port_id=c["port_id"],
                        host_id=c.get("host_id") or "local",
                        raw_samples=c.get("samples") or (),
                        expected_w=eff_w,
                        expected_mbps=eff_mbps,
                    )
                    for c in raw_cells
                ]
                return cells, eff_w, eff_mbps
            rows = doc.get("samples") or []
        elif isinstance(doc, list):
            rows = doc
        else:
            raise ValueError("Matrix fixture must be a JSON object or array")
        grouped: Dict[Tuple[str, str, str], List[Mapping[str, Any]]] = {}
        order: List[Tuple[str, str, str]] = []
        for entry in rows:
            if not isinstance(entry, Mapping):
                continue
            key = (
                CableCatalog.normalizeId(entry["cable_id"]),
                node.Paths.normalizeHost(entry.get("host_id") or "local"),
                CableCatalog.normalizeId(entry["port_id"]),
            )
            if key not in grouped:
                grouped[key] = []
                order.append(key)
            if isinstance(entry.get("samples"), list):
                grouped[key].extend(entry["samples"])
            else:
                grouped[key].append(entry)
        cells = [
            cls.summarizeCell(
                cable_id=cid,
                port_id=pid,
                host_id=hid,
                raw_samples=grouped[(cid, hid, pid)],
                expected_w=eff_w,
                expected_mbps=eff_mbps,
            )
            for cid, hid, pid in order
        ]
        return cells, eff_w, eff_mbps

    @classmethod
    def loadFixture(
        cls,
        fixture_path: str | Path,
        expected_w: Optional[float] = None,
        expected_mbps: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Load JSON or JSONL matrix fixture and classify Cable x Port faults."""
        path = Path(fixture_path).expanduser().resolve()
        if not path.is_file():
            raise ValueError(f"Matrix fixture not found: {path}")
        cells, eff_w, eff_mbps = cls._parseFixtureDoc(
            path.read_text(encoding="utf-8"),
            expected_w=expected_w,
            expected_mbps=expected_mbps,
        )
        return cls.classifyMatrix(
            cells,
            expected_w=eff_w,
            expected_mbps=eff_mbps,
            meta={"source": "fixture", "fixture_name": path.name},
        )

    def _promptCell(
        self, idx: int, total: int, cable_id: str, host_id: str, port_id: str
    ) -> str:
        """Prompt operator to connect one (cable, host, port) cell."""
        if self._out_stream is not None:
            msg = (
                f"[{idx}/{total}] Connect cable={cable_id} "
                f"port={host_id}:{port_id} (Enter=go, s=skip, q=quit): "
            )
            self._out_stream.write(msg)
            self._out_stream.flush()
        try:
            ans = str(self._input_fn() or "").strip().lower()
        except EOFError:
            return "q"
        if ans in ("q", "quit"):
            return "q"
        if ans in ("s", "skip"):
            return "s"
        return "go"

    def runWalk(
        self,
        cables: Iterable[str],
        ports: Iterable[str],
        host_id: str = "",
        samples: int = DEFAULT_SAMPLES,
        interval_sec: float = DEFAULT_INTERVAL,
        device_match: str = "",
        expected_w: Optional[float] = None,
        expected_mbps: Optional[float] = None,
        interactive: bool = True,
    ) -> Dict[str, Any]:
        """Walk Cable x Port combinations interactively or in batch mode."""
        c_list = [CableCatalog.normalizeId(c) for c in cables if str(c).strip()]
        p_list = [CableCatalog.normalizeId(p) for p in ports if str(p).strip()]
        if not c_list or not p_list:
            raise ValueError("runWalk requires at least one cable and one port")
        h_slug = (
            node.Paths.normalizeHost(host_id)
            if str(host_id or "").strip()
            else node.Paths.localHost()
        )
        cells: List[Dict[str, Any]] = []
        skipped: List[str] = []
        interrupted = False
        total = len(c_list) * len(p_list)
        step_idx = 0
        for cid in c_list:
            for pid in p_list:
                step_idx += 1
                if interactive:
                    action = self._promptCell(step_idx, total, cid, h_slug, pid)
                    if action == "q":
                        interrupted = True
                        break
                    if action == "s":
                        skipped.append(f"{cid}@{h_slug}:{pid}")
                        continue
                cells.append(
                    self.sampleCell(
                        cable_id=cid,
                        port_id=pid,
                        host_id=h_slug,
                        samples=samples,
                        interval_sec=interval_sec,
                        device_match=device_match,
                        expected_w=expected_w,
                        expected_mbps=expected_mbps,
                    )
                )
            if interrupted:
                break
        return self.classifyMatrix(
            cells,
            expected_w=expected_w,
            expected_mbps=expected_mbps,
            meta={
                "source": "walk",
                "interactive": bool(interactive),
                "host_id": h_slug,
                "samples_per_cell": max(1, int(samples)),
                "interrupted": interrupted,
                "skipped_cells": skipped,
            },
        )

    @classmethod
    def _findFaults(
        cls,
        cables: Sequence[str],
        columns: Sequence[str],
        grid: Mapping[str, Mapping[str, Dict[str, Any]]],
    ) -> List[Dict[str, Any]]:
        """Isolate column port faults, row cable faults, and transient sags."""
        findings: List[Dict[str, Any]] = []
        port_faults: set[str] = set()
        cable_faults: set[str] = set()
        for col in columns:
            col_cells = [grid[c][col] for c in cables if col in grid[c]]
            hard = [x for x in col_cells if x["status"] in cls.HARD_FAULTS]
            if len(col_cells) >= cls.FAULT_MIN_PEERS and (
                len(hard) / len(col_cells) >= cls.FAULT_RATIO
            ):
                peer_pass = any(
                    grid[x["cable_id"]][oc]["status"] in ("ok", "transient_sag")
                    for x in hard
                    for oc in grid[x["cable_id"]]
                    if oc != col
                )
                if peer_pass or len(columns) == 1:
                    port_faults.add(col)
                    findings.append(
                        {
                            "kind": "port_fault",
                            "scope": "column",
                            "target": col,
                            "detail": (
                                f"{len(hard)}/{len(col_cells)} cables failed "
                                f"on {col}"
                            ),
                        }
                    )
        for cid in cables:
            row_cells = [grid[cid][col] for col in columns if col in grid[cid]]
            hard = [x for x in row_cells if x["status"] in cls.HARD_FAULTS]
            if len(row_cells) >= cls.FAULT_MIN_PEERS and (
                len(hard) / len(row_cells) >= cls.FAULT_RATIO
            ):
                peer_pass = any(
                    grid[oc][x["column_id"]]["status"] in ("ok", "transient_sag")
                    for x in hard
                    for oc in cables
                    if oc != cid and x["column_id"] in grid[oc]
                )
                if peer_pass or len(cables) == 1:
                    cable_faults.add(cid)
                    reasons = sorted({x["status"] for x in hard})
                    findings.append(
                        {
                            "kind": "cable_fault",
                            "scope": "row",
                            "target": cid,
                            "detail": (
                                f"{len(hard)}/{len(row_cells)} ports failed "
                                f"({','.join(reasons)})"
                            ),
                        }
                    )
        for cid in cables:
            for col in columns:
                cell = grid[cid].get(col)
                if cell is None:
                    continue
                if cell["status"] == "transient_sag":
                    findings.append(
                        {
                            "kind": "transient_sag",
                            "scope": "cell",
                            "target": f"{cid}@{col}",
                            "detail": (
                                f"{cell['sag_count']}/{cell['samples']} sag "
                                f"min={cell['pd_w_min']}W/{cell['v_min']}V "
                                f"med={cell['pd_w_median']}W/{cell['v_median']}V"
                            ),
                        }
                    )
                elif (
                    cell["status"] in cls.HARD_FAULTS
                    and cid not in cable_faults
                    and col not in port_faults
                ):
                    findings.append(
                        {
                            "kind": "cell_fault",
                            "scope": "cell",
                            "target": f"{cid}@{col}",
                            "detail": f"isolated {cell['status']} ({cell['badge']})",
                        }
                    )
        return findings

    @classmethod
    def classifyMatrix(
        cls,
        cells: Sequence[Mapping[str, Any]],
        expected_w: Optional[float] = None,
        expected_mbps: Optional[float] = None,
        meta: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Build Cable x Port matrix grid and classify row, column, and sag faults."""
        cables: List[str] = []
        columns: List[str] = []
        grid: Dict[str, Dict[str, Dict[str, Any]]] = {}
        norm_cells: List[Dict[str, Any]] = []
        for raw in cells:
            cell = dict(raw)
            cid = str(cell["cable_id"])
            col = str(cell.get("column_id") or f"{cell['host_id']}:{cell['port_id']}")
            cell["column_id"] = col
            if cid not in cables:
                cables.append(cid)
            if col not in columns:
                columns.append(col)
            grid.setdefault(cid, {})[col] = cell
            norm_cells.append(cell)
        findings = cls._findFaults(cables, columns, grid)
        cable_f = [f["target"] for f in findings if f["kind"] == "cable_fault"]
        port_f = [f["target"] for f in findings if f["kind"] == "port_fault"]
        sag_f = [f["target"] for f in findings if f["kind"] == "transient_sag"]
        verdict = "clean"
        if cable_f or port_f:
            verdict = "hardware_fault"
        elif any(f["kind"] == "cell_fault" for f in findings):
            verdict = "cell_fault"
        elif sag_f:
            verdict = "transient_sag"
        return {
            "cables": cables,
            "columns": columns,
            "cells": norm_cells,
            "grid": grid,
            "findings": findings,
            "expected_w": expected_w,
            "expected_mbps": expected_mbps,
            "meta": dict(meta or {}),
            "summary": {
                "total_cells": len(norm_cells),
                "ok_cells": sum(1 for c in norm_cells if c["status"] == "ok"),
                "transient_sag_cells": len(sag_f),
                "cable_faults": cable_f,
                "port_faults": port_f,
                "verdict": verdict,
            },
        }

    def saveRun(self, report: Mapping[str, Any]) -> Dict[str, Any]:
        """Append one timestamped matrix report to node/data/usbc/matrix_runs.jsonl."""
        stamp = node.Paths.stampNow(
            epoch=self._clock_fn(), tz_name=self.tz_name
        )
        record = dict(report)
        record["ts"] = stamp["ts"]
        record["iso"] = stamp["iso"]
        record["utc"] = stamp["utc"]
        out_path = self.matrixPath()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        with out_path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line + "\n")
        return {
            "record": record,
            "matrix_rel": self.paths.formatRel(out_path),
        }
