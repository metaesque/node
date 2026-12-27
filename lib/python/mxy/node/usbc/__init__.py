"""PEP 549 leaf package exports for mxy.node.usbc."""

from pathlib import Path
import sys

_COMMON_LIB = Path(__file__).resolve().parents[6] / "core" / "lib" / "python"
if _COMMON_LIB.is_dir() and str(_COMMON_LIB) not in sys.path:
    sys.path.insert(0, str(_COMMON_LIB))

from mxy.core import workspace  # noqa: E402  # PackageExports

workspace.PackageExports.bindPackage(__name__, __path__, globals())
