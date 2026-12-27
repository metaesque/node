"""Zero-CWD path resolver, host slug normalizer, and timestamp stamper."""

import datetime
from pathlib import Path
import re
import socket
import sys
import time
from typing import Any, Callable, Dict, Mapping, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_COMMON_LIB = Path(__file__).resolve().parents[5] / "core" / "lib" / "python"
if _COMMON_LIB.is_dir() and str(_COMMON_LIB) not in sys.path:
    sys.path.insert(0, str(_COMMON_LIB))

from mxy.core import workspace  # noqa: E402  # BaseWorkspacePaths


class Paths:
    """Resolves hostmon directories, host slugs, and UTC/local timestamps."""

    PROJECT_NAME = "node"
    DEFAULT_HOST = "local"
    DEFAULT_TZ = "America/Edmonton"

    _HOST_SUFFIX_RE = re.compile(r"(?:\.local|\.lan|\.home)$", re.IGNORECASE)
    _HOST_UNSAFE_RE = re.compile(r"[^a-z0-9_.-]+")
    _YM_RE = re.compile(r"^\d{4}-\d{2}$")

    def __init__(
        self,
        projects_root: Optional[str | Path] = None,
        data_dir: Optional[str | Path] = None,
        environ: Optional[Mapping[str, str]] = None,
    ) -> None:
        """Anchor hostmon workspace and data roots without Path.cwd()."""
        self._base = workspace.BaseWorkspacePaths(
            anchor_file=__file__,
            projects_root=projects_root,
            project_name=self.PROJECT_NAME,
            environ=environ,
        )
        self.projects_root: Path = self._base.projects_root
        self.project_root: Path = self._base.project_root
        self._data_override: Optional[Path] = (
            Path(data_dir).expanduser().resolve()
            if data_dir is not None
            else None
        )

    def dataDir(self) -> Path:
        """Return active node/data root directory."""
        if self._data_override is not None:
            return self._data_override
        return self.project_root / "data"

    def docsDir(self) -> Path:
        """Return node/docs governance directory."""
        return self.project_root / "docs"

    def binDir(self) -> Path:
        """Return node/bin executable CLI directory."""
        return self.project_root / "bin"

    @classmethod
    def normalizeHost(cls, raw_host: Any) -> str:
        """Normalize a hostname or slug into a safe lowercase host token."""
        text = str(raw_host or "").strip().lower()
        text = cls._HOST_SUFFIX_RE.sub("", text)
        text = cls._HOST_UNSAFE_RE.sub("-", text).strip(".-_")
        return text or cls.DEFAULT_HOST

    @classmethod
    def localHost(
        cls, hostname_fn: Optional[Callable[[], str]] = None
    ) -> str:
        """Return normalized local host slug via socket.gethostname."""
        fn = hostname_fn if callable(hostname_fn) else socket.gethostname
        try:
            raw = fn()
        except OSError:
            raw = cls.DEFAULT_HOST
        return cls.normalizeHost(raw)

    @classmethod
    def _validateYm(cls, ym: str) -> str:
        """Validate a YYYY-MM UTC month bucket string."""
        clean = str(ym or "").strip()
        if not cls._YM_RE.match(clean):
            raise ValueError(f"Invalid YYYY-MM month bucket: {ym!r}")
        return clean

    def rawDir(self, host: str = "", ym: str = "") -> Path:
        """Return node/data/raw[/<host>[/YYYY-MM]] directory path."""
        base = self.dataDir() / "raw"
        if not host:
            return base
        host_dir = base / self.normalizeHost(host)
        if not ym:
            return host_dir
        return host_dir / self._validateYm(ym)

    def episodesDir(self, host: str = "", ym: str = "") -> Path:
        """Return node/data/episodes[/<host>[/YYYY-MM]] directory path."""
        base = self.dataDir() / "episodes"
        if not host:
            return base
        host_dir = base / self.normalizeHost(host)
        if not ym:
            return host_dir
        return host_dir / self._validateYm(ym)

    def stateDir(self, host: str = "") -> Path:
        """Return node/data/state[/<host>] directory path."""
        base = self.dataDir() / "state"
        if not host:
            return base
        return base / self.normalizeHost(host)

    def usbcDir(self) -> Path:
        """Return node/data/usbc directory for USB-C benchmark artifacts."""
        return self.dataDir() / "usbc"

    @classmethod
    def resolveZone(cls, tz_name: Optional[str] = None) -> datetime.tzinfo:
        """Resolve an IANA timezone or fall back to local system timezone."""
        if tz_name:
            clean = str(tz_name).strip()
            try:
                return ZoneInfo(clean)
            except (ZoneInfoNotFoundError, KeyError, ValueError) as exc:
                raise ValueError(f"Unknown timezone: {clean!r}") from exc
        local_tz = datetime.datetime.now().astimezone().tzinfo
        if local_tz is not None:
            return local_tz
        return ZoneInfo(cls.DEFAULT_TZ)

    @classmethod
    def stampNow(
        cls,
        epoch: Optional[float] = None,
        tz_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Build UTC float ts, local-offset iso, UTC iso, ym, and date_ymd."""
        ts = round(float(time.time() if epoch is None else epoch), 6)
        dt_utc = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
        tz_obj = cls.resolveZone(tz_name)
        dt_local = dt_utc.astimezone(tz_obj)
        return {
            "ts": ts,
            "iso": dt_local.isoformat(timespec="seconds"),
            "utc": dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ym": dt_utc.strftime("%Y-%m"),
            "date_ymd": dt_utc.strftime("%Y-%m-%d"),
        }

    def formatRel(self, target_path: str | Path) -> str:
        """Format target_path relative to projects_root when contained."""
        return self._base.formatRel(Path(target_path))
