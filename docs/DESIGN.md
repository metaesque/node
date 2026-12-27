# Host Telemetry & QS Episode Bridge (hostmon): Design

## 1. Overview & Objectives

The hostmon project provides lightweight, security-aware, and resource-aware
host telemetry across macOS workstations (peridot) and Linux AI compute cluster
nodes (control, compute, spark1, spark2), paired with a two-tier episode
distiller ready for Quantified Self (qs) ingestion and a repeatable USB-C
cable and charger benchmark harness (mxy.node.usbc).

1. **Zero Heavy Dependencies:** Rely strictly on Python 3 stdlib and mxy.core
   so collectors and USB-C benchmarks run cleanly across Darwin arm64 and Linux
   x86_64/arm64 nodes without psutil, PyObjC, python-kasa, or compiled wheels.
2. **Security & Privacy First:** Detect new or removed listening TCP/UDP
   sockets, track active remote endpoints, classify bind exposure (loopback vs
   wildcard/exposed), and scrub inline secrets from process command lines
   before writing snapshots to disk.
3. **Two-Tier Signal Distillation:** Separate high-frequency operational raw
   snapshots from compact, human-meaningful QS transition and interval episodes
   so qs daily ledgers capture attention, idle periods, network context,
   sustained compute bursts, and security posture changes without raw polling
   noise.
4. **Hardware Power & Link Verification:** Benchmark USB-C cables and chargers
   repeatable end-to-end across tared Kasa HS300 AC wall power, macOS USB-PD
   and E-Marker negotiation, bounded external-volume sequential MB/s, and
   inline DC V/I efficiency and loop-resistance math.

## 2. Existing Workspace Monitoring & Observability Audit

Before bootstrapping hostmon, an audit of todo/, qs/, common/, and parent
workspace directories established what observability machinery already exists
and where strict boundaries must hold:

- **todo HodoBridgeHandler (/status) & BridgeRuntimeCoordinator:** The
  localhost 127.0.0.1:8766 ChelaX companion bridge tracks request sequencing,
  per-project reader/writer locks, active_operations state, per-account Gemini
  quota caches, lock-free StatusSnapshotCache metrics, and DaemonCodeWatchdog
  Python mtime hot-reload health. It does not sample host CPU, memory, disk IO,
  process tables, network byte counters, or macOS HID focus.
- **todo SeatbeltTestRunner & BridgeDiagnosticsAndProbeRoutes:** These modules
  execute short-lived jailed unit tests (macOS sandbox-exec and Linux
  bubblewrap via OsPlatformAdapter), serve on-demand read-only ProbeRunner
  checks, and capture bounded GemX UI anomaly snapshots and issue bundles. They
  are request-driven workflow diagnostics, not continuous host telemetry.
- **todo Network & Service Utilities:** NetworkEgressDoctor and
  TailscaleCoexistenceManager already define the canonical four-node Linux AI
  cluster list (control, compute, spark1, spark2) and test VPN/IPv6/Tailscale
  reachability; ServiceSupervisor and LaunchdServiceManager manage user-scope
  launchd and systemd units; DaemonLogRotator rotates daemon logs; and
  TestHealthLedger plus port-7707 HealthPortalServer track unit-test and
  MetaMedia canary sweeps.
- **Workspace Parent & QS Host Conventions:** Parent directory .. contains
  sibling bin/, data/, and projects/. Inside qs/, qs/data/raw/host is a
  symlink to ~/etc/qs/input/host organized by host directory
  (such as peridot). mxy.qs.streams.HostLayout provides symlink-safe per-host
  discovery and America/Edmonton localization, mxy.qs.streams.bash.SecretRedactor
  defines deterministic pre-persistence secret tags, and mxy.qs.proto.EventSchema
  defines the canonical 17-field QsEvent Tier-2 proto3 schema.

### Clean Project Boundary Lines

- **hostmon Owns:** Periodic host resource sampling, scrubbed process table
  snapshots, interface traffic deltas, listening socket and remote endpoint
  audits, macOS foreground app and HID idle sampling, monthly raw JSONL
  storage, raw-to-episode distillation, and USB-C cable/charger benchmarking
  under node/data/.
