"""Cross-platform foreground app and HID idle time telemetry collector."""

import json
import os
import re
import subprocess
import sys
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple


class AppFocusSampler:
    """Samples macOS foreground app and HID idle seconds, with Linux stub."""

    DEFAULT_TIMEOUT_SEC = 4.0

    _HID_IDLE_RE = re.compile(r'"?HIDIdleTime"?\s*=\s*(\d+)')
    _LS_NAME_RE = re.compile(
        r'"(?:LSDisplayName|CFBundleName)"\s*=\s*"([^"]+)"'
    )
    _LS_BUNDLE_RE = re.compile(r'"CFBundleIdentifier"\s*=\s*"([^"]+)"')
    _LS_PID_RE = re.compile(r'"pid"\s*=\s*(\d+)')

    _OSA_SCRIPT = (
        'tell application "System Events" to set p to first application process '
        'whose frontmost is true\n'
        'return (name of p) & "|" & (bundle identifier of p) & "|" & (unix id of p)'
    )

    def __init__(
        self,
        platform_name: Optional[str] = None,
        environ: Optional[Mapping[str, str]] = None,
        run_cmd: Optional[Callable[..., Any]] = None,
    ) -> None:
        """Bind platform family, environment map, and subprocess seam."""
        self.platform_name: str = str(platform_name or sys.platform).lower()
        self.environ: Mapping[str, str] = (
            os.environ if environ is None else environ
        )
        self._run_cmd = run_cmd

    def _exec(self, argv: Sequence[str]) -> Tuple[int, str]:
        """Execute a short read-only focus/HID command and return (rc, out)."""
        try:
            if callable(self._run_cmd):
                proc = self._run_cmd(list(argv), timeout=self.DEFAULT_TIMEOUT_SEC)
                return int(getattr(proc, "returncode", 1)), str(
                    getattr(proc, "stdout", "") or ""
                )
            proc = subprocess.run(
                list(argv),
                capture_output=True,
                text=True,
                timeout=self.DEFAULT_TIMEOUT_SEC,
                check=False,
            )
            return int(proc.returncode), str(proc.stdout or "")
        except (OSError, subprocess.SubprocessError):
            return 127, ""

    @classmethod
    def parseHidIdle(cls, raw_text: str) -> Optional[float]:
        """Parse ioreg HIDIdleTime nanoseconds into float idle seconds."""
        match = cls._HID_IDLE_RE.search(str(raw_text or ""))
        if not match:
            return None
        try:
            ns = int(match.group(1))
        except ValueError:
            return None
        return round(max(0, ns) / 1_000_000_000.0, 3)

    @classmethod
    def parseLsappinfo(cls, raw_text: str) -> Dict[str, Any]:
        """Parse lsappinfo info text into app name, bundle_id, and pid."""
        text = str(raw_text or "")
        name_m = cls._LS_NAME_RE.search(text)
        bundle_m = cls._LS_BUNDLE_RE.search(text)
        pid_m = cls._LS_PID_RE.search(text)
        return {
            "app": name_m.group(1).strip() if name_m else "",
            "bundle_id": bundle_m.group(1).strip() if bundle_m else "",
            "pid": int(pid_m.group(1)) if pid_m else None,
        }

    @classmethod
    def parseOsascript(cls, raw_text: str) -> Dict[str, Any]:
        """Parse pipe-delimited osascript frontmost process metadata."""
        line = str(raw_text or "").strip().splitlines()[0].strip() if str(raw_text or "").strip() else ""
        if not line:
            return {"app": "", "bundle_id": "", "pid": None}
        parts = [p.strip() for p in line.split("|")]
        app = parts[0] if parts else ""
        bundle = parts[1] if len(parts) > 1 and parts[1] != "missing value" else ""
        pid = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else None
        return {"app": app, "bundle_id": bundle, "pid": pid}

    @classmethod
    def _findFocusedSwayNode(cls, node: Any) -> Optional[Dict[str, Any]]:
        """Recursively locate the focused container inside a swaymsg tree."""
        if not isinstance(node, Mapping):
            return None
        if node.get("focused") is True and (
            node.get("app_id") or node.get("window_properties") or node.get("pid")
        ):
            return dict(node)
        for key in ("nodes", "floating_nodes"):
            children = node.get(key)
            if isinstance(children, list):
                for child in children:
                    hit = cls._findFocusedSwayNode(child)
                    if hit is not None:
                        return hit
        return None

    @classmethod
    def parseLinuxFocus(
        cls, raw_text: str, backend: str = "x11"
    ) -> Dict[str, Any]:
        """Parse Wayland swaymsg JSON or X11 xdotool focus output."""
        kind = str(backend or "x11").lower()
        if kind == "wayland":
            try:
                tree = json.loads(str(raw_text or ""))
            except ValueError:
                return {"app": "", "bundle_id": "", "pid": None}
            hit = cls._findFocusedSwayNode(tree)
            if not hit:
                return {"app": "", "bundle_id": "", "pid": None}
            wprops = hit.get("window_properties") or {}
            app = str(hit.get("app_id") or wprops.get("class") or "").strip()
            pid_val = hit.get("pid")
            return {
                "app": app,
                "bundle_id": app,
                "pid": int(pid_val) if isinstance(pid_val, int) else None,
            }
        lines = [ln.strip() for ln in str(raw_text or "").splitlines() if ln.strip()]
        app = lines[-1] if lines else ""
        return {"app": app, "bundle_id": "", "pid": None}

    def _sampleDarwin(self) -> Dict[str, Any]:
        """Collect Darwin HID idle seconds and frontmost app via lsappinfo."""
        rc_hid, out_hid = self._exec(["ioreg", "-c", "IOHIDSystem", "-d", "4"])
        idle_sec = self.parseHidIdle(out_hid) if rc_hid == 0 else None
        backend = "lsappinfo"
        info: Dict[str, Any] = {"app": "", "bundle_id": "", "pid": None}
        rc_fr, out_fr = self._exec(["lsappinfo", "front"])
        asn = out_fr.strip().splitlines()[0].strip() if rc_fr == 0 and out_fr.strip() else ""
        if asn:
            rc_inf, out_inf = self._exec(
                [
                    "lsappinfo",
                    "info",
                    "-only",
                    "name",
                    "-only",
                    "bundleID",
                    "-only",
                    "pid",
                    asn,
                ]
            )
            if rc_inf == 0 and out_inf.strip():
                info = self.parseLsappinfo(out_inf)
        if not info["app"]:
            rc_osa, out_osa = self._exec(["osascript", "-e", self._OSA_SCRIPT])
            if rc_osa == 0 and out_osa.strip():
                info = self.parseOsascript(out_osa)
                backend = "osascript"
        supported = bool(info["app"] or idle_sec is not None)
        return {
            "supported": supported,
            "platform": "darwin",
            "backend": backend if supported else "unavailable",
            "app": info["app"],
            "bundle_id": info["bundle_id"],
            "pid": info["pid"],
            "idle_sec": idle_sec,
        }

    def _sampleLinux(self) -> Dict[str, Any]:
        """Sample Linux Wayland/X11 focus or return graceful headless stub."""
        has_wayland = bool(str(self.environ.get("WAYLAND_DISPLAY") or "").strip())
        has_x11 = bool(str(self.environ.get("DISPLAY") or "").strip())
        if not has_wayland and not has_x11:
            return {
                "supported": False,
                "platform": self.platform_name,
                "backend": "headless",
                "app": "",
                "bundle_id": "",
                "pid": None,
                "idle_sec": None,
                "reason": "no_display",
            }
        if has_wayland:
            rc, out = self._exec(["swaymsg", "-t", "get_tree"])
            if rc == 0 and out.strip():
                info = self.parseLinuxFocus(out, backend="wayland")
                if info["app"]:
                    return {
                        "supported": True,
                        "platform": self.platform_name,
                        "backend": "wayland",
                        "app": info["app"],
                        "bundle_id": info["bundle_id"],
                        "pid": info["pid"],
                        "idle_sec": None,
                    }
        if has_x11:
            rc_w, out_w = self._exec(["xdotool", "getactivewindow", "getwindowclassname"])
            info = self.parseLinuxFocus(out_w, backend="x11") if rc_w == 0 else {"app": "", "bundle_id": "", "pid": None}
            rc_i, out_i = self._exec(["xprintidle"])
            idle_sec = round(int(out_i.strip()) / 1000.0, 3) if rc_i == 0 and out_i.strip().isdigit() else None
            if info["app"] or idle_sec is not None:
                return {
                    "supported": True,
                    "platform": self.platform_name,
                    "backend": "x11",
                    "app": info["app"],
                    "bundle_id": info["bundle_id"],
                    "pid": info["pid"],
                    "idle_sec": idle_sec,
                }
        return {
            "supported": False,
            "platform": self.platform_name,
            "backend": "linux_stub",
            "app": "",
            "bundle_id": "",
            "pid": None,
            "idle_sec": None,
            "reason": "probe_unavailable",
        }

    def sample(self) -> Dict[str, Any]:
        """Sample foreground application and HID idle seconds for host OS."""
        if self.platform_name == "darwin":
            return self._sampleDarwin()
        if self.platform_name.startswith("linux"):
            return self._sampleLinux()
        return {
            "supported": False,
            "platform": self.platform_name,
            "backend": "unsupported",
            "app": "",
            "bundle_id": "",
            "pid": None,
            "idle_sec": None,
        }
