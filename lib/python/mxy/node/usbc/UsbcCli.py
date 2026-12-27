"""Zero-CWD CLI parser and <=80-column TextTable formatter for USB-C bench."""

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, TextIO

_COMMON_LIB = Path(__file__).resolve().parents[6] / "core" / "lib" / "python"
if _COMMON_LIB.is_dir() and str(_COMMON_LIB) not in sys.path:
    sys.path.insert(0, str(_COMMON_LIB))

from mxy.core import log  # noqa: E402  # ProgressColumn, TextTable
from mxy import node  # noqa: E402  # Paths
from .BenchRunner import BenchRunner  # noqa: E402
from .KasaMeter import KasaMeter  # noqa: E402
from .PortCableMatrix import PortCableMatrix  # noqa: E402
from .StorageBench import StorageBench  # noqa: E402
from .UsbcFormatter import UsbcFormatter  # noqa: E402
from .UsbcWatch import UsbcWatch  # noqa: E402


class UsbcCli:
    """Executes USB-C register, tare, probe, bench, scorecard, and history."""

    MAX_WIDTH = 80

    @staticmethod
    def _parseOutlet(raw: Any) -> int | str:
        """Convert digit outlet token into int slot index, else keep alias."""
        text = str(raw if raw is not None else "0").strip()
        return int(text) if text.isdigit() else text

    @staticmethod
    def _parseSeries(raw: Optional[str]) -> Optional[List[float]]:
        """Parse comma-separated mock wattage series into a list of floats."""
        if not raw or not str(raw).strip():
            return None
        return [float(tok.strip()) for tok in str(raw).split(",") if tok.strip()]

    @staticmethod
    def _parsePins(raw: Optional[str]) -> Optional[List[str]]:
        """Parse comma-separated USB-C pin tokens into a clean list."""
        if not raw or not str(raw).strip():
            return None
        return [tok.strip() for tok in str(raw).split(",") if tok.strip()]

    @staticmethod
    def _fmtNum(val: Any, fmt: str = ".1f", dash: str = "-") -> str:
        """Format an optional numeric value cleanly or return a dash marker."""
        if val is None:
            return dash
        return format(float(val), fmt)

    @classmethod
    def _addRegister(cls, sub: Any) -> None:
        """Attach the register subcommand parser."""
        p_reg = sub.add_parser(
            "register", help="Register or update a USB-C cable or charger."
        )
        p_reg.add_argument("item_id", help="Unique cable or charger slug.")
        p_reg.add_argument(
            "--kind", choices=("cable", "charger"), default="cable"
        )
        p_reg.add_argument("--label", default="", help="Human display label.")
        p_reg.add_argument("--brand", default="", help="Vendor or brand name.")
        p_reg.add_argument("--length-m", type=float, default=None)
        p_reg.add_argument("--claimed-w", type=float, default=None)
        p_reg.add_argument("--claimed-gbps", type=float, default=None)
        p_reg.add_argument("--notes", default="", help="Optional item notes.")

    @classmethod
    def _addTareAndProbe(cls, sub: Any) -> None:
        """Attach tare, probe, and watch subcommand parsers."""
        p_tare = sub.add_parser(
            "tare", help="Measure and cache Kasa HS300 idle AC baseline watts."
        )
        p_tare.add_argument("--outlet", default="0", help="Outlet slot or alias.")
        p_tare.add_argument("--kasa-host", default="", help="Kasa HS300 IP/host.")
        p_tare.add_argument(
            "--kasa-port", type=int, default=KasaMeter.DEFAULT_PORT
        )
        p_tare.add_argument("--samples", type=int, default=5)
        p_tare.add_argument("--interval", type=float, default=0.25)
        p_tare.add_argument("--mock-watts", type=float, default=None)
        p_tare.add_argument("--mock-series", default="")
        p_tare.add_argument("--no-persist", action="store_true")

        p_probe = sub.add_parser(
            "probe", help="Probe live USB-PD, E-Marker, and USB link speeds."
        )
        p_probe.add_argument(
            "--device", default="", help="Optional USB device substring filter."
        )

        p_w = sub.add_parser(
            "watch", help="Continuously watch USB-PD, voltage drops, and links."
        )
        p_w.add_argument(
            "--interval", type=float, default=UsbcWatch.DEFAULT_INTERVAL_SEC
        )
        p_w.add_argument("--count", type=int, default=0)
        p_w.add_argument("--device", default="")
        p_w.add_argument(
            "--drop-v", type=float, default=UsbcWatch.DEFAULT_DROP_V
        )
        p_w.add_argument("--outlet", default="0")
        p_w.add_argument("--kasa-host", default="")
        p_w.add_argument(
            "--kasa-port", type=int, default=KasaMeter.DEFAULT_PORT
        )
        p_w.add_argument("--tare-w", type=float, default=None)
        p_w.add_argument("--mock-watts", type=float, default=None)
        p_w.add_argument("--mock-series", default="")

    @classmethod
    def _addBenchAndReports(cls, sub: Any) -> None:
        """Attach bench, scorecard, and history subcommand parsers."""
        p_b = sub.add_parser(
            "bench", help="Run USB-C PD, AC, storage, and DC math benchmark."
        )
        p_b.add_argument("item_id", help="Cable or charger slug to benchmark.")
        p_b.add_argument("--kind", choices=("cable", "charger"), default="cable")
        p_b.add_argument("--outlet", default="0")
        p_b.add_argument("--kasa-host", default="")
        p_b.add_argument("--kasa-port", type=int, default=KasaMeter.DEFAULT_PORT)
        p_b.add_argument("--tare-w", type=float, default=None)
        p_b.add_argument("--samples", type=int, default=5)
        p_b.add_argument("--interval", type=float, default=0.25)
        p_b.add_argument("--mock-watts", type=float, default=None)
        p_b.add_argument("--mock-series", default="")
        p_b.add_argument("--device", default="")
        p_b.add_argument("--volume", default="")
        p_b.add_argument(
            "--size-mb", type=int, default=StorageBench.DEFAULT_SIZE_MB
        )
        p_b.add_argument("--allow-any-path", action="store_true")
        p_b.add_argument("--dc-v", type=float, default=None)
        p_b.add_argument("--dc-i", type=float, default=None)
        p_b.add_argument("--src-v", type=float, default=None)
        p_b.add_argument("--load-v", type=float, default=None)
        p_b.add_argument("--notes", default="")
        p_b.add_argument("--no-persist", action="store_true")

        p_sc = sub.add_parser(
            "scorecard", help="Render <=80-column USB-C catalog scorecard table."
        )
        p_sc.add_argument(
            "--kind", choices=("", "cable", "charger"), default=""
        )

        p_hist = sub.add_parser(
            "history", help="Render <=80-column benchmark run history table."
        )
        p_hist.add_argument("--item", default="", help="Optional item slug.")
        p_hist.add_argument("--limit", type=int, default=20)

    @classmethod
    def _addPinAndPair(cls, sub: Any) -> None:
        """Attach pinout, pair-run, and report subcommand parsers."""
        p_pin = sub.add_parser(
            "pinout", help="Record Treedix 24-LED pinout and SSD cross-check."
        )
        p_pin.add_argument("cable_id", help="Cable slug to profile.")
        p_pin.add_argument("--preset", default="", help="Treedix LED preset.")
        p_pin.add_argument("--lit", default="", help="Comma-separated lit pins.")
        p_pin.add_argument("--missing", default="", help="Missing/dark pins.")
        p_pin.add_argument("--short", default="", help="Shorted pins.")
        p_pin.add_argument(
            "--shield", choices=("", "ok", "fail"), default=""
        )
        p_pin.add_argument("--probe", action="store_true")
        p_pin.add_argument("--device", default="")
        p_pin.add_argument("--notes", default="")
        p_pin.add_argument("--no-persist", action="store_true")

        p_pr = sub.add_parser(
            "pair-run", help="Measure cable mOhm drop and charger efficiency."
        )
        p_pr.add_argument("charger_id", help="Charger slug.")
        p_pr.add_argument("cable_id", help="Cable slug.")
        p_pr.add_argument("--load-v", type=float, required=True)
        p_pr.add_argument("--dc-i", type=float, required=True)
        p_pr.add_argument("--src-v", type=float, default=None)
        p_pr.add_argument("--idle-v", type=float, default=None)
        p_pr.add_argument("--ac-w", type=float, default=None)
        p_pr.add_argument("--tare-w", type=float, default=None)
        p_pr.add_argument("--net-ac-w", type=float, default=None)
        p_pr.add_argument("--outlet", default="0")
        p_pr.add_argument("--kasa-host", default="")
        p_pr.add_argument(
            "--kasa-port", type=int, default=KasaMeter.DEFAULT_PORT
        )
        p_pr.add_argument("--samples", type=int, default=5)
        p_pr.add_argument("--interval", type=float, default=0.25)
        p_pr.add_argument("--mock-watts", type=float, default=None)
        p_pr.add_argument("--mock-series", default="")
        p_pr.add_argument("--probe", action="store_true")
        p_pr.add_argument("--device", default="")
        p_pr.add_argument("--notes", default="")
        p_pr.add_argument("--no-persist", action="store_true")

        p_rep = sub.add_parser(
            "report", help="Render <=80-col pinout, mOhm, and efficiency tables."
        )
        p_rep.add_argument("--cable", default="", help="Optional cable slug.")
        p_rep.add_argument("--charger", default="", help="Optional charger slug.")
        p_rep.add_argument("--probe", action="store_true")
        p_rep.add_argument("--device", default="")

    @classmethod
    def _addMatrix(cls, sub: Any) -> None:
        """Attach the matrix cross-product subcommand parser."""
        p_mx = sub.add_parser(
            "matrix", help="Run multi-sample Cable x Port matrix benchmark."
        )
        p_mx.add_argument("--cables", default="", help="Comma-separated cables.")
        p_mx.add_argument("--ports", default="", help="Comma-separated ports.")
        p_mx.add_argument("--host", default="", help="Optional host slug.")
        p_mx.add_argument(
            "--samples", type=int, default=PortCableMatrix.DEFAULT_SAMPLES
        )
        p_mx.add_argument(
            "--interval", type=float, default=PortCableMatrix.DEFAULT_INTERVAL
        )
        p_mx.add_argument("--device", default="")
        p_mx.add_argument("--expected-w", type=float, default=None)
        p_mx.add_argument("--expected-mbps", type=float, default=None)
        p_mx.add_argument("--fixture", default="", help="Offline JSON/JSONL file.")
        p_mx.add_argument("--non-interactive", action="store_true")
        p_mx.add_argument("--no-persist", action="store_true")

    @classmethod
    def buildParser(cls) -> argparse.ArgumentParser:
        """Construct zero-CWD ArgumentParser for node_usbc.py."""
        parser = argparse.ArgumentParser(
            prog="node_usbc.py",
            description="USB-C cable and charger benchmark harness CLI.",
        )
        parser.add_argument("--projects-root", default=None)
        parser.add_argument("--data-dir", default=None)
        parser.add_argument("--tz", default=None)
        parser.add_argument("--json", action="store_true")
        parser.add_argument("--quiet", action="store_true")
        sub = parser.add_subparsers(dest="command", required=True)
        cls._addRegister(sub)
        cls._addTareAndProbe(sub)
        cls._addBenchAndReports(sub)
        cls._addPinAndPair(sub)
        cls._addMatrix(sub)
        return parser

    @classmethod
    def formatProbe(cls, res: Mapping[str, Any]) -> str:
        """Render concise <=80-column summary of a live USB-C probe."""
        return UsbcFormatter.formatProbe(res)

    @classmethod
    def formatWatch(cls, res: Mapping[str, Any]) -> str:
        """Render concise <=80-column aggregate summary for a watch session."""
        summ = res.get("summary") or {}
        min_v = cls._fmtNum(summ.get("min_v"), ".2f")
        max_v = cls._fmtNum(summ.get("max_v"), ".2f")
        drop_v = cls._fmtNum(summ.get("max_v_drop"), ".2f")
        peak_w = cls._fmtNum(summ.get("peak_w"), ".1f")
        head = (
            f"usbc watch: n={int(summ.get('count', 0))} "
            f"v={min_v}..{max_v}V drop={drop_v}V "
            f"peak={peak_w}W pdo={int(summ.get('pdo_changes', 0))}"
        )
        lines = [head[: cls.MAX_WIDTH]]
        if summ.get("peak_ac_w") is not None:
            ac_line = (
                f"  ac_peak={cls._fmtNum(summ.get('peak_ac_w'), '.1f')}W "
                f"v_drops={int(summ.get('v_drop_events', 0))}"
            )
            lines.append(ac_line[: cls.MAX_WIDTH])
        for warn in summ.get("warnings") or ():
            lines.append(f"  warn: {warn}"[: cls.MAX_WIDTH])
        return "\n".join(lines) + "\n"

    @classmethod
    def formatBench(cls, res: Mapping[str, Any]) -> str:
        """Render concise <=80-column summary and Output receipt for bench."""
        rec = res.get("record") or {}
        pd = rec.get("pd") or {}
        ac = rec.get("ac") or {}
        math_m = rec.get("math") or {}
        stor = rec.get("storage") or {}
        lines = [
            f"usbc bench: id={rec.get('item_id', '')} iso={rec.get('iso', '')}",
            (
                f"  pd={cls._fmtNum(pd.get('watts'))}W "
                f"ac={cls._fmtNum(ac.get('net_w'))}W "
                f"dc={cls._fmtNum(math_m.get('dc_w'))}W "
                f"eta={cls._fmtNum(math_m.get('ac_dc_eta'), '.3f')} "
                f"ohm={cls._fmtNum(math_m.get('loop_ohm'), '.3f')}"
            ),
            (
                f"  wr={cls._fmtNum(stor.get('write_mb_s'))}MB/s "
                f"rd={cls._fmtNum(stor.get('read_mb_s'))}MB/s "
                f"pwr={math_m.get('power_tier', 'unknown')} "
                f"lnk={math_m.get('link_tier', 'none')}"
            ),
        ]
        for warn in rec.get("warnings") or ():
            lines.append(f"  warn: {warn}")
        if res.get("persisted") and res.get("runs_rel"):
            lines.append(f"Output: {res['runs_rel']}")
        return "\n".join(lines) + "\n"

    @classmethod
    def formatScorecard(cls, res: Mapping[str, Any]) -> str:
        """Render <=80-column TextTable scorecard across cataloged USB-C items."""
        raw_rows = list(res.get("rows") or ())
        if not raw_rows:
            return "usbc scorecard: no items recorded yet.\n"
        rows: List[Dict[str, Any]] = []
        for item in raw_rows:
            rows.append(
                {
                    "id": item.get("id", ""),
                    "k": str(item.get("kind", ""))[:3],
                    "n": int(item.get("runs", 0)),
                    "pd": cls._fmtNum(item.get("pd_w"), ".0f"),
                    "ac": cls._fmtNum(item.get("ac_w"), ".1f"),
                    "eta": cls._fmtNum(item.get("eta"), ".2f"),
                    "ohm": cls._fmtNum(item.get("ohm"), ".2f"),
                    "rd": cls._fmtNum(item.get("rd_mb_s"), ".0f"),
                    "tier": item.get("pwr_tier", "unknown"),
                }
            )
        table = log.TextTable(
            columns=[
                log.ProgressColumn("id", "id", width=16, align="left"),
                log.ProgressColumn("k", "knd", width=3, align="left"),
                log.ProgressColumn.counterColumn("n", "n", width=3),
                log.ProgressColumn("pd", "pdW", width=5, align="right"),
                log.ProgressColumn("ac", "acW", width=6, align="right"),
                log.ProgressColumn("eta", "eta", width=5, align="right"),
                log.ProgressColumn("ohm", "ohm", width=5, align="right"),
                log.ProgressColumn("rd", "rdMB", width=6, align="right"),
                log.ProgressColumn("tier", "tier", width=10, align="left"),
            ],
            title="hostmon usbc scorecard",
            max_width=cls.MAX_WIDTH,
        )
        return table.render(rows) + "\n"

    @classmethod
    def formatHistory(cls, res: Mapping[str, Any]) -> str:
        """Render <=80-column TextTable of recent benchmark runs."""
        raw_runs = list(res.get("runs") or ())
        if not raw_runs:
            return "usbc history: no benchmark runs recorded yet.\n"
        rows: List[Dict[str, Any]] = []
        for rec in raw_runs:
            iso_s = str(rec.get("iso") or "-")
            short_t = iso_s[:16].replace("T", " ") if len(iso_s) >= 16 else iso_s
            pd = rec.get("pd") or {}
            ac = rec.get("ac") or {}
            math_m = rec.get("math") or {}
            stor = rec.get("storage") or {}
            rows.append(
                {
                    "time": short_t,
                    "id": rec.get("item_id", ""),
                    "pd": cls._fmtNum(pd.get("watts"), ".0f"),
                    "ac": cls._fmtNum(ac.get("net_w"), ".1f"),
                    "eta": cls._fmtNum(math_m.get("ac_dc_eta"), ".2f"),
                    "rd": cls._fmtNum(stor.get("read_mb_s"), ".0f"),
                    "lnk": math_m.get("link_tier", "none"),
                }
            )
        table = log.TextTable(
            columns=[
                log.ProgressColumn("time", "time", width=16, align="left"),
                log.ProgressColumn("id", "id", width=14, align="left"),
                log.ProgressColumn("pd", "pdW", width=5, align="right"),
                log.ProgressColumn("ac", "acW", width=6, align="right"),
                log.ProgressColumn("eta", "eta", width=5, align="right"),
                log.ProgressColumn("rd", "rdMB", width=6, align="right"),
                log.ProgressColumn("lnk", "link", width=10, align="left"),
            ],
            title="hostmon usbc history",
            max_width=cls.MAX_WIDTH,
        )
        return table.render(rows) + "\n"

    @classmethod
    def formatPinout(cls, res: Mapping[str, Any]) -> str:
        """Render concise <=80-column Treedix pinout and cross-check summary."""
        prof = res.get("profile") or {}
        xchk = res.get("crosscheck") or {}
        lines = [
            (
                f"usbc pinout: id={prof.get('cable_id', '')} "
                f"class={prof.get('pin_class', '')} "
                f"lit={int(prof.get('lit_count', 0))}/24 "
                f"ss={int(prof.get('ss_lanes', 0))}L"
            )[: cls.MAX_WIDTH],
        ]
        faults = list(prof.get("faults") or ())
        if faults:
            lines.append(("  faults: " + ", ".join(faults))[: cls.MAX_WIDTH])
        if xchk:
            lines.append(
                (
                    f"  link={cls._fmtNum(xchk.get('speed_mbps'), '.0f')}Mbps "
                    f"plat={xchk.get('platform', '')} "
                    f"verdict={xchk.get('verdict', '')}"
                )[: cls.MAX_WIDTH]
            )
            if xchk.get("detail"):
                lines.append(f"  detail: {xchk['detail']}"[: cls.MAX_WIDTH])
        if res.get("persisted") and res.get("catalog_rel"):
            lines.append(f"Output: {res['catalog_rel']}"[: cls.MAX_WIDTH])
        return "\n".join(lines) + "\n"

    @classmethod
    def formatPairRun(cls, res: Mapping[str, Any]) -> str:
        """Render concise <=80-column pair resistance and efficiency summary."""
        rec = res.get("record") or res.get("evaluation") or {}
        lines = [
            (
                f"usbc pair: {rec.get('pair_id', '')} "
                f"dc={cls._fmtNum(rec.get('dc_w'), '.1f')}W "
                f"({cls._fmtNum(rec.get('load_v'), '.2f')}V "
                f"{cls._fmtNum(rec.get('dc_i'), '.2f')}A)"
            )[: cls.MAX_WIDTH],
            (
                f"  drop={cls._fmtNum(rec.get('v_drop_v'), '.3f')}V "
                f"loop={cls._fmtNum(rec.get('loop_mohm'), '.1f')}mOhm "
                f"grade={rec.get('grade', 'unknown')}"
            )[: cls.MAX_WIDTH],
            (
                f"  ac={cls._fmtNum(rec.get('net_ac_w'), '.1f')}W "
                f"eff={cls._fmtNum(rec.get('efficiency_pct'), '.1f')}% "
                f"loss={cls._fmtNum(rec.get('conv_loss_w'), '.2f')}W"
            )[: cls.MAX_WIDTH],
        ]
        xchk = res.get("crosscheck") or {}
        if xchk:
            lines.append(
                f"  link={cls._fmtNum(xchk.get('speed_mbps'), '.0f')}Mbps "
                f"verdict={xchk.get('verdict', '')}"[: cls.MAX_WIDTH]
            )
        for warn in rec.get("warnings") or ():
            lines.append(f"  warn: {warn}"[: cls.MAX_WIDTH])
        if res.get("persisted") and res.get("runs_rel"):
            lines.append(f"Output: {res['runs_rel']}"[: cls.MAX_WIDTH])
        return "\n".join(lines) + "\n"

    @classmethod
    def formatReport(cls, res: Mapping[str, Any]) -> str:
        """Render <=80-column cable continuity/mOhm and pair efficiency tables."""
        return UsbcFormatter.formatReport(res)

    @classmethod
    def formatMatrix(cls, res: Mapping[str, Any]) -> str:
        """Render <=80-column Cable x Port matrix, faults, and Output receipt."""
        return UsbcFormatter.formatMatrix(res)

    @classmethod
    def _dispatchWatch(
        cls,
        args: argparse.Namespace,
        eff_runner: BenchRunner,
        out_stream: Optional[TextIO] = None,
    ) -> tuple[Dict[str, Any], str]:
        """Execute watch subcommand with live row streaming and summary."""
        res = eff_runner.watchLive(
            interval_sec=args.interval,
            count=args.count,
            device_match=args.device,
            drop_v_threshold=args.drop_v,
            outlet=cls._parseOutlet(args.outlet),
            kasa_host=args.kasa_host,
            kasa_port=args.kasa_port,
            tare_w=args.tare_w,
            mock_watts=args.mock_watts,
            mock_series=cls._parseSeries(args.mock_series),
            out_stream=out_stream,
            quiet=args.quiet,
            json_mode=args.json,
        )
        return res, cls.formatWatch(res)

    @classmethod
    def _dispatchPinAndPair(
        cls,
        args: argparse.Namespace,
        eff_runner: BenchRunner,
    ) -> tuple[Dict[str, Any], str]:
        """Execute pinout, pair-run, or report subcommand."""
        cmd = args.command
        if cmd == "pinout":
            shield = (
                True
                if args.shield == "ok"
                else (False if args.shield == "fail" else None)
            )
            res = eff_runner.recordPinout(
                cable_id=args.cable_id,
                preset=args.preset,
                lit_pins=cls._parsePins(args.lit),
                missing_pins=cls._parsePins(args.missing),
                short_pins=cls._parsePins(args.short),
                shield_ok=shield,
                notes=args.notes,
                run_probe=args.probe,
                device_match=args.device,
                persist=not args.no_persist,
            )
            return res, cls.formatPinout(res)
        if cmd == "pair-run":
            res = eff_runner.runPair(
                charger_id=args.charger_id,
                cable_id=args.cable_id,
                load_v=args.load_v,
                dc_i=args.dc_i,
                src_v=args.src_v,
                idle_v=args.idle_v,
                ac_w=args.ac_w,
                tare_w=args.tare_w,
                net_ac_w=args.net_ac_w,
                outlet=cls._parseOutlet(args.outlet),
                kasa_host=args.kasa_host,
                kasa_port=args.kasa_port,
                samples=args.samples,
                interval_sec=args.interval,
                mock_watts=args.mock_watts,
                mock_series=cls._parseSeries(args.mock_series),
                run_probe=args.probe,
                device_match=args.device,
                notes=args.notes,
                persist=not args.no_persist,
            )
            return res, cls.formatPairRun(res)
        res = eff_runner.buildReport(
            cable_id=args.cable,
            charger_id=args.charger,
            run_probe=args.probe,
            device_match=args.device,
        )
        return res, cls.formatReport(res)

    @classmethod
    def _dispatchMatrix(
        cls,
        args: argparse.Namespace,
        eff_runner: BenchRunner,
        out_stream: Optional[TextIO] = None,
        in_stream: Optional[TextIO] = None,
    ) -> tuple[Dict[str, Any], str]:
        """Execute matrix subcommand via live walk or offline fixture."""
        input_fn = None
        if in_stream is not None:
            def _readLine() -> str:
                line = in_stream.readline()
                if line == "":
                    raise EOFError
                return line.rstrip("\r\n")
            input_fn = _readLine
        prompt_out = None if (args.json or args.quiet) else out_stream
        res = eff_runner.runMatrix(
            cables=cls._parsePins(args.cables),
            ports=cls._parsePins(args.ports),
            host_id=args.host,
            samples=args.samples,
            interval_sec=args.interval,
            device_match=args.device,
            expected_w=args.expected_w,
            expected_mbps=args.expected_mbps,
            fixture_path=args.fixture,
            interactive=not args.non_interactive,
            input_fn=input_fn,
            out_stream=prompt_out,
            persist=not args.no_persist,
        )
        return res, cls.formatMatrix(res)

    @classmethod
    def _dispatch(
        cls,
        args: argparse.Namespace,
        eff_runner: BenchRunner,
        out_stream: Optional[TextIO] = None,
        in_stream: Optional[TextIO] = None,
    ) -> tuple[Dict[str, Any], str]:
        """Execute one parsed subcommand and return (payload, human_text)."""
        cmd = args.command
        if cmd in ("pinout", "pair-run", "report"):
            return cls._dispatchPinAndPair(args, eff_runner)
        if cmd == "matrix":
            return cls._dispatchMatrix(
                args, eff_runner, out_stream=out_stream, in_stream=in_stream
            )
        if cmd == "register":
            res = eff_runner.registerItem(
                item_id=args.item_id,
                kind=args.kind,
                label=args.label,
                brand=args.brand,
                length_m=args.length_m,
                claimed_w=args.claimed_w,
                claimed_gbps=args.claimed_gbps,
                notes=args.notes,
            )
            item = res["item"]
            txt = (
                f"usbc register: id={item['id']} kind={item['kind']} "
                f"label={item['label']}\nOutput: {res['catalog_rel']}\n"
            )
            return res, txt
        if cmd == "tare":
            res = eff_runner.tareOutlet(
                outlet=cls._parseOutlet(args.outlet),
                kasa_host=args.kasa_host,
                kasa_port=args.kasa_port,
                samples=args.samples,
                interval_sec=args.interval,
                mock_watts=args.mock_watts,
                mock_series=cls._parseSeries(args.mock_series),
                persist=not args.no_persist,
            )
            t = res["tare"]
            txt = (
                f"usbc tare: outlet={t['outlet']} tare={t['tare_w']:.2f}W "
                f"stdev={t['stdev_w']:.3f}W samples={t['samples']} "
                f"src={t['source']}\n"
            )
            if res["persisted"]:
                txt += f"Output: {res['catalog_rel']}\n"
            return res, txt
        if cmd == "probe":
            res = eff_runner.probeLive(device_match=args.device)
            return res, cls.formatProbe(res)
        if cmd == "watch":
            return cls._dispatchWatch(args, eff_runner, out_stream=out_stream)
        if cmd == "bench":
            res = eff_runner.runBench(
                item_id=args.item_id,
                kind=args.kind,
                outlet=cls._parseOutlet(args.outlet),
                kasa_host=args.kasa_host,
                kasa_port=args.kasa_port,
                tare_w=args.tare_w,
                samples=args.samples,
                interval_sec=args.interval,
                mock_watts=args.mock_watts,
                mock_series=cls._parseSeries(args.mock_series),
                device_match=args.device,
                volume_dir=args.volume,
                size_mb=args.size_mb,
                allow_any_path=args.allow_any_path,
                dc_v=args.dc_v,
                dc_i=args.dc_i,
                src_v=args.src_v,
                load_v=args.load_v,
                notes=args.notes,
                persist=not args.no_persist,
            )
            return res, cls.formatBench(res)
        if cmd == "scorecard":
            res = eff_runner.scorecard(kind=args.kind)
            return res, cls.formatScorecard(res)
        res = eff_runner.history(item_id=args.item, limit=args.limit)
        return res, cls.formatHistory(res)

    @classmethod
    def run(
        cls,
        argv: Optional[Sequence[str]] = None,
        runner: Optional[BenchRunner] = None,
        out_stream: Optional[TextIO] = None,
        err_stream: Optional[TextIO] = None,
        in_stream: Optional[TextIO] = None,
    ) -> int:
        """Parse CLI arguments, execute USB-C subcommand, and return exit code."""
        out = out_stream if out_stream is not None else sys.stdout
        err = err_stream if err_stream is not None else sys.stderr
        args = cls.buildParser().parse_args(
            list(argv) if argv is not None else None
        )
        paths = (
            runner.paths
            if runner is not None
            else node.Paths(
                projects_root=args.projects_root, data_dir=args.data_dir
            )
        )
        eff_runner = runner or BenchRunner(paths=paths, tz_name=args.tz)
        try:
            payload, human = cls._dispatch(
                args, eff_runner, out_stream=out, in_stream=in_stream
            )
        except (ValueError, RuntimeError, OSError) as exc:
            err.write(f"[FAIL] {exc}\n")
            return 1
        if args.json:
            out.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        elif not args.quiet:
            out.write(human)
        return 0

    @classmethod
    def main(cls, argv: Optional[Sequence[str]] = None) -> int:
        """CLI entrypoint returning POSIX exit status."""
        return cls.run(argv=argv)
