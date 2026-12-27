"""Monthly rotated JSONL storage and atomic per-host state for hostmon."""

import json
from pathlib import Path
import sys
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Set

_COMMON_LIB = Path(__file__).resolve().parents[5] / "core" / "lib" / "python"
if _COMMON_LIB.is_dir() and str(_COMMON_LIB) not in sys.path:
    sys.path.insert(0, str(_COMMON_LIB))

from mxy.core import workspace  # noqa: E402  # AtomicFileWriter
from .Paths import Paths  # noqa: E402


class SnapshotStore:
    """Persists monthly raw snapshots, distilled episodes, and host state."""

    RAW_FILENAME = "snapshots.jsonl"
    EPISODE_FILENAME = "episodes.jsonl"
    STATE_FILENAME = "state.json"

    def __init__(self, paths: Optional[Paths] = None) -> None:
        """Bind hostmon.Paths resolver without relying on Path.cwd()."""
        self.paths: Paths = paths or Paths()

    def rawPath(self, host: str, ym: str) -> Path:
        """Return monthly raw snapshots.jsonl path for host and YYYY-MM."""
        return self.paths.rawDir(host, ym) / self.RAW_FILENAME

    def episodePath(self, host: str, ym: str) -> Path:
        """Return monthly distilled episodes.jsonl path for host and YYYY-MM."""
        return self.paths.episodesDir(host, ym) / self.EPISODE_FILENAME

    def statePath(self, host: str) -> Path:
        """Return atomic per-host state.json path."""
        return self.paths.stateDir(host) / self.STATE_FILENAME

    @staticmethod
    def _resolveYm(record: Mapping[str, Any]) -> str:
        """Resolve UTC YYYY-MM bucket from record ym field or UTC float ts."""
        raw_ym = str(record.get("ym") or "").strip()
        if raw_ym:
            return raw_ym
        ts_val = record.get("ts")
        if ts_val is not None:
            return str(Paths.stampNow(epoch=float(ts_val))["ym"])
        return str(Paths.stampNow()["ym"])

    @staticmethod
    def _iterJsonlFile(file_path: Path) -> Iterator[Dict[str, Any]]:
        """Yield valid JSON object rows from a UTF-8 JSONL file in O(1) RAM."""
        if not file_path.is_file():
            return
        try:
            with file_path.open("r", encoding="utf-8", errors="replace") as fh:
                for raw_line in fh:
                    clean = raw_line.strip()
                    if not clean:
                        continue
                    try:
                        parsed = json.loads(clean)
                    except ValueError:
                        continue
                    if isinstance(parsed, dict):
                        yield parsed
        except OSError:
            return

    @staticmethod
    def _monthDirs(base_dir: Path, ym: str = "") -> List[Path]:
        """Return sorted YYYY-MM directories under base_dir."""
        if not base_dir.is_dir():
            return []
        if ym:
            target = base_dir / ym
            return [target] if target.is_dir() else []
        out: List[Path] = []
        try:
            for entry in sorted(base_dir.iterdir(), key=lambda p: p.name):
                if entry.is_dir() and len(entry.name) == 7 and entry.name[4] == "-":
                    out.append(entry)
        except OSError:
            return []
        return out

    def appendSnapshot(self, snapshot: Mapping[str, Any]) -> Path:
        """Append one operational snapshot to its monthly raw JSONL file."""
        host = Paths.normalizeHost(snapshot.get("host") or Paths.DEFAULT_HOST)
        ym = self._resolveYm(snapshot)
        target = self.rawPath(host, ym)
        target.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
        with target.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        return target

    def _clearHostEpisodes(self, host: str) -> None:
        """Remove existing monthly episodes.jsonl files for host cleanly."""
        host_dir = self.paths.episodesDir(host)
        for m_dir in self._monthDirs(host_dir):
            ep_file = m_dir / self.EPISODE_FILENAME
            if ep_file.is_file():
                try:
                    ep_file.unlink()
                except OSError:
                    continue

    def appendEpisodes(
        self,
        host: str,
        episodes: Sequence[Mapping[str, Any]],
        dedup: bool = True,
        replace: bool = False,
    ) -> Dict[str, Any]:
        """Append distilled QS episodes into monthly JSONL files by UTC ym."""
        norm_host = Paths.normalizeHost(host)
        if replace:
            self._clearHostEpisodes(norm_host)
        by_ym: Dict[str, List[Mapping[str, Any]]] = {}
        for ep in episodes:
            ym = self._resolveYm(ep)
            by_ym.setdefault(ym, []).append(ep)
        written = 0
        skipped = 0
        touched: List[Path] = []
        for ym, rows in sorted(by_ym.items()):
            target = self.episodePath(norm_host, ym)
            seen_ids: Set[str] = set()
            if dedup and not replace and target.is_file():
                for prev in self._iterJsonlFile(target):
                    eid = str(prev.get("episode_id") or "")
                    if eid:
                        seen_ids.add(eid)
            lines: List[str] = []
            for row in rows:
                eid = str(row.get("episode_id") or "")
                if dedup and eid and eid in seen_ids:
                    skipped += 1
                    continue
                if eid:
                    seen_ids.add(eid)
                lines.append(
                    json.dumps(row, ensure_ascii=False, separators=(",", ":"))
                )
            if lines:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("a", encoding="utf-8") as fh:
                    fh.write("\n".join(lines) + "\n")
                written += len(lines)
                touched.append(target)
        return {"written": written, "skipped": skipped, "paths": touched}

    def iterSnapshots(
        self, host: str, ym: str = "", since_ts: float = 0.0
    ) -> Iterator[Dict[str, Any]]:
        """Stream raw snapshots for host in chronological month order."""
        host_dir = self.paths.rawDir(host)
        for m_dir in self._monthDirs(host_dir, ym=ym):
            for row in self._iterJsonlFile(m_dir / self.RAW_FILENAME):
                if since_ts > 0.0 and float(row.get("ts") or 0.0) <= since_ts:
                    continue
                yield row

    def iterEpisodes(
        self, host: str, ym: str = "", kind: str = ""
    ) -> Iterator[Dict[str, Any]]:
        """Stream distilled QS episodes for host with optional kind filter."""
        host_dir = self.paths.episodesDir(host)
        want_kind = str(kind or "").strip()
        for m_dir in self._monthDirs(host_dir, ym=ym):
            for row in self._iterJsonlFile(m_dir / self.EPISODE_FILENAME):
                if want_kind and str(row.get("kind") or "") != want_kind:
                    continue
                yield row

    def loadState(self, host: str) -> Dict[str, Any]:
        """Load per-host counters, listener baseline, and distill watermark."""
        default: Dict[str, Any] = {
            "host": Paths.normalizeHost(host),
            "net_counters": {},
            "listener_baseline": None,
            "distill_watermark": {},
        }
        st_path = self.statePath(host)
        if not st_path.is_file():
            return default
        try:
            parsed = json.loads(st_path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            return default
        if not isinstance(parsed, dict):
            return default
        merged = dict(default)
        merged.update(parsed)
        return merged

    def saveState(self, host: str, state: Mapping[str, Any]) -> Path:
        """Persist per-host state.json atomically via AtomicFileWriter."""
        norm_host = Paths.normalizeHost(host)
        target = self.statePath(norm_host)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = dict(state)
        payload["host"] = norm_host
        workspace.AtomicFileWriter.writeJsonAtomic(target, payload, indent=2)
        return target

    def listHosts(self) -> List[str]:
        """Return sorted host slugs discovered across raw, episodes, and state."""
        found: Set[str] = set()
        for root in (
            self.paths.rawDir(),
            self.paths.episodesDir(),
            self.paths.stateDir(),
        ):
            if not root.is_dir():
                continue
            try:
                for entry in root.iterdir():
                    if entry.is_dir() and not entry.name.startswith("."):
                        found.add(entry.name)
            except OSError:
                continue
        return sorted(found)

    def hostStats(self, host: str) -> Dict[str, Any]:
        """Compute snapshot, episode, byte, and listener totals for host."""
        norm_host = Paths.normalizeHost(host)
        raw_months = self._monthDirs(self.paths.rawDir(norm_host))
        ep_months = self._monthDirs(self.paths.episodesDir(norm_host))
        raw_count = 0
        raw_bytes = 0
        last_ts = 0.0
        last_iso = ""
        for m_dir in raw_months:
            fp = m_dir / self.RAW_FILENAME
            if fp.is_file():
                raw_bytes += fp.stat().st_size
                for row in self._iterJsonlFile(fp):
                    raw_count += 1
                    r_ts = float(row.get("ts") or 0.0)
                    if r_ts >= last_ts:
                        last_ts = r_ts
                        last_iso = str(row.get("iso") or "")
        ep_count = 0
        ep_bytes = 0
        for m_dir in ep_months:
            fp = m_dir / self.EPISODE_FILENAME
            if fp.is_file():
                ep_bytes += fp.stat().st_size
                for _row in self._iterJsonlFile(fp):
                    ep_count += 1
        st = self.loadState(norm_host)
        baseline = st.get("listener_baseline") or []
        exposed = sum(
            1
            for item in baseline
            if isinstance(item, Mapping) and item.get("bind_scope") == "exposed"
        )
        wm = st.get("distill_watermark") or {}
        return {
            "host": norm_host,
            "raw_months": [p.name for p in raw_months],
            "episode_months": [p.name for p in ep_months],
            "raw_count": raw_count,
            "episode_count": ep_count,
            "raw_bytes": raw_bytes,
            "episode_bytes": ep_bytes,
            "last_ts": last_ts,
            "last_iso": last_iso,
            "listener_count": len(baseline),
            "exposed_count": exposed,
            "watermark_ts": float(wm.get("last_ts") or 0.0),
        }
