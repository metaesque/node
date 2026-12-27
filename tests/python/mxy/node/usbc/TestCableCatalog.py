#!/usr/bin/env python3
"""Unit tests for mxy.node.usbc.CableCatalog."""

import importlib
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECTS_ROOT = PROJECT_ROOT.parent
for _cand in (
    PROJECT_ROOT / "lib" / "python",
    PROJECTS_ROOT / "core" / "lib" / "python",
):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from mxy import node  # noqa: E402  # Paths
from mxy.node import usbc  # noqa: E402  # CableCatalog


class TestCableCatalog(unittest.TestCase):
    """Verify CableCatalog persistence, run rollups, tare cache, scorecards."""

    @staticmethod
    def _makeCatalog(tmp: str, clock_vals=None) -> usbc.CableCatalog:
        """Create an isolated CableCatalog in a resolved temporary workspace."""
        root = (Path(tmp).resolve() / "projects").resolve()
        for sub in ("bin", "data", "docs", "lib", "tests"):
            (root / "node" / sub).mkdir(parents=True, exist_ok=True)
        paths = node.Paths(projects_root=root, environ={})
        ticks = iter(clock_vals or [1797696000.0, 1797696060.0, 1797696120.0])
        return usbc.CableCatalog(
            paths=paths,
            tz_name="UTC",
            clock_fn=lambda: next(ticks),
        )

    def test_normalizeId(self) -> None:
        """Normalize cable slugs and reject blank identifiers."""
        self.assertEqual(usbc.CableCatalog.normalizeId("Anker 240W #1"), "anker-240w-1")
        with self.assertRaises(ValueError):
            usbc.CableCatalog.normalizeId("   ")

    def test_upsertItem(self) -> None:
        """Create and update a cable record atomically preserving metadata."""
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._makeCatalog(tmp)
            item = cat.upsertItem(
                "anker-240w",
                kind="cable",
                label="Anker Bio-Braided 2m",
                brand="Anker",
                length_m=2.0,
                claimed_w=240.0,
                claimed_gbps=0.48,
            )
            self.assertEqual(item["id"], "anker-240w")
            self.assertEqual(item["claimed_w"], 240.0)
            updated = cat.upsertItem("anker-240w", notes="e-marker verified")
            self.assertEqual(updated["brand"], "Anker")
            self.assertEqual(updated["notes"], "e-marker verified")
            with self.assertRaises(ValueError):
                cat.upsertItem("bad-kind", kind="adapter")

    def test_listItems(self) -> None:
        """List registered items sorted by id with optional kind filter."""
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._makeCatalog(tmp)
            cat.upsertItem("z-cable", kind="cable")
            cat.upsertItem("a-brick", kind="charger")
            self.assertEqual([x["id"] for x in cat.listItems()], ["a-brick", "z-cable"])
            self.assertEqual([x["id"] for x in cat.listItems(kind="charger")], ["a-brick"])

    def test_saveTare(self) -> None:
        """Persist and reload outlet tare baseline inside catalog.json."""
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._makeCatalog(tmp)
            cat.saveTare(2, {"tare_w": 1.35, "samples": 5})
            loaded = cat.loadTare(2)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded["tare_w"], 1.35)
            self.assertIsNone(cat.loadTare(5))

    def test_recordRun(self) -> None:
        """Append timestamped runs to runs.jsonl and update item rollups."""
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._makeCatalog(tmp)
            cat.upsertItem("owc-tb4", kind="cable", claimed_w=100.0, claimed_gbps=40.0)
            rec = cat.recordRun(
                "owc-tb4",
                {
                    "pd": {"watts": 96.0},
                    "ac": {"net_w": 105.0},
                    "math": {
                        "ac_dc_eta": 0.9143,
                        "loop_ohm": 0.14,
                        "power_tier": "100W-5A",
                        "link_tier": "USB4-40G",
                    },
                    "storage": {"write_mb_s": 2450.0, "read_mb_s": 2810.0},
                },
            )
            self.assertEqual(rec["iso"], "2026-12-19T16:01:00+00:00")
            item = cat.getItem("owc-tb4")
            self.assertEqual(item["rollup"]["run_count"], 1)
            self.assertEqual(item["rollup"]["best_pd_w"], 96.0)
            self.assertEqual(item["rollup"]["best_loop_ohm"], 0.14)
            self.assertEqual(item["rollup"]["best_read_mb_s"], 2810.0)

    def test_iterRuns(self) -> None:
        """Filter run history by item_id and enforce tail limit."""
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._makeCatalog(
                tmp, [1797696000.0, 1797696010.0, 1797696020.0, 1797696030.0]
            )
            cat.recordRun("c1", {"pd": {"watts": 60.0}})
            cat.recordRun("c2", {"pd": {"watts": 100.0}})
            cat.recordRun("c1", {"pd": {"watts": 140.0}})
            c1_runs = list(cat.iterRuns(item_id="c1"))
            self.assertEqual(len(c1_runs), 2)
            tail = list(cat.iterRuns(limit=1))
            self.assertEqual(len(tail), 1)
            self.assertEqual(tail[0]["pd"]["watts"], 140.0)

    def test_buildScorecard(self) -> None:
        """Return flat scorecard rows reflecting recorded best metrics."""
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._makeCatalog(tmp)
            cat.upsertItem("apple-140w", kind="charger", label="Apple 140W")
            cat.recordRun(
                "apple-140w",
                {
                    "pd": {"watts": 140.0},
                    "ac": {"net_w": 152.0},
                    "math": {
                        "ac_dc_eta": 0.9211,
                        "power_tier": "140W-EPR",
                        "link_tier": "none",
                    },
                },
            )
            rows = cat.buildScorecard(kind="charger")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["id"], "apple-140w")
            self.assertEqual(rows[0]["pd_w"], 140.0)
            self.assertEqual(rows[0]["pwr_tier"], "140W-EPR")

    def test_savePinout(self) -> None:
        """Persist and reload Treedix pinout profiles in catalog.json."""
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._makeCatalog(tmp)
            prof = usbc.PinContinuityProfile.buildProfile(
                "owc-1m", preset="usb3_full"
            )
            cat.savePinout("owc-1m", prof)
            loaded = cat.getPinout("owc-1m")
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded["pin_class"], "usb3_superspeed")
            self.assertEqual(cat.getItem("owc-1m")["pin_class"], "usb3_superspeed")
            self.assertIsNone(cat.getPinout("missing-cable"))

    def test_recordRun_pair(self) -> None:
        """Roll up pair-run mOhm and efficiency on both cable and charger."""
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._makeCatalog(
                tmp, [1797696000.0, 1797696010.0, 1797696020.0]
            )
            ev = usbc.PowerEfficiencyCalc.evaluatePair(
                "anker-67w", "owc-1m", 19.6, 3.0, src_v=20.0,
                ac_w=68.0, tare_w=1.0
            )
            ev["run_kind"] = "pair"
            cat.recordRun("owc-1m", ev, kind="cable")
            cbl = cat.getItem("owc-1m")
            chg = cat.getItem("anker-67w")
            self.assertAlmostEqual(cbl["rollup"]["avg_mohm"], 133.3, places=1)
            self.assertAlmostEqual(chg["rollup"]["avg_eff_pct"], 87.8, places=1)
            chg_runs = list(cat.iterRuns(item_id="anker-67w"))
            self.assertEqual(len(chg_runs), 1)

    def test_buildScorecard_pinout(self) -> None:
        """Expose pin_class, avg_mohm, and avg_eff_pct on scorecard rows."""
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._makeCatalog(
                tmp, [1797696000.0, 1797696010.0, 1797696020.0]
            )
            prof = usbc.PinContinuityProfile.buildProfile(
                "owc-1m", preset="usb3_full"
            )
            cat.savePinout("owc-1m", prof)
            ev = usbc.PowerEfficiencyCalc.evaluatePair(
                "anker-67w", "owc-1m", 19.64, 3.0, src_v=20.0, net_ac_w=66.0
            )
            ev["run_kind"] = "pair"
            cat.recordRun("owc-1m", ev, kind="cable")
            rows = cat.buildScorecard(kind="cable")
            self.assertEqual(rows[0]["pin_class"], "usb3_superspeed")
            self.assertAlmostEqual(rows[0]["avg_mohm"], 120.0, places=1)
            self.assertAlmostEqual(rows[0]["avg_eff_pct"], 89.3, places=1)

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps CableCatalog class cleanly."""
        importlib.import_module("mxy.node.usbc.CableCatalog")
        self.assertTrue(isinstance(usbc.CableCatalog, type))


if __name__ == "__main__":
    unittest.main()
