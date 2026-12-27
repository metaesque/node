"""<=80-column TextTable formatters for USB-C probes, reports, and matrices."""

from pathlib import Path
import sys
from typing import Any, Dict, List, Mapping

_COMMON_LIB = Path(__file__).resolve().parents[6] / "core" / "lib" / "python"
if _COMMON_LIB.is_dir() and str(_COMMON_LIB) not in sys.path:
    sys.path.insert(0, str(_COMMON_LIB))

from mxy.core import log  # noqa: E402  # ProgressColumn, TextTable


class UsbcFormatter:
    """Renders <=80-column USB-C probe, report, and Cable x Port tables."""

    MAX_WIDTH = 80

    @staticmethod
    def _fmtNum(val: Any, fmt: str = ".1f", dash: str = "-") -> str:
        """Format an optional numeric value cleanly or return a dash marker."""
        if val is None:
            return dash
        return format(float(val), fmt)

    @classmethod
    def formatProbe(cls, res: Mapping[str, Any]) -> str:
        """Render concise <=80-column summary of a live USB-C probe."""
        if not res.get("supported"):
            return (
                f"usbc probe: unsupported platform={res.get('platform', '')} "
                f"iso={res.get('iso', '')}\n"
            )
        pd = res.get("pd") or {}
        em = res.get("emarker") or {}
        lines = [
            f"usbc probe: iso={res.get('iso', '')} plat={res.get('platform', '')}",
        ]
        if pd or em.get("present"):
            lines.append(
                f"  pd={cls._fmtNum(pd.get('watts'))}W "
                f"v={cls._fmtNum(pd.get('voltage_v'))}V "
                f"i={cls._fmtNum(pd.get('current_a'), '.2f')}A "
                f"tier={res.get('power_tier', 'unknown')}"
            )
            lines.append(
                f"  emarker={'yes' if em.get('present') else 'no'} "
                f"max={cls._fmtNum(em.get('max_w'))}W "
                f"epr={'yes' if em.get('epr') else 'no'} "
                f"link={res.get('link_tier', 'none')}"
            )
        else:
            lines.append(
                f"  link={res.get('link_tier', 'none')} "
                f"max={cls._fmtNum(res.get('max_speed_mbps'), '.0f')}Mbps "
                f"devices={len(res.get('devices') or ())}"
            )
        for warn in res.get("warnings") or ():
            lines.append(f"  warn: {warn}"[: cls.MAX_WIDTH])
        devs = list(res.get("devices") or ())
        if devs:
            rows = [
                {
                    "name": (
                        f"{d.get('name', '')} [SLOW]"
                        if d.get("downgraded")
                        else str(d.get("name", ""))
                    ),
                    "mbps": cls._fmtNum(d.get("speed_mbps"), ".0f"),
                    "tier": d.get("link_tier", "none"),
                }
                for d in devs
            ]
            table = log.TextTable(
                columns=[
                    log.ProgressColumn("name", "device", width=36, align="left"),
                    log.ProgressColumn("mbps", "mbps", width=10, align="right"),
                    log.ProgressColumn("tier", "link_tier", width=12, align="left"),
                ],
                title="usb devices",
                max_width=cls.MAX_WIDTH,
            )
            lines.append(table.render(rows))
        return "\n".join(lines) + "\n"

    @classmethod
    def formatReport(cls, res: Mapping[str, Any]) -> str:
        """Render <=80-column cable continuity/mOhm and pair efficiency tables."""
        cables = list(res.get("cables") or ())
        pairs = list(res.get("pairs") or ())
        if not cables and not pairs:
            return "usbc report: no pinout or pair runs recorded yet.\n"
        blocks: List[str] = []
        if cables:
            c_rows = [
                {
                    "id": c.get("cable_id", ""),
                    "cls": c.get("pin_class", "untested"),
                    "mbps": cls._fmtNum(c.get("link_mbps"), ".0f"),
                    "verd": c.get("verdict") or "-",
                    "mohm": cls._fmtNum(c.get("avg_mohm"), ".1f"),
                    "n": int(c.get("runs", 0)),
                }
                for c in cables
            ]
            c_tbl = log.TextTable(
                columns=[
                    log.ProgressColumn("id", "cable", width=12, align="left"),
                    log.ProgressColumn("cls", "pin_cls", width=15, align="left"),
                    log.ProgressColumn("mbps", "mbps", width=6, align="right"),
                    log.ProgressColumn("verd", "verdict", width=18, align="left"),
                    log.ProgressColumn("mohm", "mOhm", width=6, align="right"),
                    log.ProgressColumn.counterColumn("n", "n", width=3),
                ],
                title="usbc cables: pinout & resistance",
                max_width=cls.MAX_WIDTH,
            )
            blocks.append(c_tbl.render(c_rows))
        if pairs:
            p_rows = [
                {
                    "pair": p.get("pair_id", ""),
                    "ac": cls._fmtNum(p.get("avg_ac_w"), ".1f"),
                    "dc": cls._fmtNum(p.get("avg_dc_w"), ".1f"),
                    "eff": cls._fmtNum(p.get("avg_eff_pct"), ".1f"),
                    "loss": cls._fmtNum(p.get("avg_loss_w"), ".1f"),
                    "vd": cls._fmtNum(p.get("max_vdrop_v"), ".2f"),
                    "mohm": cls._fmtNum(p.get("avg_mohm"), ".0f"),
                }
                for p in pairs
            ]
            p_tbl = log.TextTable(
                columns=[
                    log.ProgressColumn("pair", "pair", width=21, align="left"),
                    log.ProgressColumn("ac", "acW", width=6, align="right"),
                    log.ProgressColumn("dc", "dcW", width=6, align="right"),
                    log.ProgressColumn("eff", "eff%", width=6, align="right"),
                    log.ProgressColumn("loss", "lossW", width=6, align="right"),
                    log.ProgressColumn("vd", "vDrop", width=6, align="right"),
                    log.ProgressColumn("mohm", "mOhm", width=5, align="right"),
                ],
                title="usbc pairs: ac-dc efficiency",
                max_width=cls.MAX_WIDTH,
            )
            blocks.append(p_tbl.render(p_rows))
        return "\n\n".join(blocks) + "\n"

    @staticmethod
    def _colLabel(col_id: str, same_host: bool) -> str:
        """Shorten host:port column header when all columns share one host."""
        text = str(col_id or "")
        if same_host and ":" in text:
            return text.split(":", 1)[1]
        return text

    @classmethod
    def _buildMatrixTable(
        cls,
        cables: List[str],
        cols: List[str],
        grid: Mapping[str, Mapping[str, Any]],
    ) -> str:
        """Render <=80-column Cable x Port badge TextTable."""
        hosts = {c.split(":", 1)[0] for c in cols if ":" in c}
        same_host = len(hosts) == 1
        n_cols = max(1, len(cols))
        cbl_w = 14 if n_cols <= 3 else 11
        avail = max(12, cls.MAX_WIDTH - cbl_w - 3 * n_cols - 4)
        col_w = max(8, min(14, avail // n_cols))
        t_cols = [
            log.ProgressColumn("cable", "cable", width=cbl_w, align="left")
        ]
        for idx, col_id in enumerate(cols):
            lbl = cls._colLabel(col_id, same_host)[:col_w]
            t_cols.append(
                log.ProgressColumn(f"c{idx}", lbl, width=col_w, align="left")
            )
        rows: List[Dict[str, Any]] = []
        for cid in cables:
            row_map = grid.get(cid) or {}
            rec: Dict[str, Any] = {"cable": cid[:cbl_w]}
            for idx, col_id in enumerate(cols):
                cell = row_map.get(col_id)
                rec[f"c{idx}"] = (
                    str(cell.get("badge") or "OK")[:col_w]
                    if isinstance(cell, Mapping)
                    else "-"
                )
            rows.append(rec)
        table = log.TextTable(
            columns=t_cols,
            title="usbc cable x port matrix",
            max_width=cls.MAX_WIDTH,
        )
        return table.render(rows)

    @classmethod
    def formatMatrix(cls, res: Mapping[str, Any]) -> str:
        """Render <=80-column Cable x Port matrix, faults, and Output receipt."""
        rep = res.get("report") if isinstance(res.get("report"), Mapping) else res
        cables = list(rep.get("cables") or ())
        cols = list(rep.get("columns") or ())
        if not cables or not cols:
            return "usbc matrix: no cable x port cells recorded.\n"
        summ = rep.get("summary") or {}
        head = (
            f"usbc matrix: verdict={summ.get('verdict', 'clean')} "
            f"ok={int(summ.get('ok_cells', 0))}/{int(summ.get('total_cells', 0))} "
            f"sags={int(summ.get('transient_sag_cells', 0))}"
        )
        lines = [head[: cls.MAX_WIDTH]]
        lines.append(cls._buildMatrixTable(cables, cols, rep.get("grid") or {}))
        for item in rep.get("findings") or ():
            kind = str(item.get("kind") or "fault")
            tgt = str(item.get("target") or "")
            det = str(item.get("detail") or "")
            line = f"  {kind}: {tgt} ({det})"
            lines.append(line[: cls.MAX_WIDTH])
        if res.get("persisted") and res.get("matrix_rel"):
            lines.append(f"Output: {res['matrix_rel']}"[: cls.MAX_WIDTH])
        return "\n".join(lines) + "\n"
