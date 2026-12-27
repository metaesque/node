"""Bounded sequential write and read MB/s benchmark for external volumes."""

import os
from pathlib import Path
import sys
import time
from typing import Any, Callable, Dict, Optional

try:
    import fcntl as _fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    _fcntl = None


class StorageBench:
    """Measures bounded sequential MB/s throughput on mounted USB-C volumes."""

    DEFAULT_SIZE_MB = 32
    MAX_SIZE_MB = 256
    CHUNK_BYTES = 1024 * 1024
    F_NOCACHE = 48
    EXTERNAL_PREFIXES = ("/Volumes/", "/media/", "/mnt/", "/run/media/")
    BANNED_ROOTS = (
        "/",
        "/System",
        "/Library",
        "/Applications",
        "/usr",
        "/bin",
        "/sbin",
        "/etc",
        "/boot",
        "/proc",
        "/sys",
        "/dev",
    )

    def __init__(
        self,
        platform_name: Optional[str] = None,
        clock_fn: Optional[Callable[[], float]] = None,
        chunk_bytes: int = CHUNK_BYTES,
    ) -> None:
        """Bind platform family, monotonic clock seam, and I/O chunk size."""
        self.platform_name = str(platform_name or sys.platform).lower()
        self._clock_fn = (
            clock_fn if callable(clock_fn) else time.perf_counter
        )
        self.chunk_bytes = max(4096, int(chunk_bytes))

    @classmethod
    def validateTarget(
        cls, target_dir: str | Path, allow_any_path: bool = False
    ) -> Path:
        """Validate target_dir exists and is a safe external volume mount."""
        raw = Path(target_dir).expanduser()
        if not raw.exists() or not raw.is_dir():
            raise ValueError(f"Benchmark target is not a directory: {raw}")
        resolved = raw.resolve()
        posix = resolved.as_posix()
        if posix in cls.BANNED_ROOTS:
            raise ValueError(f"Refusing to benchmark system root: {posix}")
        if not allow_any_path:
            if not any(posix.startswith(pfx) for pfx in cls.EXTERNAL_PREFIXES):
                raise ValueError(
                    f"Target {posix} is not under an external volume mount "
                    "(pass allow_any_path=True to override)"
                )
            for pfx in cls.EXTERNAL_PREFIXES:
                if posix.rstrip("/") == pfx.rstrip("/"):
                    raise ValueError(
                        f"Target must be a mounted volume beneath {pfx}"
                    )
        return resolved

    def tryNoCache(self, fd: int) -> bool:
        """Attempt macOS F_NOCACHE on fd and return True if applied."""
        if not self.platform_name.startswith("darwin") or _fcntl is None:
            return False
        try:
            _fcntl.fcntl(fd, self.F_NOCACHE, 1)
            return True
        except OSError:
            return False

    def _buildChunk(self, size: int) -> bytes:
        """Build deterministic incompressible-pattern chunk of size bytes."""
        seed = bytes((idx * 31 + 17) & 0xFF for idx in range(4096))
        reps = (size // len(seed)) + 1
        return (seed * reps)[:size]

    def measureWrite(
        self, file_path: Path, total_bytes: int
    ) -> Dict[str, Any]:
        """Write total_bytes sequentially with fsync and return MB/s stats."""
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        chunk = self._buildChunk(min(self.chunk_bytes, total_bytes))
        fd = os.open(str(file_path), flags, 0o600)
        nocache = False
        try:
            nocache = self.tryNoCache(fd)
            start = float(self._clock_fn())
            remaining = total_bytes
            while remaining > 0:
                buf = chunk if remaining >= len(chunk) else chunk[:remaining]
                written = os.write(fd, buf)
                if written <= 0:
                    raise OSError("Short write during sequential benchmark")
                remaining -= written
            os.fsync(fd)
            elapsed = max(float(self._clock_fn()) - start, 1e-6)
        finally:
            os.close(fd)
        mb = total_bytes / (1024.0 * 1024.0)
        return {
            "bytes": total_bytes,
            "elapsed_sec": round(elapsed, 6),
            "mb_s": round(mb / elapsed, 2),
            "nocache": nocache,
        }

    def measureRead(
        self, file_path: Path, total_bytes: int
    ) -> Dict[str, Any]:
        """Read file_path sequentially in chunks and return MB/s stats."""
        fd = os.open(str(file_path), os.O_RDONLY)
        nocache = False
        read_total = 0
        try:
            nocache = self.tryNoCache(fd)
            start = float(self._clock_fn())
            while True:
                buf = os.read(fd, self.chunk_bytes)
                if not buf:
                    break
                read_total += len(buf)
            elapsed = max(float(self._clock_fn()) - start, 1e-6)
        finally:
            os.close(fd)
        if read_total < total_bytes:
            raise OSError(
                f"Short read: expected {total_bytes}B, got {read_total}B"
            )
        mb = read_total / (1024.0 * 1024.0)
        return {
            "bytes": read_total,
            "elapsed_sec": round(elapsed, 6),
            "mb_s": round(mb / elapsed, 2),
            "nocache": nocache,
        }

    def run(
        self,
        target_dir: str | Path,
        size_mb: int = DEFAULT_SIZE_MB,
        allow_any_path: bool = False,
    ) -> Dict[str, Any]:
        """Run bounded sequential write+read benchmark and clean up scratch."""
        mb_int = int(size_mb)
        if mb_int < 1 or mb_int > self.MAX_SIZE_MB:
            raise ValueError(
                f"size_mb must be between 1 and {self.MAX_SIZE_MB}, got {size_mb!r}"
            )
        mount = self.validateTarget(target_dir, allow_any_path=allow_any_path)
        total_bytes = mb_int * 1024 * 1024
        scratch = mount / f".hostmon_usbc_bench_{os.getpid()}.tmp"
        try:
            w_res = self.measureWrite(scratch, total_bytes)
            r_res = self.measureRead(scratch, total_bytes)
        finally:
            try:
                if scratch.exists():
                    scratch.unlink()
            except OSError:
                pass
        return {
            "target_dir": str(mount),
            "size_mb": mb_int,
            "write_mb_s": w_res["mb_s"],
            "read_mb_s": r_res["mb_s"],
            "write_sec": w_res["elapsed_sec"],
            "read_sec": r_res["elapsed_sec"],
            "nocache": bool(w_res["nocache"] and r_res["nocache"]),
            "cleaned": not scratch.exists(),
        }
