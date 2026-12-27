# hostmon Changelog

All notable changes to hostmon are documented in this file.

## 0.1.0 - 2026-12-19

- **Workspace Monitoring Audit & Clean Boundaries:** Documented existing todo/
  bridge/test/probe monitoring and qs/ HostLayout/EventSchema contracts in
  hostmon/docs/DESIGN.md while keeping qs/ and todo/ untouched.
- **Project Scaffold & Governance:** Created hostmon/project.json (Option 1B,
  module imports, single-SUT tests), hostmon/.gitignore isolating hostmon/data/
  telemetry, zero-variable hostmon/Makefile (lint, sample, distill, status,
  watch), and 80-column zero-backtick hostmon/docs/{AGENTS,DESIGN,CHANGELOG}.md.
- **Stdlib Telemetry & QS Episode Architecture:** Defined the 10-class flat
  wmc.hostmon package, pre-persistence SecretScrubber, four cross-platform
  stdlib collectors (HostLoadSampler, ProcessScanner, NetFlowScanner,
  AppFocusSampler), monthly rotated JSONL SnapshotStore, and five-kind
  EpisodeDistiller targeting QsEvent compatibility.

## 2026-12-23 - HOSTMON-USBC

- **wmc.hostmon.usbc Subpackage:** Added 7-class USB-C cable and charger
  benchmark harness (PowerMath, KasaMeter, MacPdProbe, StorageBench,
  CableCatalog, BenchRunner, UsbcCli) with PEP 549 leaf exports and 1:1
  single-SUT unit tests.
- **Paths & CLI Entrypoint:** Added Paths.usbcDir(), zero-CWD CLI
  hostmon/bin/hostmon_usbc.py with <= 80-column TextTable scorecards and run
  history, and zero-variable Makefile targets (usbc-probe, usbc-tare,
  usbc-bench-%, usbc-scorecard, usbc-history).
- **Hygiene & Docs:** Added /data/usbc/ to hostmon/.gitignore and documented
  the USB-C harness architecture, safety guards, and rejected options in
  hostmon/docs/AGENTS.md and hostmon/docs/DESIGN.md.

## 2026-12-24 - USBC-MATRIX

- **Cross-Product Matrix Engine (PortCableMatrix):** Added timed multi-sample
  Cable x Port benchmarking with min/median/max PD wattage, voltage stability,
  E-Marker parity, link-speed tracking, Linux compute-farm JSON/JSONL fixture
  ingestion, and row-wide cable fault vs. column-wide port fault vs. transient
  PDO sag isolation persisted to hostmon/data/usbc/matrix_runs.jsonl.
- **Formatter Extraction & CLI/Make Surface:** Extracted UsbcFormatter to host
  <= 80-column formatProbe, formatReport, and formatMatrix TextTable grids
  (keeping UsbcCli well below the 750-line OO ceiling), wired BenchRunner and
  hostmon_usbc.py matrix subcommand, and added zero-variable make target
  usbc-matrix in hostmon/Makefile with 1:1 offline unit tests.
