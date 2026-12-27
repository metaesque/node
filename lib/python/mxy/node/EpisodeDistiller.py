"""Transforms raw hostmon snapshots into compact QS transition episodes."""

import copy
import hashlib
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from .Paths import Paths


class EpisodeDistiller:
    """Distills noisy host telemetry snapshots into QS episode JSONL rows."""

    KIND_APP_FOCUS = "app_focus"
    KIND_HID_IDLE = "hid_idle"
    KIND_NET_CONTEXT = "net_context"
    KIND_COMPUTE_BURST = "compute_burst"
    KIND_LISTENER_CHANGE = "security_listener_change"

    DEFAULT_IDLE_THRESHOLD_SEC = 300.0
    DEFAULT_BURST_MIN_SEC = 60.0
    DEFAULT_LOAD_RATIO = 0.75
    DEFAULT_PROC_CPU = 80.0
    DEFAULT_MAX_GAP_SEC = 180.0

    def __init__(
        self,
        idle_threshold_sec: float = DEFAULT_IDLE_THRESHOLD_SEC,
        burst_min_sec: float = DEFAULT_BURST_MIN_SEC,
        load_ratio_threshold: float = DEFAULT_LOAD_RATIO,
        proc_cpu_threshold: float = DEFAULT_PROC_CPU,
        max_gap_sec: float = DEFAULT_MAX_GAP_SEC,
        tz_name: Optional[str] = None,
    ) -> None:
        """Configure idle, compute-burst, gap, and timezone thresholds."""
        self.idle_threshold_sec: float = float(idle_threshold_sec)
        self.burst_min_sec: float = float(burst_min_sec)
        self.load_ratio_threshold: float = float(load_ratio_threshold)
        self.proc_cpu_threshold: float = float(proc_cpu_threshold)
        self.max_gap_sec: float = float(max_gap_sec)
        self.tz_name: Optional[str] = tz_name

    @classmethod
    def emptyWatermark(cls) -> Dict[str, Any]:
        """Return a clean initial distillation watermark state dictionary."""
        return {
            "last_ts": 0.0,
            "open_focus": None,
            "open_idle": None,
            "open_burst": None,
            "last_net_sig": None,
            "last_listeners": None,
        }

    @classmethod
    def episodeId(
        cls, host: str, kind: str, ts: float, end_ts: float, title: str
    ) -> str:
        """Compute deterministic 24-hex episode_id for idempotent dedup."""
        key = f"{host}|{kind}|{round(ts, 3):.3f}|{round(end_ts, 3):.3f}|{title}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]

    def _isoFor(self, ts: float, raw_iso: str = "") -> str:
        """Return existing local-offset ISO string or synthesize from ts."""
        clean = str(raw_iso or "").strip()
        if clean:
            return clean
        return str(Paths.stampNow(epoch=ts, tz_name=self.tz_name)["iso"])

    def _buildEpisode(
        self,
        host: str,
        kind: str,
        ts: float,
        iso: str,
        end_ts: float,
        end_iso: str,
        title: str,
        significance: int,
        tags: List[str],
        metrics: Mapping[str, float],
        attrs: Mapping[str, str],
    ) -> Dict[str, Any]:
        """Construct one canonical QS-ready episode dictionary."""
        norm_host = Paths.normalizeHost(host)
        s_ts = round(float(ts), 6)
        e_ts = round(max(s_ts, float(end_ts)), 6)
        dur = round(max(0.0, e_ts - s_ts), 3)
        stamp = Paths.stampNow(epoch=s_ts, tz_name=self.tz_name)
        s_iso = self._isoFor(s_ts, iso)
        e_iso = self._isoFor(e_ts, end_iso)
        clean_metrics = {str(k): round(float(v), 4) for k, v in sorted(metrics.items())}
        clean_attrs = {str(k): str(v) for k, v in sorted(attrs.items())}
        clean_attrs.setdefault("host", norm_host)
        return {
            "episode_id": self.episodeId(norm_host, kind, s_ts, e_ts, title),
            "host": norm_host,
            "kind": kind,
            "ts": s_ts,
            "iso": s_iso,
            "end_ts": e_ts,
            "end_iso": e_iso,
            "duration_sec": dur,
            "ym": stamp["ym"],
            "date_ymd": stamp["date_ymd"],
            "title": title,
            "significance": int(significance),
            "privacy_tier": "private",
            "tags": list(tags),
            "metrics": clean_metrics,
            "attrs": clean_attrs,
        }

    def _emitFocus(self, host: str, blk: Mapping[str, Any], out: List[Dict[str, Any]]) -> None:
        """Finalize and append one app_focus dwell episode."""
        app = str(blk.get("app") or "")
        if not app:
            return
        dur = max(0.0, float(blk["end_ts"]) - float(blk["ts"]))
        out.append(
            self._buildEpisode(
                host=host,
                kind=self.KIND_APP_FOCUS,
                ts=float(blk["ts"]),
                iso=str(blk.get("iso") or ""),
                end_ts=float(blk["end_ts"]),
                end_iso=str(blk.get("end_iso") or ""),
                title=f"Focus: {app}",
                significance=60,
                tags=["hostmon", "focus"],
                metrics={"duration_sec": dur, "samples": float(blk.get("samples") or 1)},
                attrs={
                    "host": host,
                    "app": app,
                    "bundle_id": str(blk.get("bundle_id") or ""),
                },
            )
        )

    def _stepFocus(
        self, host: str, ts: float, iso: str, snap: Mapping[str, Any],
        wm: Dict[str, Any], out: List[Dict[str, Any]],
    ) -> None:
        """Update app_focus interval state from one snapshot."""
        focus = snap.get("focus") or {}
        cur = wm.get("open_focus")
        supported = bool(focus.get("supported"))
        app = str(focus.get("app") or "").strip() if supported else ""
        bundle = str(focus.get("bundle_id") or "").strip() if supported else ""
        if not app:
            if cur is not None:
                self._emitFocus(host, cur, out)
                wm["open_focus"] = None
            return
        if cur is not None:
            gap = ts - float(cur["end_ts"])
            same = cur.get("app") == app and cur.get("bundle_id") == bundle
            if same and gap <= self.max_gap_sec:
                cur["end_ts"] = ts
                cur["end_iso"] = iso
                cur["samples"] = int(cur.get("samples") or 1) + 1
                return
            self._emitFocus(host, cur, out)
        wm["open_focus"] = {
            "app": app,
            "bundle_id": bundle,
            "ts": ts,
            "iso": iso,
            "end_ts": ts,
            "end_iso": iso,
            "samples": 1,
        }

    def _emitIdle(self, host: str, blk: Mapping[str, Any], out: List[Dict[str, Any]]) -> None:
        """Finalize and append one hid_idle episode."""
        peak = float(blk.get("peak_idle_sec") or 0.0)
        dur = max(peak, float(blk["end_ts"]) - float(blk["ts"]))
        out.append(
            self._buildEpisode(
                host=host,
                kind=self.KIND_HID_IDLE,
                ts=float(blk["ts"]),
                iso=str(blk.get("iso") or ""),
                end_ts=float(blk["end_ts"]),
                end_iso=str(blk.get("end_iso") or ""),
                title=f"Idle: {int(round(peak))}s",
                significance=50,
                tags=["hostmon", "idle"],
                metrics={"duration_sec": dur, "peak_idle_sec": peak},
                attrs={"host": host, "app": str(blk.get("app") or "")},
            )
        )

    def _stepIdle(
        self, host: str, ts: float, iso: str, snap: Mapping[str, Any],
        wm: Dict[str, Any], out: List[Dict[str, Any]],
    ) -> None:
        """Track HID idle intervals crossing idle_threshold_sec."""
        focus = snap.get("focus") or {}
        idle_raw = focus.get("idle_sec")
        cur = wm.get("open_idle")
        if idle_raw is None:
            return
        idle_sec = float(idle_raw)
        if idle_sec >= self.idle_threshold_sec:
            if cur is not None and (ts - float(cur["end_ts"])) <= self.max_gap_sec:
                cur["end_ts"] = ts
                cur["end_iso"] = iso
                cur["peak_idle_sec"] = max(float(cur["peak_idle_sec"]), idle_sec)
                return
            if cur is not None:
                self._emitIdle(host, cur, out)
            start_ts = max(0.0, ts - idle_sec)
            wm["open_idle"] = {
                "ts": start_ts,
                "iso": self._isoFor(start_ts),
                "end_ts": ts,
                "end_iso": iso,
                "peak_idle_sec": idle_sec,
                "app": str(focus.get("app") or ""),
            }
        elif cur is not None:
            self._emitIdle(host, cur, out)
            wm["open_idle"] = None

    def _emitBurst(self, host: str, blk: Mapping[str, Any], out: List[Dict[str, Any]]) -> None:
        """Emit compute_burst strictly when sustained duration > burst_min_sec."""
        dur = float(blk["end_ts"]) - float(blk["ts"])
        if dur <= self.burst_min_sec:
            return
        top_exe = str(blk.get("top_exe") or "cpu")
        peak_l1 = float(blk.get("peak_load1") or 0.0)
        peak_cpu = float(blk.get("peak_cpu_pct") or 0.0)
        out.append(
            self._buildEpisode(
                host=host,
                kind=self.KIND_COMPUTE_BURST,
                ts=float(blk["ts"]),
                iso=str(blk.get("iso") or ""),
                end_ts=float(blk["end_ts"]),
                end_iso=str(blk.get("end_iso") or ""),
                title=f"Burst: {top_exe} (load {peak_l1:.2f})",
                significance=70,
                tags=["hostmon", "compute"],
                metrics={
                    "duration_sec": dur,
                    "peak_load1": peak_l1,
                    "peak_cpu_pct": peak_cpu,
                    "samples": float(blk.get("samples") or 1),
                },
                attrs={"host": host, "top_exe": top_exe},
            )
        )

    def _stepBurst(
        self, host: str, ts: float, iso: str, snap: Mapping[str, Any],
        wm: Dict[str, Any], out: List[Dict[str, Any]],
    ) -> None:
        """Track sustained CPU or process bursts exceeding burst_min_sec."""
        cpu = (snap.get("load") or {}).get("cpu") or {}
        load1 = float(cpu.get("load1") or 0.0)
        cores = max(1, int(cpu.get("core_count") or 1))
        ratio = load1 / float(cores)
        top_cpu_rows = (snap.get("processes") or {}).get("top_cpu") or []
        top_row = top_cpu_rows[0] if top_cpu_rows else {}
        top_cpu = float(top_row.get("cpu_pct") or 0.0)
        top_exe = str(top_row.get("exe") or "")
        is_hot = ratio >= self.load_ratio_threshold or top_cpu >= self.proc_cpu_threshold
        cur = wm.get("open_burst")
        if is_hot:
            if cur is not None and (ts - float(cur["end_ts"])) <= self.max_gap_sec:
                cur["end_ts"] = ts
                cur["end_iso"] = iso
                cur["samples"] = int(cur.get("samples") or 1) + 1
                cur["peak_load1"] = max(float(cur["peak_load1"]), load1)
                if top_cpu >= float(cur["peak_cpu_pct"]):
                    cur["peak_cpu_pct"] = top_cpu
                    if top_exe:
                        cur["top_exe"] = top_exe
                return
            if cur is not None:
                self._emitBurst(host, cur, out)
            wm["open_burst"] = {
                "ts": ts,
                "iso": iso,
                "end_ts": ts,
                "end_iso": iso,
                "peak_load1": load1,
                "peak_cpu_pct": top_cpu,
                "top_exe": top_exe,
                "samples": 1,
            }
        elif cur is not None:
            self._emitBurst(host, cur, out)
            wm["open_burst"] = None

    def _stepNet(
        self, host: str, ts: float, iso: str, snap: Mapping[str, Any],
        wm: Dict[str, Any], out: List[Dict[str, Any]],
    ) -> None:
        """Emit net_context transitions when interface, exposure, or peers shift."""
        net = snap.get("net") or {}
        if not net:
            return
        iface = str(net.get("primary_iface") or "")
        exp_cnt = int(net.get("exposed_count") or 0)
        est_rows = net.get("established") or []
        remotes = sorted({str(r.get("remote_host") or "") for r in est_rows if r.get("remote_host")})[:8]
        sig = [iface, exp_cnt > 0, remotes]
        if wm.get("last_net_sig") == sig:
            return
        wm["last_net_sig"] = sig
        out.append(
            self._buildEpisode(
                host=host,
                kind=self.KIND_NET_CONTEXT,
                ts=ts,
                iso=iso,
                end_ts=ts,
                end_iso=iso,
                title=f"Net: {iface or 'none'} ({len(est_rows)} peers)",
                significance=45,
                tags=["hostmon", "net"],
                metrics={
                    "rx_delta_bytes": float(net.get("total_rx_delta") or 0),
                    "tx_delta_bytes": float(net.get("total_tx_delta") or 0),
                    "listener_count": float(net.get("listener_count") or 0),
                    "exposed_count": float(exp_cnt),
                    "established_count": float(len(est_rows)),
                },
                attrs={
                    "host": host,
                    "primary_iface": iface,
                    "exposure": "exposed" if exp_cnt > 0 else "loopback",
                    "remote_hosts": ",".join(remotes),
                },
            )
        )

    def _stepListeners(
        self, host: str, ts: float, iso: str, snap: Mapping[str, Any],
        wm: Dict[str, Any], out: List[Dict[str, Any]],
    ) -> None:
        """Emit security_listener_change when listening sockets are added/removed."""
        net = snap.get("net") or {}
        listeners = net.get("listeners")
        diff = net.get("listener_diff") or {}
        added = list(diff.get("added") or ())
        removed = list(diff.get("removed") or ())
        exposed_added = list(diff.get("exposed_added") or ())
        if not diff.get("changed") and isinstance(listeners, list):
            prev_l = wm.get("last_listeners")
            if isinstance(prev_l, list):
                p_map = {(r.get("proto"), r.get("host"), r.get("port")): r for r in prev_l}
                c_map = {(r.get("proto"), r.get("host"), r.get("port")): r for r in listeners}
                added = [c_map[k] for k in sorted(c_map.keys() - p_map.keys())]
                removed = [p_map[k] for k in sorted(p_map.keys() - c_map.keys())]
                exposed_added = [r for r in added if r.get("bind_scope") == "exposed"]
        if isinstance(listeners, list):
            wm["last_listeners"] = list(listeners)
        if not added and not removed:
            return
        fmt = lambda rows: ",".join(
            f"{r.get('proto', 'tcp')}:{r.get('host', '*')}:{r.get('port', 0)}"
            for r in rows
        )
        tags = ["hostmon", "security"] + (["exposed"] if exposed_added else [])
        out.append(
            self._buildEpisode(
                host=host,
                kind=self.KIND_LISTENER_CHANGE,
                ts=ts,
                iso=iso,
                end_ts=ts,
                end_iso=iso,
                title=f"Listeners: +{len(added)}/-{len(removed)}",
                significance=95 if exposed_added else 80,
                tags=tags,
                metrics={
                    "added_count": float(len(added)),
                    "removed_count": float(len(removed)),
                    "exposed_added_count": float(len(exposed_added)),
                },
                attrs={
                    "host": host,
                    "added": fmt(added),
                    "removed": fmt(removed),
                    "exposed_added": fmt(exposed_added),
                },
            )
        )

    def distill(
        self,
        snapshots: Iterable[Mapping[str, Any]],
        watermark: Optional[Mapping[str, Any]] = None,
        finalize: bool = True,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """Distill chronological snapshots into QS episodes and next watermark."""
        wm = copy.deepcopy(self.emptyWatermark())
        if isinstance(watermark, Mapping):
            wm.update(copy.deepcopy(dict(watermark)))
        last_ts = float(wm.get("last_ts") or 0.0)
        episodes: List[Dict[str, Any]] = []
        last_host = ""
        for snap in snapshots:
            ts = float(snap.get("ts") or 0.0)
            if ts <= 0.0 or ts <= last_ts:
                continue
            host = Paths.normalizeHost(snap.get("host") or Paths.DEFAULT_HOST)
            iso = self._isoFor(ts, str(snap.get("iso") or ""))
            last_host = host
            self._stepFocus(host, ts, iso, snap, wm, episodes)
            self._stepIdle(host, ts, iso, snap, wm, episodes)
            self._stepBurst(host, ts, iso, snap, wm, episodes)
            self._stepNet(host, ts, iso, snap, wm, episodes)
            self._stepListeners(host, ts, iso, snap, wm, episodes)
            last_ts = ts
            wm["last_ts"] = ts
        if finalize and last_host:
            if wm.get("open_focus") is not None:
                self._emitFocus(last_host, wm["open_focus"], episodes)
                wm["open_focus"] = None
            if wm.get("open_idle") is not None:
                self._emitIdle(last_host, wm["open_idle"], episodes)
                wm["open_idle"] = None
            if wm.get("open_burst") is not None:
                self._emitBurst(last_host, wm["open_burst"], episodes)
                wm["open_burst"] = None
        episodes.sort(key=lambda r: (float(r["ts"]), str(r["kind"]), str(r["episode_id"])))
        return episodes, wm

    @classmethod
    def toQsEvent(
        cls, episode: Mapping[str, Any], account: str = "local"
    ) -> Dict[str, Any]:
        """Project one hostmon episode into a 17-field QsEvent dictionary."""
        ts = float(episode.get("ts") or 0.0)
        end_ts = max(ts, float(episode.get("end_ts") or ts))
        host = Paths.normalizeHost(episode.get("host") or Paths.DEFAULT_HOST)
        kind = str(episode.get("kind") or "")
        date_ymd = str(
            episode.get("date_ymd") or Paths.stampNow(epoch=ts)["date_ymd"]
        )
        attrs = {str(k): str(v) for k, v in sorted((episode.get("attrs") or {}).items())}
        attrs["host"] = host
        attrs["local_iso"] = str(episode.get("iso") or "")
        attrs["end_local_iso"] = str(episode.get("end_iso") or "")
        metrics = {
            str(k): float(v)
            for k, v in sorted((episode.get("metrics") or {}).items())
        }
        return {
            "event_id": str(episode.get("episode_id") or ""),
            "stream": "hostmon",
            "event_kind": kind,
            "account": str(account or "local"),
            "actor": host,
            "start_epoch_ms": int(round(ts * 1000.0)),
            "end_epoch_ms": int(round(end_ts * 1000.0)),
            "entity_ref": f"{host}:{kind}",
            "significance": int(episode.get("significance") or 50),
            "privacy_tier": str(episode.get("privacy_tier") or "private"),
            "date_ymd": date_ymd,
            "title": str(episode.get("title") or ""),
            "text_body": "",
            "tags": [str(t) for t in (episode.get("tags") or ())],
            "metrics": metrics,
            "attrs": attrs,
            "payload_json": "",
        }
