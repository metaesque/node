# hostmon Agent Directives

Agents modifying hostmon MUST enforce these project-specific invariants:

- **PEP 420 Packages, Leaf Exports, & 1:1 Test Parity:** Keep the core 10-class
  telemetry library flat under node/lib/python/mxy/node/ (Paths,
  SecretScrubber, HostLoadSampler, ProcessScanner, NetFlowScanner,
  AppFocusSampler, SnapshotStore, EpisodeDistiller, MonitorRunner, CliRunner)
  and the 13-class USB-C benchmark harness under
  node/lib/python/mxy/node/usbc/ (PowerMath, KasaMeter, MacPdProbe,
  LinuxUsbProbe, StorageBench, CableCatalog, UsbcWatch, PinContinuityProfile,
  PowerEfficiencyCalc, PortCableMatrix, UsbcFormatter, BenchRunner, UsbcCli),
  with PackageExports in leaf __init__.py files only, mirrored 1:1 by Test*.py
  suites under node/tests/python/mxy/node/ and
  node/tests/python/mxy/node/usbc/. Never add __init__.py to lib/,
  lib/python/, wmc/, tests/, tests/python/, or tests/python/mxy/.
- **Orwellian Option 1B & Single-SUT Tests:** node/project.json enables
  style.module_imports, style.option_1b, and style.single_sut_tests. Enforce
  <= 20-char PascalCase class names with TitleCase acronyms, <= 18-char
  camelCase public methods, <= 650-line newly authored classes (750-line
  verifier ceiling), and <= 65-line newly authored methods (110-line verifier
  ceiling). Import same-package siblings via relative imports (from .Paths
  import Paths) and cross-package/project helpers via module-qualified imports
  (from mxy.core import log, workspace; from mxy import hostmon). Never
  import mxy.qs or mxy.tasks from hostmon. Enforce single-SUT test naming
  (test_<method>, test_<method>_<1word> <= 12-char suffix, or
  test_flow_<scenario> <= 45 chars; zero _and_).
- **Zero Third-Party Dependencies & Injectable Seams:** Use Python 3 stdlib
  plus mxy.core only (zero psutil, PyObjC, python-kasa, or compiled C
  extensions) so collectors and USB-C benchmarks run identically on macOS
  (peridot) and Linux cluster nodes (control, compute, spark1, spark2). Inject
  platform, subprocess, sysfs_root, transport, proc_root, sleep, input, and
  clock seams explicitly on every collector, meter, watcher, matrix, and runner
  so unit tests run deterministically inside macOS Seatbelt and Linux
  bubblewrap jails.
- **Pre-Persistence Secret Scrubbing:** Scrub process command lines through
  SecretScrubber before writing any raw snapshot or distilled episode to disk
  (URL credentials, Authorization/Bearer tokens, API keys, curl -u pairs, CLI
  password/token flags, and sensitive env assignments while keeping $VAR refs).
- **Storage Safety & Unambiguous Timestamps:** Store raw operational samples
  under node/data/raw/<host>/YYYY-MM/snapshots.jsonl, distilled QS episodes
  under node/data/episodes/<host>/YYYY-MM/episodes.jsonl, atomic state files
  under node/data/state/<host>/, and USB-C catalog, Treedix pinouts, tare
  baselines, and benchmark, pair, or matrix runs under node/data/usbc/
  (catalog.json via workspace.AtomicFileWriter, runs.jsonl, and
  matrix_runs.jsonl). Guard StorageBench against system roots and non-volume
  mounts unless allow_any_path is explicitly requested, cap scratch size at
  256 MB, and always clean up temporary files. Every emitted record MUST
  include unambiguous UTC float ts and local-offset ISO-8601 iso timestamps.
- **Zero-CWD CLIs, Progress Feedback, & Hygiene:** Anchor all paths via
  hostmon.Paths (never Path.cwd()) across node/bin/node_cli.py and
  node/bin/node_usbc.py, keep TextTable, usbc-watch, usbc-report, and
  usbc-matrix outputs <= 80 columns, provide bounded progress output on watch
  and multi-file distill loops, and wrap node/docs/ at <= 80 columns with
  zero inline backticks and zero em-dashes.
- **Tracked vs. Gitignored Boundaries:** Track node/project.json,
  node/.gitignore, node/Makefile, node/bin/node_cli.py,
  node/bin/node_usbc.py, library modules under node/lib/, unit tests
  under node/tests/, and governance docs under node/docs/. Keep all raw
  snapshots, distilled episodes, per-host state ledgers, and USB-C catalog/run
  artifacts gitignored under node/data/.
