#!/usr/bin/env python3
"""Zero-CWD CLI entrypoint for hostmon host telemetry and QS episode bridge."""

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

from mxy import node  # noqa: E402  # CliRunner


def buildParser():
    """Return zero-CWD ArgumentParser for node_cli.py."""
    return node.CliRunner.buildParser()


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Execute node_cli.py and return POSIX exit code."""
    return node.CliRunner.main(argv=argv)


if __name__ == "__main__":
    raise SystemExit(main())
