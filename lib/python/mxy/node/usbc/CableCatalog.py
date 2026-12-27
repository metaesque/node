"""Persistent USB-C cable/charger catalog and append-only benchmark ledger."""

import json
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional

_COMMON_LIB = Path(__file__).resolve().parents[6] / "core" / "lib" / "python"
if _COMMON_LIB.is_dir() and str(_COMMON_LIB) not in sys.path:
    sys.path.insert(0, str(_COMMON_LIB))

from mxy.core import workspace  # noqa: E402  # AtomicFileWriter
from mxy import node  # noqa: E402  # Paths


class CableCatalog:
    """Persists USB-C cable/charger metadata, tare state, and benchmark runs."""

    SCHEMA_VERSION = 1
    VALID_KINDS = ("cable", "charger")
    _ID_UNSAFE_RE = re.compile(r"[^a-z0-9_.-]+")

    def __init__(
        self,
        paths: Optional[node.Paths] = None,
        tz_name: Optional[str] = None,
        clock_fn: Optional[Callable[[], float]] = None,
    ) -> None:
        """Bind node.Paths, timezone, and clock seam without Path.cwd()."""
        self.paths = paths if paths is not None else node.Paths()
        self.tz_name = tz_name
        self._clock_fn = clock_fn if callable(clock_fn) else time.time

    def catalogPath(self) -> Path:
        """Return node/data/usbc/catalog.json path."""
        return self.paths.usbcDir() / "catalog.json"

    def runsPath(self) -> Path:
        """Return node/data/usbc/runs.jsonl append-only ledger path."""
        return self.paths.usbcDir() / "runs.jsonl"

    @classmethod
    def normalizeId(cls, raw_id: Any) -> str:
        """Normalize an item slug into a safe lowercase identifier."""
        clean = str(raw_id or "").strip().lower()
        clean = cls._ID_UNSAFE_RE.sub("-", clean).strip(".-_")
        if not clean:
            raise ValueError(f"Invalid item identifier: {raw_id!r}")
        return clean

    def _loadDoc(self) -> Dict[str, Any]:
        """Load catalog.json or return an empty schema v1 document."""
        path = self.catalogPath()
        empty = {
            "schema_version": self.SCHEMA_VERSION,
            "items": {},
            "tare": {},
            "pinouts": {},
        }
        if not path.is_file():
            return empty
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return empty
        raw.setdefault("schema_version", self.SCHEMA_VERSION)
        raw.setdefault("items", {})
        raw.setdefault("tare", {})
        raw.setdefault("pinouts", {})
        return raw

    def _saveDoc(self, doc: Mapping[str, Any]) -> Path:
        """Atomically persist catalog.json via workspace.AtomicFileWriter."""
        path = self.catalogPath()
        path.parent.mkdir(parents=True, exist_ok=True)
        workspace.AtomicFileWriter.writeJsonAtomic(path, doc, indent=2)
        return path

    def upsertItem(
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
        """Create or update a cable or charger entry in catalog.json."""
        slug = self.normalizeId(item_id)
        norm_kind = str(kind or "cable").strip().lower()
        if norm_kind not in self.VALID_KINDS:
            raise ValueError(
                f"kind must be one of {self.VALID_KINDS}, got {kind!r}"
            )
        doc = self._loadDoc()
        stamp = node.Paths.stampNow(
            epoch=self._clock_fn(), tz_name=self.tz_name
        )
        prev = dict(doc["items"].get(slug) or {})
        item: Dict[str, Any] = {
            "id": slug,
            "kind": norm_kind,
            "label": str(label or prev.get("label") or slug).strip(),
            "brand": str(brand if brand != "" else prev.get("brand", "")).strip(),
            "length_m": (
                round(float(length_m), 3)
                if length_m is not None
                else prev.get("length_m")
            ),
            "claimed_w": (
                round(float(claimed_w), 2)
                if claimed_w is not None
                else prev.get("claimed_w")
            ),
            "claimed_gbps": (
                round(float(claimed_gbps), 2)
                if claimed_gbps is not None
                else prev.get("claimed_gbps")
            ),
            "notes": str(notes if notes != "" else prev.get("notes", "")).strip(),
            "created_iso": prev.get("created_iso") or stamp["iso"],
            "updated_iso": stamp["iso"],
            "rollup": dict(prev.get("rollup") or {}),
        }
        doc["items"][slug] = item
        self._saveDoc(doc)
        return item

    def getItem(self, item_id: str) -> Optional[Dict[str, Any]]:
        """Return stored catalog record for item_id, or None when absent."""
        slug = self.normalizeId(item_id)
        doc = self._loadDoc()
        item = doc["items"].get(slug)
        return dict(item) if isinstance(item, dict) else None

    def listItems(self, kind: str = "") -> List[Dict[str, Any]]:
        """Return sorted catalog entries optionally filtered by kind."""
        doc = self._loadDoc()
        filt = str(kind or "").strip().lower()
        out: List[Dict[str, Any]] = []
        for slug in sorted(doc["items"].keys()):
            item = doc["items"][slug]
            if filt and item.get("kind") != filt:
                continue
            out.append(dict(item))
        return out

    def saveTare(self, outlet: int | str, tare_rec: Mapping[str, Any]) -> Path:
        """Persist latest Kasa outlet tare baseline into catalog.json."""
        doc = self._loadDoc()
        key = str(outlet)
        doc["tare"][key] = dict(tare_rec)
        return self._saveDoc(doc)

    def loadTare(self, outlet: int | str) -> Optional[Dict[str, Any]]:
        """Load cached Kasa outlet tare baseline from catalog.json, or None."""
        doc = self._loadDoc()
        rec = doc["tare"].get(str(outlet))
        return dict(rec) if isinstance(rec, dict) else None

    def savePinout(
        self,
        cable_id: str,
        profile: Mapping[str, Any],
    ) -> Path:
        """Persist Treedix pin continuity profile for cable_id."""
        slug = self.normalizeId(cable_id)
        doc = self._loadDoc()
        stamp = node.Paths.stampNow(
            epoch=self._clock_fn(), tz_name=self.tz_name
        )
        stored = dict(profile)
        stored["cable_id"] = slug
        if not stored.get("recorded_at"):
            stored["recorded_at"] = stamp["iso"]
        doc["pinouts"][slug] = stored
        item = doc["items"].get(slug)
        if item is None:
            item = self._blankItem(slug, "cable", stamp["iso"])
        item["updated_iso"] = stamp["iso"]
        item["pin_class"] = stored.get("pin_class", "")
        doc["items"][slug] = item
        return self._saveDoc(doc)

    def getPinout(self, cable_id: str) -> Optional[Dict[str, Any]]:
        """Load stored Treedix continuity profile for cable_id, or None."""
        slug = self.normalizeId(cable_id)
        doc = self._loadDoc()
        rec = doc["pinouts"].get(slug)
        return dict(rec) if isinstance(rec, dict) else None

    @staticmethod
    def _blankItem(slug: str, kind: str, iso_ts: str) -> Dict[str, Any]:
        """Construct a minimal default catalog item record."""
        return {
            "id": slug,
            "kind": kind,
            "label": slug,
            "brand": "",
            "length_m": None,
            "claimed_w": None,
            "claimed_gbps": None,
            "notes": "",
            "created_iso": iso_ts,
            "updated_iso": iso_ts,
            "rollup": {},
        }

    @staticmethod
    def _maxOpt(prev: Any, curr: Any) -> Optional[float]:
        """Return the maximum of two optional numeric values."""
        vals = [float(v) for v in (prev, curr) if v is not None]
        return round(max(vals), 4) if vals else None

    @staticmethod
    def _minOpt(prev: Any, curr: Any) -> Optional[float]:
        """Return the minimum of two optional numeric values."""
        vals = [float(v) for v in (prev, curr) if v is not None]
        return round(min(vals), 4) if vals else None

    def _mergeRollup(
        self, prev: Mapping[str, Any], rec: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Update per-item best, average, and latest rollup metrics."""
        pd_w = (rec.get("pd") or {}).get("watts")
        em_w = (rec.get("emarker") or {}).get("max_w")
        net_ac_w = rec.get("net_ac_w")
        if net_ac_w is None:
            net_ac_w = (rec.get("ac") or {}).get("net_w")
        math_m = rec.get("math") or {}
        stor = rec.get("storage") or {}
        eff_pd_w = pd_w if pd_w is not None else em_w

        loop_ohm = math_m.get("loop_ohm")
        loop_mohm = rec.get("loop_mohm")
        if loop_mohm is None and loop_ohm is not None:
            loop_mohm = round(float(loop_ohm) * 1000.0, 2)
        elif loop_ohm is None and loop_mohm is not None:
            loop_ohm = round(float(loop_mohm) / 1000.0, 4)

        eta = math_m.get("ac_dc_eta")
        eff_pct = rec.get("efficiency_pct")
        if eff_pct is None and eta is not None:
            eff_pct = round(float(eta) * 100.0, 2)
        elif eta is None and eff_pct is not None:
            eta = round(float(eff_pct) / 100.0, 4)

        m_sum = float(prev.get("mohm_sum", 0.0))
        m_cnt = int(prev.get("mohm_count", 0))
        if loop_mohm is not None:
            m_sum += float(loop_mohm)
            m_cnt += 1

        e_sum = float(prev.get("eff_sum", 0.0))
        e_cnt = int(prev.get("eff_count", 0))
        if eff_pct is not None:
            e_sum += float(eff_pct)
            e_cnt += 1

        return {
            "run_count": int(prev.get("run_count", 0)) + 1,
            "last_ts": rec["ts"],
            "last_iso": rec["iso"],
            "best_pd_w": self._maxOpt(prev.get("best_pd_w"), eff_pd_w),
            "best_net_ac_w": self._maxOpt(prev.get("best_net_ac_w"), net_ac_w),
            "best_eta": self._maxOpt(prev.get("best_eta"), eta),
            "best_loop_ohm": self._minOpt(prev.get("best_loop_ohm"), loop_ohm),
            "mohm_sum": round(m_sum, 3),
            "mohm_count": m_cnt,
            "avg_mohm": round(m_sum / m_cnt, 1) if m_cnt > 0 else None,
            "eff_sum": round(e_sum, 3),
            "eff_count": e_cnt,
            "avg_eff_pct": round(e_sum / e_cnt, 1) if e_cnt > 0 else None,
            "best_write_mb_s": self._maxOpt(
                prev.get("best_write_mb_s"), stor.get("write_mb_s")
            ),
            "best_read_mb_s": self._maxOpt(
                prev.get("best_read_mb_s"), stor.get("read_mb_s")
            ),
            "power_tier": (
                math_m.get("power_tier")
                or prev.get("power_tier")
                or "unknown"
            ),
            "link_tier": (
                math_m.get("link_tier") or prev.get("link_tier") or "none"
            ),
        }

    def recordRun(
        self,
        item_id: str,
        run_data: Mapping[str, Any],
        kind: str = "cable",
    ) -> Dict[str, Any]:
        """Append one timestamped benchmark or pair run and update rollups."""
        slug = self.normalizeId(item_id)
        norm_kind = str(kind or "cable").strip().lower()
        if norm_kind not in self.VALID_KINDS:
            raise ValueError(
                f"kind must be one of {self.VALID_KINDS}, got {kind!r}"
            )
        stamp = node.Paths.stampNow(
            epoch=self._clock_fn(), tz_name=self.tz_name
        )
        record = dict(run_data)
        record["item_id"] = slug
        record["ts"] = stamp["ts"]
        record["iso"] = stamp["iso"]
        record["utc"] = stamp["utc"]

        runs_file = self.runsPath()
        runs_file.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        with runs_file.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line + "\n")

        doc = self._loadDoc()
        self._applyItemRollup(doc, slug, norm_kind, stamp["iso"], record)
        if record.get("run_kind") == "pair" and record.get("charger_id"):
            chg_slug = self.normalizeId(record["charger_id"])
            if chg_slug != slug:
                self._applyItemRollup(
                    doc, chg_slug, "charger", stamp["iso"], record
                )
        self._saveDoc(doc)
        return record

    def _applyItemRollup(
        self,
        doc: Dict[str, Any],
        slug: str,
        kind: str,
        iso_ts: str,
        record: Mapping[str, Any],
    ) -> None:
        """Upsert one catalog item entry and merge its run rollup metrics."""
        item = doc["items"].get(slug)
        if item is None:
            item = self._blankItem(slug, kind, iso_ts)
        item["updated_iso"] = iso_ts
        item["rollup"] = self._mergeRollup(item.get("rollup") or {}, record)
        doc["items"][slug] = item

    def iterRuns(
        self, item_id: str = "", limit: int = 0
    ) -> Iterator[Dict[str, Any]]:
        """Stream benchmark run records, optionally filtered and tail-capped."""
        path = self.runsPath()
        if not path.is_file():
            return
        filt = self.normalizeId(item_id) if item_id else ""
        matched: List[Dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                raw = line.strip()
                if not raw:
                    continue
                rec = json.loads(raw)
                if filt and filt not in (
                    rec.get("item_id"),
                    rec.get("cable_id"),
                    rec.get("charger_id"),
                ):
                    continue
                matched.append(rec)
        if limit > 0:
            matched = matched[-int(limit) :]
        for rec in matched:
            yield rec

    def buildScorecard(self, kind: str = "") -> List[Dict[str, Any]]:
        """Build sorted flat scorecard rows across registered items."""
        doc = self._loadDoc()
        pinouts = doc.get("pinouts") or {}
        rows: List[Dict[str, Any]] = []
        for item in self.listItems(kind=kind):
            roll = item.get("rollup") or {}
            pin_rec = pinouts.get(item["id"]) or {}
            rows.append(
                {
                    "id": item["id"],
                    "kind": item["kind"],
                    "label": item.get("label", ""),
                    "runs": int(roll.get("run_count", 0)),
                    "pd_w": roll.get("best_pd_w"),
                    "ac_w": roll.get("best_net_ac_w"),
                    "eta": roll.get("best_eta"),
                    "ohm": roll.get("best_loop_ohm"),
                    "avg_mohm": roll.get("avg_mohm"),
                    "avg_eff_pct": roll.get("avg_eff_pct"),
                    "pin_class": (
                        pin_rec.get("pin_class")
                        or item.get("pin_class")
                        or ""
                    ),
                    "wr_mb_s": roll.get("best_write_mb_s"),
                    "rd_mb_s": roll.get("best_read_mb_s"),
                    "pwr_tier": roll.get("power_tier") or "unknown",
                    "lnk_tier": roll.get("link_tier") or "none",
                }
            )
        return rows