- **todo Keeps:** Mode B capture routing, Seatbelt test and probe execution,
  sprint orchestration, launchd/systemd unit supervision, and test-health
  sweeps. hostmon never imports mxy.tasks and never modifies todo/.
- **qs Keeps:** Personal Takeout archival, Tier-1 CAS pack-shards, Tier-2
  QsEvent .pbl.gz daily ledgers, and cross-stream Digital Twin queries. hostmon
  never imports mxy.qs and never modifies qs/; integration happens strictly
  through the stable JSONL episode contract defined in Section 5.

## 3. Architecture & Cross-Platform Stdlib Collectors

hostmon uses a flat 10-class PEP 420 package under
node/lib/python/mxy/node/ with leaf PEP 549 PackageExports and a thin
zero-CWD CLI entrypoint at node/bin/node_cli.py:

- **Paths:** Wraps mxy.core.workspace.BaseWorkspacePaths without Path.cwd(),
  normalizes host slugs (stripping trailing .local from hostnames), resolves
  node/data/{raw,episodes,state}/<host>/ and node/data/usbc/, and stamps
  unambiguous UTC float ts, local-offset ISO-8601 iso, and UTC YYYY-MM buckets.
- **SecretScrubber:** Redacts URL credentials, Authorization and inline Bearer
  tokens, provider API keys, curl -u pairs, CLI password/token flags, and
  sensitive environment assignments while preserving shell $VAR references, and
  normalizes executable basenames from raw command lines.
- **HostLoadSampler:** Collects load averages (1m, 5m, 15m via os.getloadavg),
  logical core count, memory pressure and RSS/available summary (/proc/meminfo
  on Linux; sysctl hw.memsize plus vm_stat on Darwin), and root disk free plus
  cumulative block IO counters (shutil.disk_usage plus /proc/diskstats on Linux
  or iostat -Id on Darwin).
- **ProcessScanner:** Captures active process snapshots (pid, ppid, user,
  cpu_pct, rss_kb, exe, scrubbed cmdline, redacted_count) via ps -axo
  pid=,ppid=,user=,pcpu=,rss=,comm=,args= across macOS and Linux with /proc
  fallback when ps is unavailable, returning top CPU/RSS consumers and totals.
- **NetFlowScanner:** Parses per-interface rx/tx bytes and packets from
  /proc/net/dev (Linux) or netstat -ib (Darwin), computes counter-wrap-safe
  deltas against prior per-host counters, collects active TCP/UDP listening
  ports and established remote endpoints (ss -tunap on Linux; lsof -nP -i and
  netstat -an fallback on Darwin), classifies bind scope (loopback vs exposed),
  and detects added or removed listeners via diffListeners.
- **AppFocusSampler:** On Darwin, queries ioreg -c IOHIDSystem -d 4 for
  HIDIdleTime (nanoseconds to float seconds) and lsappinfo (with osascript
  fallback) for foreground application name, bundle_id, and pid. On Linux,
  supports optional X11/Wayland hooks (xdotool/swaymsg when DISPLAY or
  WAYLAND_DISPLAY is active) and degrades cleanly to a headless stub with
  supported=false on SSH cluster nodes.
- **SnapshotStore, EpisodeDistiller, MonitorRunner, & CliRunner:** Coordinate
  monthly JSONL storage, atomic state persistence, incremental distillation,
  progress-reporting watch/distill loops, and <= 80-column TextTable output.

## 4. Two-Tier Monthly Storage & Timestamp Contract

Runtime telemetry is partitioned by canonical host slug and UTC month under
gitignored node/data/:

- **Tier-1 Raw Operational Snapshots:**
  node/data/raw/<host>/YYYY-MM/snapshots.jsonl stores append-only JSONL
  snapshots containing schema_version, host, platform, ts (UTC float seconds),
  iso (local-offset ISO-8601 string such as 2026-12-19T16:15:00-07:00), load,
  processes, net, and focus sections.
- **Tier-2 Distilled QS Episodes:**
  node/data/episodes/<host>/YYYY-MM/episodes.jsonl stores compact transition
  and interval JSONL records emitted by EpisodeDistiller.
