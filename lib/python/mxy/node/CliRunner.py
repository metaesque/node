"""Zero-CWD CLI parser, TextTable formatter, and lint checker for hostmon."""

import argparse
import ast
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, TextIO

_COMMON_LIB = Path(__file__).resolve().parents[5] / "core" / "lib" / "python"
if _COMMON_LIB.is_dir() and str(_COMMON_LIB) not in sys.path:
    sys.path.insert(0, str(_COMMON_LIB))

from mxy.core import log  # noqa: E402  # ProgressColumn, TextTable
from .MonitorRunner import MonitorRunner  # noqa: E402
from .Paths import Paths  # noqa: E402
from .ProcessScanner import ProcessScanner  # noqa: E402


class CliRunner:
    """Executes hostmon sample, watch, distill, status, and lint commands."""

    MAX_WIDTH = 80
    BANNED_CROSS_IMPORTS = ("mxy.qs", "mxy.tasks")

    @classmethod
    def buildParser(cls) -> argparse.ArgumentParser:
        """Construct zero-CWD ArgumentParser for node_cli.py."""
        parser = argparse.ArgumentParser(
            prog="node_cli.py",
            description="Cross-platform host telemetry and QS episode bridge.",
        )
        parser.add_argument(
            "--projects-root",
            default=None,
            help="Explicit PROJECTS_ROOT override.",
        )
        parser.add_argument(
            "--data-dir",
            default=None,
            help="Explicit hostmon data directory override.",
        )
        parser.add_argument(
            "--tz",
            default=None,
            help="Optional IANA timezone for local-offset ISO timestamps.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            help="Emit machine-readable JSON to stdout.",
        )
        parser.add_argument(
            "--quiet",
            action="store_true",
            help="Suppress progress tables and non-essential stderr logs.",
        )
        sub = parser.add_subparsers(dest="command", required=True)

        p_sample = sub.add_parser(
            "sample", help="Collect one host telemetry snapshot."
        )
        p_sample.add_argument("--host", default="", help="Override host slug.")
        p_sample.add_argument(
            "--top-n",
            type=int,
            default=ProcessScanner.DEFAULT_TOP_N,
            help="Top CPU/RSS process count to retain.",
        )

        p_watch = sub.add_parser(
            "watch", help="Continuously sample host telemetry on an interval."
        )
        p_watch.add_argument("--host", default="", help="Override host slug.")
        p_watch.add_argument(
            "--interval",
            type=float,
            default=MonitorRunner.DEFAULT_INTERVAL_SEC,
            help="Sampling interval in seconds.",
        )
        p_watch.add_argument(
            "--count",
            type=int,
            default=0,
            help="Number of samples to collect (0 runs until Ctrl-C).",
        )
        p_watch.add_argument(
            "--distill-every",
            type=int,
            default=MonitorRunner.DEFAULT_DISTILL_EVERY,
            help="Auto-distill every N samples (0 disables).",
        )
        p_watch.add_argument(
            "--top-n",
            type=int,
            default=ProcessScanner.DEFAULT_TOP_N,
            help="Top CPU/RSS process count to retain.",
        )

        p_distill = sub.add_parser(
            "distill", help="Distill raw snapshots into QS episode JSONL."
        )
        p_distill.add_argument("--host", default="", help="Filter to one host.")
        p_distill.add_argument(
            "--full",
            action="store_true",
            help="Rebuild all episodes from scratch ignoring watermarks.",
        )

        p_status = sub.add_parser(
            "status", help="Show <=80-column hostmon telemetry summary table."
        )
        p_status.add_argument("--host", default="", help="Filter to one host.")

        sub.add_parser(
            "lint", help="Verify hostmon Python syntax and import isolation."
        )
        return parser

    @classmethod
    def formatSample(cls, res: Mapping[str, Any]) -> str:
        """Render concise <=80-column summary and Output receipt for sample."""
        snap = res.get("snapshot") or {}
        cpu = (snap.get("load") or {}).get("cpu") or {}
        mem = (snap.get("load") or {}).get("memory") or {}
        net = snap.get("net") or {}
        focus = snap.get("focus") or {}
        lines = [
            f"hostmon sample: host={res.get('host', '')} iso={snap.get('iso', '')}",
            (
                f"  cpu={cpu.get('load1', 0.0):.2f} "
                f"cores={cpu.get('core_count', 0)} "
                f"mem={mem.get('pressure_pct', 0.0):.1f}% "
                f"lstn={net.get('listener_count', 0)} "
                f"exp={net.get('exposed_count', 0)} "
                f"app={focus.get('app') or '-'}"
            ),
            f"Output: {res.get('rel_path', '')}",
        ]
        return "\n".join(lines) + "\n"

    @classmethod
    def formatDistill(cls, res: Mapping[str, Any]) -> str:
        """Render <=80-column TextTable summary and Output receipts for distill."""
        rows = list(res.get("hosts") or ())
        if not rows:
            return "hostmon distill: no hosts with raw snapshots found.\n"
        table = log.TextTable(
            columns=[
                log.ProgressColumn("host", "host", width=18, align="left"),
                log.ProgressColumn.counterColumn("snapshots", "snaps", width=8),
                log.ProgressColumn.counterColumn("episodes", "eps", width=8),
                log.ProgressColumn.counterColumn("written", "written", width=8),
                log.ProgressColumn.counterColumn("skipped", "skip", width=7),
            ],
            title="hostmon distill summary",
            max_width=cls.MAX_WIDTH,
        )
        out_lines = [table.render(rows)]
        for rel in res.get("paths") or ():
            out_lines.append(f"Output: {rel}")
        return "\n".join(out_lines) + "\n"

    @classmethod
    def formatStatus(cls, res: Mapping[str, Any]) -> str:
        """Render <=80-column TextTable status summary across monitored hosts."""
        raw_rows = list(res.get("hosts") or ())
        if not raw_rows:
            return "hostmon status: no telemetry recorded yet.\n"
        display_rows: List[Dict[str, Any]] = []
        for item in raw_rows:
            tot_kb = int(round((item.get("raw_bytes", 0) + item.get("episode_bytes", 0)) / 1024.0))
            iso_s = str(item.get("last_iso") or "-")
            short_iso = iso_s[:16].replace("T", " ") if len(iso_s) >= 16 else iso_s
            display_rows.append(
                {
                    "host": item.get("host", ""),
                    "raw": int(item.get("raw_count", 0)),
                    "eps": int(item.get("episode_count", 0)),
                    "kb": tot_kb,
                    "lstn": int(item.get("listener_count", 0)),
                    "exp": int(item.get("exposed_count", 0)),
                    "last": short_iso,
                }
            )
        table = log.TextTable(
            columns=[
                log.ProgressColumn("host", "host", width=14, align="left"),
                log.ProgressColumn.counterColumn("raw", "raw", width=6),
                log.ProgressColumn.counterColumn("eps", "eps", width=6),
                log.ProgressColumn.counterColumn("kb", "kb", width=6),
                log.ProgressColumn.counterColumn("lstn", "lstn", width=5),
                log.ProgressColumn.counterColumn("exp", "exp", width=4),
                log.ProgressColumn("last", "last_seen", width=16, align="left"),
            ],
            title="hostmon telemetry status",
            max_width=cls.MAX_WIDTH,
        )
        return table.render(display_rows) + "\n"

    @classmethod
    def runLint(cls, paths: Paths) -> Dict[str, Any]:
        """Verify hostmon Python AST syntax, isolation, and config hygiene."""
        errors: List[str] = []
        checked = 0
        proj_root = paths.project_root
        for sub in ("bin", "lib", "tests"):
            sub_dir = proj_root / sub
            if not sub_dir.is_dir():
                continue
            for py_file in sorted(sub_dir.rglob("*.py")):
                checked += 1
                rel = paths.formatRel(py_file)
                try:
                    src = py_file.read_text(encoding="utf-8")
                    tree = ast.parse(src, filename=str(py_file))
                except (OSError, SyntaxError) as exc:
                    errors.append(f"{rel}: syntax error: {exc}")
                    continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            if alias.name.startswith(cls.BANNED_CROSS_IMPORTS):
                                errors.append(f"{rel}: forbidden import {alias.name}")
                    elif isinstance(node, ast.ImportFrom):
                        mod = str(node.module or "")
                        if mod.startswith(cls.BANNED_CROSS_IMPORTS):
                            errors.append(f"{rel}: forbidden import {mod}")
        gi_path = proj_root / ".gitignore"
        if not gi_path.is_file() or "/data/" not in gi_path.read_text(encoding="utf-8"):
            errors.append("node/.gitignore: missing /data/ ignore rule")
        return {
            "ok": not errors,
            "checked_files": checked,
            "errors": errors,
        }

    @classmethod
    def run(
        cls,
        argv: Optional[Sequence[str]] = None,
        runner: Optional[MonitorRunner] = None,
        out_stream: Optional[TextIO] = None,
        err_stream: Optional[TextIO] = None,
    ) -> int:
        """Parse CLI arguments, execute subcommand, and return POSIX exit code."""
        out = out_stream if out_stream is not None else sys.stdout
        err = err_stream if err_stream is not None else sys.stderr
        args = cls.buildParser().parse_args(list(argv) if argv is not None else None)
        paths = (
            runner.paths
            if runner is not None
            else Paths(projects_root=args.projects_root, data_dir=args.data_dir)
        )
        if args.command == "lint":
            res = cls.runLint(paths)
            if args.json:
                out.write(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
            elif res["ok"]:
                out.write(
                    f"[OK] hostmon lint passed ({res['checked_files']} Python files).\n"
                )
            else:
                for msg in res["errors"]:
                    err.write(f"[FAIL] {msg}\n")
            return 0 if res["ok"] else 1

        eff_runner = runner or MonitorRunner(
            paths=paths, tz_name=args.tz, progress_stream=err
        )
        if args.command == "sample":
            res = eff_runner.sampleOnce(host=args.host, top_n=args.top_n)
            if args.json:
                payload = {k: (str(v) if isinstance(v, Path) else v) for k, v in res.items()}
                out.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
            else:
                out.write(cls.formatSample(res))
            return 0
        if args.command == "watch":
            res = eff_runner.watch(
                interval_sec=args.interval,
                count=args.count,
                host=args.host,
                distill_every=args.distill_every,
                top_n=args.top_n,
                quiet=args.quiet,
                json_mode=args.json,
            )
            if args.json:
                out.write(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
            else:
                out.write(
                    f"hostmon watch done: host={res['host']} "
                    f"samples={res['samples']} episodes={res['episodes_written']}\n"
                )
                if res.get("last_path"):
                    out.write(f"Output: {res['last_path']}\n")
            return 0
        if args.command == "distill":
            res = eff_runner.distill(
                host=args.host,
                full=args.full,
                quiet=args.quiet,
                json_mode=args.json,
            )
            if args.json:
                out.write(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
            else:
                out.write(cls.formatDistill(res))
            return 0
        if args.command == "status":
            res = eff_runner.status(host=args.host)
            if args.json:
                out.write(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
            else:
                out.write(cls.formatStatus(res))
            return 0
        return 2

    @classmethod
    def main(cls, argv: Optional[Sequence[str]] = None) -> int:
        """CLI entrypoint returning POSIX exit status."""
        return cls.run(argv=argv)
