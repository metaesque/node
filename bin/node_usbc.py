#!/usr/bin/env python3
"""Zero-CWD CLI entrypoint for hostmon USB-C cable and charger benchmarks."""

from pathlib import Path
import sys
from typing import Optional, Sequence

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_PROJECTS_ROOT = _PROJECT_ROOT.parent
for _cand in (
    _PROJECT_ROOT / "lib" / "python",
    _PROJECTS_ROOT / "core" / "lib" / "python",
):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from mxy.node import usbc  # noqa: E402  # UsbcCli


def buildParser():
    """Return zero-CWD ArgumentParser for node_usbc.py."""
    return usbc.UsbcCli.buildParser()


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Execute node_usbc.py and return POSIX exit code."""
    return usbc.UsbcCli.main(argv=argv)


if __name__ == "__main__":
    raise SystemExit(main())