- **Per-Host State Sidecars:** node/data/state/<host>/state.json persists
  the latest net_counters map, listener_baseline set, and incremental
  distill_watermark (last_ts, open_focus, open_idle, open_burst, last_net_ctx)
  atomically via mxy.core.workspace.AtomicFileWriter.

## 5. QS Episode Distillation & Future Ingestion Bridge

EpisodeDistiller converts noisy periodic snapshots into five compact QS episode
kinds carrying ts (UTC float), iso (local-offset ISO-8601), end_ts, end_iso,
duration_sec, episode_id (deterministic SHA-256 prefix), host, kind, title,
significance, privacy_tier, tags, metrics, and attrs:

- **app_focus:** Coalesces contiguous identical foreground application samples
  into bounded dwell intervals (splitting on app switch or sample gap above
  max_gap_sec) with app, bundle_id, and host in attrs.
- **hid_idle:** Emits idle intervals whenever HID idle time crosses the
  configured threshold (default 300s) and closes when activity resumes or
  samples end, recording peak idle_sec in metrics.
- **net_context:** Emits network context transition events when active primary
  interface, exposure posture, or established remote endpoint set shifts
  materially, recording rx/tx delta bytes and endpoint counts in metrics.
- **compute_burst:** Emits sustained high-load intervals strictly when load1
  exceeds threshold (default >= 0.75 * core_count or top process cpu_pct >=
  80.0) continuously for > 60.0 seconds, capturing peak_load1, peak_cpu_pct,
  and top_exe.
- **security_listener_change:** Emits immediate high-significance point events
  whenever listening TCP/UDP sockets are added or removed relative to baseline,
  tagging exposed non-loopback binds with security and exposed tags.

### Future qs Integration Contract (No qs/ Changes in This Sprint)

