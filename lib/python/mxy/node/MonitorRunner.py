"""Orchestrates host telemetry sampling, watch loops, distillation, and status."""

from pathlib import Path
import sys
import time
from typing import Any, Callable, Dict, List, Optional, TextIO

_COMMON_LIB = Path(__file__).resolve().parents[5] / "core" / "lib" / "python"
if _COMMON_LIB.is_dir() and str(_COMMON_LIB) not in sys.path:
    sys.path.insert(0, str(_COMMON_LIB))

from mxy.core import log  # noqa: E402  # ProgressColumn, ProgressTable
from .AppFocusSampler import AppFocusSampler  # noqa: E402
from .EpisodeDistiller import EpisodeDistiller  # noqa: E402
from .HostLoadSampler import HostLoadSampler  # noqa: E402
from .NetFlowScanner import NetFlowScanner  # noqa: E402
from .Paths import Paths  # noqa: E402
from .ProcessScanner import ProcessScanner  # noqa: E402
from .SnapshotStore import SnapshotStore  # noqa: E402


class MonitorRunner:
    """Runs one-shot sampling, watch loops, QS distillation, and status."""

    SCHEMA_VERSION = 1
    DEFAULT_INTERVAL_SEC = 30.0
    DEFAULT_DISTILL_EVERY = 10

    def __init__(
        self,
        paths: Optional[Paths] = None,
        store: Optional[SnapshotStore] = None,
        distiller: Optional[EpisodeDistiller] = None,
        load_sampler: Optional[HostLoadSampler] = None,
        proc_scanner: Optional[ProcessScanner] = None,
        net_scanner: Optional[NetFlowScanner] = None,
        focus_sampler: Optional[AppFocusSampler] = None,
        clock_fn: Optional[Callable[[], float]] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
        tz_name: Optional[str] = None,
        progress_stream: Optional[TextIO] = None,
    ) -> None:
        """Bind Paths, collectors, SnapshotStore, EpisodeDistiller, and seams."""
        self.paths: Paths = paths or Paths()
        self.store: SnapshotStore = store or SnapshotStore(self.paths)
        self.tz_name: Optional[str] = tz_name
        self.distiller: EpisodeDistiller = distiller or EpisodeDistiller(
            tz_name=tz_name
        )
        self.load_sampler: HostLoadSampler = load_sampler or HostLoadSampler()
        self.proc_scanner: ProcessScanner = proc_scanner or ProcessScanner()
        self.net_scanner: NetFlowScanner = net_scanner or NetFlowScanner()
        self.focus_sampler: AppFocusSampler = focus_sampler or AppFocusSampler()
        self._clock_fn: Callable[[], float] = clock_fn or time.time
        self._sleep_fn: Callable[[float], None] = sleep_fn or time.sleep
        self._progress_stream: Optional[TextIO] = progress_stream

    def resolveHost(self, host: str = "") -> str:
        """Resolve an explicit host slug or default to the local hostname."""
        clean = str(host or "").strip()
        return Paths.normalizeHost(clean) if clean else Paths.localHost()

    def sampleOnce(
        self, host: str = "", top_n: int = ProcessScanner.DEFAULT_TOP_N
    ) -> Dict[str, Any]:
        """Collect one full host snapshot, append raw JSONL, and update state."""
        norm_host = self.resolveHost(host)
        state = self.store.loadState(norm_host)
        stamp = Paths.stampNow(epoch=self._clock_fn(), tz_name=self.tz_name)
        load_snap = self.load_sampler.sample()
        proc_snap = self.proc_scanner.scan(top_n=top_n)
        net_snap = self.net_scanner.scan(
            prev_counters=state.get("net_counters") or {},
            prev_listeners=state.get("listener_baseline"),
        )
        focus_snap = self.focus_sampler.sample()
        snapshot: Dict[str, Any] = {
            "schema_version": self.SCHEMA_VERSION,
            "host": norm_host,
            "platform": load_snap.get("platform", sys.platform),
            "ts": stamp["ts"],
            "iso": stamp["iso"],
            "utc": stamp["utc"],
            "ym": stamp["ym"],
            "date_ymd": stamp["date_ymd"],
            "load": load_snap,
            "processes": proc_snap,
            "net": net_snap,
            "focus": focus_snap,
        }
        raw_path = self.store.appendSnapshot(snapshot)
        state["net_counters"] = net_snap.get("interfaces") or {}
        state["listener_baseline"] = net_snap.get("listeners") or []
        self.store.saveState(norm_host, state)
        return {
            "host": norm_host,
            "path": raw_path,
            "rel_path": self.paths.formatRel(raw_path),
            "snapshot": snapshot,
        }

    def _distillHost(
        self, host: str, full: bool = False
    ) -> Dict[str, Any]:
        """Distill raw snapshots for one host incrementally or from scratch."""
        norm_host = Paths.normalizeHost(host)
        state = self.store.loadState(norm_host)
        prior_wm = None if full else (state.get("distill_watermark") or {})
        since_ts = 0.0 if full else float((prior_wm or {}).get("last_ts") or 0.0)
        snaps = list(self.store.iterSnapshots(norm_host, since_ts=since_ts))
        episodes, next_wm = self.distiller.distill(
            snaps, watermark=prior_wm, finalize=True
        )
        write_res = self.store.appendEpisodes(
            norm_host, episodes, dedup=not full, replace=full
        )
        if snaps or full:
            state["distill_watermark"] = next_wm
            self.store.saveState(norm_host, state)
        rel_paths = [self.paths.formatRel(p) for p in write_res["paths"]]
        return {
            "host": norm_host,
            "snapshots": len(snaps),
            "episodes": len(episodes),
            "written": int(write_res["written"]),
            "skipped": int(write_res["skipped"]),
            "paths": rel_paths,
        }

    def distill(
        self,
        host: str = "",
        full: bool = False,
        quiet: bool = False,
        json_mode: bool = False,
    ) -> Dict[str, Any]:
        """Distill raw hostmon snapshots into compact QS episode JSONL files."""
        targets = (
            [Paths.normalizeHost(host)]
            if str(host or "").strip()
            else self.store.listHosts()
        )
        table = None
        if len(targets) > 1 and not quiet and not json_mode:
            table = log.ProgressTable(
                title="Distill hostmon snapshots",
                total=len(targets),
                columns=[
                    log.ProgressColumn.indexColumn(len(targets)),
                    log.ProgressColumn("host", "host", width=16, align="left"),
                    log.ProgressColumn.counterColumn("snaps", "snaps", width=8),
                    log.ProgressColumn.counterColumn("written", "written", width=8),
                    log.ProgressColumn.elapsedColumn(),
                ],
                every=1,
                stream=self._progress_stream or sys.stderr,
                json_mode=json_mode,
                quiet=quiet,
            )
            table.start()
        rows: List[Dict[str, Any]] = []
        all_paths: List[str] = []
        for target in targets:
            row = self._distillHost(target, full=full)
            rows.append(row)
            all_paths.extend(row["paths"])
            if table is not None:
                table.step(
                    host=row["host"],
                    snaps=row["snapshots"],
                    written=row["written"],
                )
        return {
            "full": bool(full),
            "hosts": rows,
            "total_snapshots": sum(r["snapshots"] for r in rows),
            "total_written": sum(r["written"] for r in rows),
            "total_skipped": sum(r["skipped"] for r in rows),
            "paths": all_paths,
        }

    def watch(
        self,
        interval_sec: float = DEFAULT_INTERVAL_SEC,
        count: int = 0,
        host: str = "",
        distill_every: int = DEFAULT_DISTILL_EVERY,
        top_n: int = ProcessScanner.DEFAULT_TOP_N,
        quiet: bool = False,
        json_mode: bool = False,
    ) -> Dict[str, Any]:
        """Continuously sample host telemetry with bounded progress output."""
        norm_host = self.resolveHost(host)
        delay = max(0.0, float(interval_sec))
        max_ticks = max(0, int(count))
        d_every = max(0, int(distill_every))
        table = log.ProgressTable(
            title=f"hostmon watch ({norm_host})",
            total=max_ticks,
            columns=[
                log.ProgressColumn.indexColumn(max_ticks or 999),
                log.ProgressColumn("load1", "load1", width=6, fmt=".2f"),
                log.ProgressColumn("mem", "mem%", width=6, fmt=".1f"),
                log.ProgressColumn.counterColumn("lstn", "lstn", width=5),
                log.ProgressColumn("app", "app", width=16, align="left"),
                log.ProgressColumn.elapsedColumn(),
            ],
            every=1,
            stream=self._progress_stream or sys.stderr,
            json_mode=json_mode,
            quiet=quiet,
        )
        if not quiet and not json_mode:
            table.start()
        taken = 0
        distill_runs = 0
        episodes_written = 0
        last_rel = ""
        try:
            while max_ticks == 0 or taken < max_ticks:
                res = self.sampleOnce(host=norm_host, top_n=top_n)
                taken += 1
                last_rel = res["rel_path"]
                snap = res["snapshot"]
                load1 = float((snap.get("load") or {}).get("cpu", {}).get("load1") or 0.0)
                mem_pct = float((snap.get("load") or {}).get("memory", {}).get("pressure_pct") or 0.0)
                lstn = int((snap.get("net") or {}).get("listener_count") or 0)
                app = str((snap.get("focus") or {}).get("app") or "-")
                if not quiet and not json_mode:
                    table.step(load1=load1, mem=mem_pct, lstn=lstn, app=app)
                if d_every > 0 and (taken % d_every == 0):
                    d_res = self.distill(
                        host=norm_host, full=False, quiet=True, json_mode=True
                    )
                    distill_runs += 1
                    episodes_written += int(d_res["total_written"])
                if max_ticks == 0 or taken < max_ticks:
                    self._sleep_fn(delay)
        except KeyboardInterrupt:
            pass
        return {
            "host": norm_host,
            "samples": taken,
            "distill_runs": distill_runs,
            "episodes_written": episodes_written,
            "last_path": last_rel,
        }

    def status(self, host: str = "") -> Dict[str, Any]:
        """Return multi-host snapshot, episode, byte, and listener statistics."""
        targets = (
            [Paths.normalizeHost(host)]
            if str(host or "").strip()
            else self.store.listHosts()
        )
        rows = [self.store.hostStats(h) for h in targets]
        return {
            "hosts": rows,
            "total_hosts": len(rows),
            "total_raw": sum(r["raw_count"] for r in rows),
            "total_episodes": sum(r["episode_count"] for r in rows),
            "total_bytes": sum(r["raw_bytes"] + r["episode_bytes"] for r in rows),
        }
