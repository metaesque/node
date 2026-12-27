#!/usr/bin/env python3
"""Unit tests for mxy.node.AppFocusSampler."""

from collections import namedtuple
import importlib
import json
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[4]
PROJECTS_ROOT = PROJECT_ROOT.parent
for _cand in (
    PROJECT_ROOT / "lib" / "python",
    PROJECTS_ROOT / "core" / "lib" / "python",
):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from mxy import node  # noqa: E402  # AppFocusSampler

_ProcRes = namedtuple("_ProcRes", ("returncode", "stdout"))


class TestAppFocusSampler(unittest.TestCase):
    """Verify Darwin HID/focus parsing and graceful Linux headless stubs."""

    def test_parseHidIdle(self) -> None:
        """Convert ioreg HIDIdleTime nanoseconds to float idle seconds."""
        raw = '    |   "HIDIdleTime" = 42500000000\n'
        self.assertEqual(node.AppFocusSampler.parseHidIdle(raw), 42.5)
        self.assertIsNone(node.AppFocusSampler.parseHidIdle("no idle here"))

    def test_parseLsappinfo(self) -> None:
        """Extract display name, bundle ID, and PID from lsappinfo output."""
        raw = (
            '"LSDisplayName"="Emacs"\n'
            '"CFBundleIdentifier"="org.gnu.Emacs"\n'
            '"pid"=2048\n'
        )
        info = node.AppFocusSampler.parseLsappinfo(raw)
        self.assertEqual(info["app"], "Emacs")
        self.assertEqual(info["bundle_id"], "org.gnu.Emacs")
        self.assertEqual(info["pid"], 2048)

    def test_parseOsascript(self) -> None:
        """Parse pipe-delimited osascript frontmost application metadata."""
        info = node.AppFocusSampler.parseOsascript(
            "Google Chrome|com.google.Chrome|901\n"
        )
        self.assertEqual(info["app"], "Google Chrome")
        self.assertEqual(info["bundle_id"], "com.google.Chrome")
        self.assertEqual(info["pid"], 901)

    def test_parseLinuxFocus_wayland(self) -> None:
        """Locate focused Wayland node inside swaymsg JSON tree."""
        tree = {
            "nodes": [
                {"focused": False, "app_id": "foot", "pid": 10},
                {"focused": True, "app_id": "firefox", "pid": 77},
            ]
        }
        info = node.AppFocusSampler.parseLinuxFocus(
            json.dumps(tree), backend="wayland"
        )
        self.assertEqual(info["app"], "firefox")
        self.assertEqual(info["pid"], 77)

    def test_parseLinuxFocus_x11(self) -> None:
        """Parse xdotool active window class name on X11."""
        info = node.AppFocusSampler.parseLinuxFocus("Alacritty\n", backend="x11")
        self.assertEqual(info["app"], "Alacritty")
        self.assertIsNone(info["pid"])

    def test_sample_darwin(self) -> None:
        """Sample ioreg HID idle and lsappinfo foreground app on Darwin."""
        def _fake(argv, timeout=4.0):
            if argv[0] == "ioreg":
                return _ProcRes(0, '"HIDIdleTime" = 12300000000\n')
            if argv[:2] == ["lsappinfo", "front"]:
                return _ProcRes(0, "ASN:0x0-0x1a01a:\n")
            if argv[:2] == ["lsappinfo", "info"]:
                return _ProcRes(
                    0,
                    '"LSDisplayName"="Terminal"\n'
                    '"CFBundleIdentifier"="com.apple.Terminal"\n'
                    '"pid"=512\n',
                )
            return _ProcRes(1, "")

        sampler = node.AppFocusSampler(platform_name="darwin", run_cmd=_fake)
        snap = sampler.sample()
        self.assertTrue(snap["supported"])
        self.assertEqual(snap["backend"], "lsappinfo")
        self.assertEqual(snap["app"], "Terminal")
        self.assertEqual(snap["idle_sec"], 12.3)

    def test_sample_fallback(self) -> None:
        """Fall back to osascript when lsappinfo returns non-zero on Darwin."""
        def _fake(argv, timeout=4.0):
            if argv[0] == "ioreg":
                return _ProcRes(0, '"HIDIdleTime" = 5000000000\n')
            if argv[0] == "osascript":
                return _ProcRes(0, "Emacs|org.gnu.Emacs|404\n")
            return _ProcRes(1, "")

        sampler = node.AppFocusSampler(platform_name="darwin", run_cmd=_fake)
        snap = sampler.sample()
        self.assertTrue(snap["supported"])
        self.assertEqual(snap["backend"], "osascript")
        self.assertEqual(snap["app"], "Emacs")
        self.assertEqual(snap["pid"], 404)

    def test_sample_headless(self) -> None:
        """Return graceful no-op stub on headless Linux cluster nodes."""
        called = []
        sampler = node.AppFocusSampler(
            platform_name="linux",
            environ={},
            run_cmd=lambda argv, timeout=4.0: called.append(argv),
        )
        snap = sampler.sample()
        self.assertFalse(snap["supported"])
        self.assertEqual(snap["backend"], "headless")
        self.assertEqual(snap["reason"], "no_display")
        self.assertEqual(called, [])

    def test_sample_wayland(self) -> None:
        """Use swaymsg tree on Linux when WAYLAND_DISPLAY is active."""
        payload = json.dumps({"nodes": [{"focused": True, "app_id": "emacs", "pid": 88}]})
        sampler = node.AppFocusSampler(
            platform_name="linux",
            environ={"WAYLAND_DISPLAY": "wayland-1"},
            run_cmd=lambda argv, timeout=4.0: _ProcRes(0, payload) if argv[0] == "swaymsg" else _ProcRes(1, ""),
        )
        snap = sampler.sample()
        self.assertTrue(snap["supported"])
        self.assertEqual(snap["backend"], "wayland")
        self.assertEqual(snap["app"], "emacs")

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps AppFocusSampler cleanly."""
        importlib.import_module("mxy.node.AppFocusSampler")
        self.assertTrue(isinstance(node.AppFocusSampler, type))


if __name__ == "__main__":
    unittest.main()