Every episode record includes a deterministic toQsEvent projection aligned 1:1
with mxy.qs.proto.EventSchema (stream='hostmon', event_kind=kind,
start_epoch_ms=int(round(ts*1000)), end_epoch_ms=int(round(end_ts*1000)),
date_ymd derived from UTC ts, entity_ref='<host>:<kind>', metrics floats,
attrs strings, and empty payload_json). In a future qs sprint, a thin adapter
under qs/lib/python/mxy/qs/streams/hostmon/ can read
node/data/episodes/<host>/YYYY-MM/episodes.jsonl (or symlinked
qs/data/raw/host/<host>/hostmon/*.jsonl) directly into qs Tier-2 .pbl.gz daily
ledgers with zero schema translation loss.

## 6. USB-C Cable & Charger Benchmark Harness (mxy.node.usbc)

The USB-C harness lives in a cohesive 11-class PEP 420 leaf subpackage under
node/lib/python/mxy/node/usbc/ paired with zero-CWD CLI entrypoint
node/bin/node_usbc.py and gitignored storage under node/data/usbc/:

- **KasaMeter (Tared AC Outlet Poller):** Implements the local TP-Link Kasa
  HS300 TCP port 9999 protocol (4-byte big-endian length prefix plus seed-171
  XOR-autokey cipher) for system.get_sysinfo child outlet discovery and
  emeter.get_realtime polling, normalizing both v1 (W/V/A) and v2 (mW/mV/mA)
  firmware schemas. Supports deterministic mock_watts and mock_series feeds,
  idle baseline taring (tareBaseline mean/stdev), and net load delta polling
  (pollDelta subtracting cached or explicit tare_w) over injectable transport,
  clock, and sleep seams.
- **MacPdProbe (macOS USB-PD, EPR VDO, & Link Speed):** Executes read-only
  ioreg (AppleSmartBattery, IOPort, IOPortTransportState, AppleTypeC) and
  system_profiler (SPPowerDataType, SPUSBDataType JSON) via an injectable
  run_cmd seam. Decodes 32-bit USB-PD Cable VDO bitfields (3A/5A, 240W/48V EPR,
  and speed rating) and 32-bit Fixed/EPR/PPS PDO words, parses nested
  AppleRawAdapterDetails, CableCharacteristics, and PortCapabilities blocks,
  and resolves current Amps from explicit adapter/port keys, PDO words,
  InstantAmperage, or watts/voltage fallback even on AC wall chargers where
  USB link_tier is none. Delegates Linux hosts to LinuxUsbProbe and degrades
  cleanly to supported=false on unsupported OS families.
- **LinuxUsbProbe (Sysfs & lsusb SSD Cable Inspector):** Scans
  /sys/bus/usb/devices via an injectable sysfs_root seam for negotiated speed
  (Mbps), USB version, vendor/product metadata, lane counts, and Mass Storage
  or UAS interface class 08, enriching or falling back via lsusb -t topology
  parsing. Flags external SSDs and storage enclosures negotiating <= 480 Mbps
  (downgraded_ssd_usb2) or USB 3.1/3.2 links stuck at 5 Gbps
  (downgraded_ssd_cable) so slow cables on farm hosts surface immediately.
- **UsbcWatch (Continuous 1-2s PDO & Voltage-Drop Watcher):** Polls live USB-C
  telemetry and optional Kasa AC wattage on a 1.5s default interval with
  injectable probe_fn, clock_fn, sleep_fn, and kasa_meter seams. Computes
  per-tick V/A/W deltas, peak-to-current voltage sag, PDO contract transitions,
  and voltage-drop alerts (default 0.3V threshold), streaming timestamped <= 80
  column rows safely across Ctrl-C and emitting an aggregate session summary.
- **StorageBench (Bounded External-Volume Throughput):** Measures sequential
  write and read MB/s using 1 MiB chunk buffers, explicit os.fsync, optional
  macOS F_NOCACHE via fcntl, strict 1..256 MB bounds (default 32 MB), and
  guaranteed scratch-file cleanup. Refuses system root paths and requires an
  external volume mount (/Volumes/, /media/, /mnt/, or /run/media/) unless
  allow_any_path is explicitly opted in.
- **PowerMath (Inline DC V/I & Efficiency Math):** Computes inline DC watts
  (V * I), AC-to-DC wall efficiency (dc_w / net_ac_w), cable voltage drop
  (src_v - load_v), round-trip loop resistance (v_drop / dc_i), resistive I2R
  dissipation, delivery efficiency, anomaly warnings (eta > 1.0, loop
  resistance > 0.35 ohm, or negative voltage drop), and concise power/link tier
  labels (240W-EPR through <15W; USB4-80G through USB1).
- **PinContinuityProfile (Treedix 24-LED & SSD Cross-Check):** Models all 24
  USB-C receptacle pins (4 GND, 4 VBUS, CC1/CC2, DP1/DN1/DP2/DN2, TX1/RX1 and
  TX2/RX2 SuperSpeed differential pairs, and SBU1/SBU2) with silkscreen alias
  normalization and named presets (charge_only, usb2_480m, usb3_1lane,
  usb3_full, tb4_24pin). Classifies every cable into charge_only, usb2_480m,
  usb3_superspeed, or short_or_open_fault (flagging shorts, open power or CC
  rails, and half-wired differential pairs), and cross-checks saved continuity
  against macOS MacPdProbe and Linux LinuxUsbProbe SSD link speeds via
  crossCheckLink.
- **PowerEfficiencyCalc (Loaded mOhm & Charger Efficiency):** Reuses PowerMath
  primitives to compute loaded DC loop resistance in milliohms (mOhm) from
  dual-point (src_v minus load_v) or idle-sag (idle_v minus load_v) readings
  at 0.01 mOhm resolution, per-conductor mOhm, I2R cable heat loss, and USB-IF
  grades (pass <= 250 mOhm and <= 0.50 V; warn <= 500 mOhm and <= 0.75 V; fail
  above threshold or negative drop). Computes tared Kasa HS300 plus YOJOCK
  AC-to-DC charger efficiency (dc_w, net_ac_w, efficiency_pct, conv_loss_w,
  and physical sanity warnings) and exposes pure summarizeCableResistance and
  summarizePairEfficiency rollup helpers.
- **CableCatalog, BenchRunner, & UsbcCli:** Persist cable/charger metadata,
  Treedix pinouts, outlet tare baselines, and best/average rollups atomically
  in node/data/usbc/catalog.json via mxy.core.workspace.AtomicFileWriter,
  append timestamped benchmark and pair runs (UTC ts + local-offset iso) to
  node/data/usbc/runs.jsonl, expose recordPinout, runPair, and buildReport
  alongside watchLive and runBench, and render <= 80-column
  mxy.core.log.TextTable outputs across register, tare, probe, watch, bench,
  scorecard, history, pinout, pair-run, and report subcommands plus
  make -C hostmon usbc-watch and make -C hostmon usbc-report.

### SuperSpeed Wire Fault Cross-Check Matrix

PinContinuityProfile.crossCheckLink pairs Treedix 24-LED continuity with live
or captured macOS and Linux negotiated SSD link rates to isolate bad cables:

- **bad_superspeed_wire:** Continuity is short_or_open_fault (broken or
  asymmetric TX/RX SuperSpeed pair or rail fault); confirms physical cable
  wire defect when an SSD falls back to <= 480 Mbps or degraded 5 Gbps.
- **expected_usb2_cable:** Continuity is charge_only or usb2_480m and link is
  <= 480 Mbps; cable is operating as wired with no SuperSpeed lanes present.
- **signal_or_port_degraded:** Continuity is usb3_superspeed (intact SS lanes)
  yet host negotiates <= 480 Mbps or flags downgrade; isolates shielding,
  impedance, port dirt, or SSD enclosure issues rather than an open wire.
- **superspeed_verified:** Continuity is usb3_superspeed and negotiated link
  is >= 5 Gbps with zero downgrade flags.
- **pinout_mismatch:** Continuity is charge_only or usb2_480m yet host
  negotiates >= 5 Gbps, signaling a stale or mislabeled cable profile.
- **no_device_detected:** Probe payload contains no matching USB device speed.

## 7. Evaluated Options & Why Rejected

- **psutil / PyObjC Native Dependencies (Rejected):** Requiring compiled C
  extensions or Apple framework bindings adds virtualenv friction across
  control, compute, spark1, spark2, and Seatbelt test jails. Python 3 stdlib
  parsing of /proc, sysctl, vm_stat, iostat, ps, ss, lsof, netstat, and ioreg
  covers 100% of required metrics with zero external installs.
- **python-kasa Third-Party Dependency (Rejected):** Pulling async third-party
  smart-home libraries violates hostmon's stdlib-only invariant and complicates
  jailed unit tests. The HS300 local XOR-autokey TCP framing is ~30 lines of
  deterministic stdlib Python with clean injectable transport and mock seams.
- **Unbounded dd / Raw Block-Device Benchmarks (Rejected):** Running raw block
  benchmarks risks destructive writes to boot disks or exhausting flash wear on
  portable SSDs. StorageBench enforces a 256 MB hard ceiling, external mount
  prefix checks, and guaranteed scratch-file deletion.
- **Embedding Telemetry Inside todo/ or qs/ (Rejected):** Mixing continuous
  host resource/security polling into todo/ violates separation from the bridge
  orchestrator, while embedding raw collectors inside qs/ couples high-frequency
  operational noise to personal Takeout archival and violates concurrency
  boundaries. A flat sibling hostmon project preserves clean isolation.
- **Direct Raw Snapshot Ingestion Into qs Tier-2 (Rejected):** Writing 30-second
  process and interface polls straight into qs .pbl.gz daily ledgers creates
  > 100k noisy rows per host per month. Two-tier storage keeps raw operational
  JSONL in node/data/raw/ and feeds only distilled episodes to qs.

## 8. Tracked vs. Gitignored File Classification

- **Tracked in Git:** node/project.json, node/.gitignore,
  node/Makefile, node/bin/node_cli.py, node/bin/node_usbc.py,
  all modules under node/lib/python/mxy/node/ and
  node/lib/python/mxy/node/usbc/, 1:1 Test*.py mirrors under
  node/tests/python/mxy/node/ and node/tests/python/mxy/node/usbc/,
  and governance docs under node/docs/.
- **Gitignored:** node/data/ (raw snapshots, distilled episodes, per-host
  state JSON, and USB-C catalog/runs under node/data/usbc/),
  node/node_bundle*.txt, node/node_data.txt, __pycache__/,
  *.py[cod], .DS_Store, *.bak, *.tmp, *.done, and *.quarantined.
