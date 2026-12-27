# node Project Interface Index

Auto-generated on 2026-12-27 12:16:53. Attach alongside CLI scripts or WORKSPACE_INTERFACE.md
so AI collaborators can pinpoint exact class files before requesting source.

## 1. CLI Entrypoints (bin/)

- See node/docs/CLI.md and WORKSPACE_CLI.md for CLI flags, subcommands, and Make targets.
- Entrypoints (2): node_cli.py, node_usbc.py

## 2. Python Library Classes (lib/python/mxy/)

### node/lib/python/mxy/node/AppFocusSampler.py (251 lines, 10,068 bytes | Test: OK (node/tests/python/mxy/node/TestAppFocusSampler.py))

- Summary: Cross-platform foreground app and HID idle time telemetry collector.
- Class AppFocusSampler - Samples macOS foreground app and HID idle seconds, with Linux stub.
  - __init__(self, platform_name: Optional[str] = None, environ: Optional[Mapping[str, str]] = None, run_cmd: Optional[Callable[..., Any]] = None) -> None - Bind platform family, environment map, and subprocess seam.
  - parseHidIdle(cls, raw_text: str) -> Optional[float] - Parse ioreg HIDIdleTime nanoseconds into float idle seconds.
  - parseLsappinfo(cls, raw_text: str) -> Dict[str, Any] - Parse lsappinfo info text into app name, bundle_id, and pid.
  - parseOsascript(cls, raw_text: str) -> Dict[str, Any] - Parse pipe-delimited osascript frontmost process metadata.
  - parseLinuxFocus(cls, raw_text: str, backend: str = 'x11') -> Dict[str, Any] - Parse Wayland swaymsg JSON or X11 xdotool focus output.
  - sample(self) -> Dict[str, Any] - Sample foreground application and HID idle seconds for host OS.

### node/lib/python/mxy/node/CliRunner.py (323 lines, 12,930 bytes | Test: OK (node/tests/python/mxy/node/TestCliRunner.py))

- Summary: Zero-CWD CLI parser, TextTable formatter, and lint checker for hostmon.
- WMC Imports: mxy.core (log)
- Class CliRunner - Executes hostmon sample, watch, distill, status, and lint commands.
  - buildParser(cls) -> argparse.ArgumentParser - Construct zero-CWD ArgumentParser for node_cli.py.
  - formatSample(cls, res: Mapping[str, Any]) -> str - Render concise <=80-column summary and Output receipt for sample.
  - formatDistill(cls, res: Mapping[str, Any]) -> str - Render <=80-column TextTable summary and Output receipts for distill.
  - formatStatus(cls, res: Mapping[str, Any]) -> str - Render <=80-column TextTable status summary across monitored hosts.
  - runLint(cls, paths: Paths) -> Dict[str, Any] - Verify hostmon Python AST syntax, isolation, and config hygiene.
  - run(cls, argv: Optional[Sequence[str]] = None, runner: Optional[MonitorRunner] = None, out_stream: Optional[TextIO] = None, err_stream: Optional[TextIO] = None) -> int - Parse CLI arguments, execute subcommand, and return POSIX exit code.
  - main(cls, argv: Optional[Sequence[str]] = None) -> int - CLI entrypoint returning POSIX exit status.

### node/lib/python/mxy/node/EpisodeDistiller.py (470 lines, 19,187 bytes | Test: OK (node/tests/python/mxy/node/TestEpisodeDistiller.py))

- Summary: Transforms raw hostmon snapshots into compact QS transition episodes.
- Class EpisodeDistiller - Distills noisy host telemetry snapshots into QS episode JSONL rows.
  - __init__(self, idle_threshold_sec: float = DEFAULT_IDLE_THRESHOLD_SEC, burst_min_sec: float = DEFAULT_BURST_MIN_SEC, load_ratio_threshold: float = DEFAULT_LOAD_RATIO, proc_cpu_threshold: float = DEFAULT_PROC_CPU, max_gap_sec: float = DEFAULT_MAX_GAP_SEC, tz_name: Optional[str] = None) -> None - Configure idle, compute-burst, gap, and timezone thresholds.
  - emptyWatermark(cls) -> Dict[str, Any] - Return a clean initial distillation watermark state dictionary.
  - episodeId(cls, host: str, kind: str, ts: float, end_ts: float, title: str) -> str - Compute deterministic 24-hex episode_id for idempotent dedup.
  - distill(self, snapshots: Iterable[Mapping[str, Any]], watermark: Optional[Mapping[str, Any]] = None, finalize: bool = True) -> Tuple[List[Dict[str, Any]], Dict[str, Any]] - Distill chronological snapshots into QS episodes and next watermark.
  - toQsEvent(cls, episode: Mapping[str, Any], account: str = 'local') -> Dict[str, Any] - Project one hostmon episode into a 17-field QsEvent dictionary.

### node/lib/python/mxy/node/HostLoadSampler.py (283 lines, 10,845 bytes | Test: OK (node/tests/python/mxy/node/TestHostLoadSampler.py))

- Summary: Cross-platform stdlib CPU, memory, and disk load telemetry collector.
- Class HostLoadSampler - Samples CPU load, memory pressure, disk capacity, and block IO.
  - __init__(self, platform_name: Optional[str] = None, proc_root: Optional[str | Path] = None, disk_path: str = '/', run_cmd: Optional[Callable[..., Any]] = None, loadavg_fn: Optional[Callable[[], Tuple[float, float, float]]] = None, cpu_count_fn: Optional[Callable[[], Optional[int]]] = None, disk_usage_fn: Optional[Callable[[str], Any]] = None) -> None - Bind platform family, procfs root, and injectable OS seams.
  - parseMeminfo(cls, raw_text: str) -> Dict[str, Any] - Parse Linux /proc/meminfo text into memory and pressure summary.
  - parseVmStat(cls, raw_text: str, total_bytes: int = 0) -> Dict[str, Any] - Parse macOS vm_stat output with hw.memsize into memory summary.
  - parseDiskstats(cls, raw_text: str) -> Dict[str, Any] - Parse Linux /proc/diskstats into cumulative block IO counters.
  - parseIostat(cls, raw_text: str) -> Dict[str, Any] - Parse macOS iostat -Id output into cumulative disk IO counters.
  - sampleCpu(self) -> Dict[str, Any] - Collect 1m/5m/15m CPU load averages and logical core count.
  - sampleMemory(self) -> Dict[str, Any] - Collect host memory capacity, usage, and pressure percentage.
  - sampleDisk(self) -> Dict[str, Any] - Collect filesystem free capacity and cumulative block IO counters.
  - sample(self) -> Dict[str, Any] - Return a complete CPU, memory, and disk telemetry snapshot.

### node/lib/python/mxy/node/MonitorRunner.py (263 lines, 10,989 bytes | Test: OK (node/tests/python/mxy/node/TestMonitorRunner.py))

- Summary: Orchestrates host telemetry sampling, watch loops, distillation, and status.
- WMC Imports: mxy.core (log)
- Class MonitorRunner - Runs one-shot sampling, watch loops, QS distillation, and status.
  - __init__(self, paths: Optional[Paths] = None, store: Optional[SnapshotStore] = None, distiller: Optional[EpisodeDistiller] = None, load_sampler: Optional[HostLoadSampler] = None, proc_scanner: Optional[ProcessScanner] = None, net_scanner: Optional[NetFlowScanner] = None, focus_sampler: Optional[AppFocusSampler] = None, clock_fn: Optional[Callable[[], float]] = None, sleep_fn: Optional[Callable[[float], None]] = None, tz_name: Optional[str] = None, progress_stream: Optional[TextIO] = None) -> None - Bind Paths, collectors, SnapshotStore, EpisodeDistiller, and seams.
  - resolveHost(self, host: str = '') -> str - Resolve an explicit host slug or default to the local hostname.
  - sampleOnce(self, host: str = '', top_n: int = ProcessScanner.DEFAULT_TOP_N) -> Dict[str, Any] - Collect one full host snapshot, append raw JSONL, and update state.
  - distill(self, host: str = '', full: bool = False, quiet: bool = False, json_mode: bool = False) -> Dict[str, Any] - Distill raw hostmon snapshots into compact QS episode JSONL files.
  - watch(self, interval_sec: float = DEFAULT_INTERVAL_SEC, count: int = 0, host: str = '', distill_every: int = DEFAULT_DISTILL_EVERY, top_n: int = ProcessScanner.DEFAULT_TOP_N, quiet: bool = False, json_mode: bool = False) -> Dict[str, Any] - Continuously sample host telemetry with bounded progress output.
  - status(self, host: str = '') -> Dict[str, Any] - Return multi-host snapshot, episode, byte, and listener statistics.

### node/lib/python/mxy/node/NetFlowScanner.py (400 lines, 16,997 bytes | Test: OK (node/tests/python/mxy/node/TestNetFlowScanner.py))

- Summary: Cross-platform stdlib network traffic, socket, and listener scanner.
- Class NetFlowScanner - Samples interface traffic deltas, listeners, and remote endpoints.
  - __init__(self, platform_name: Optional[str] = None, proc_root: Optional[str | Path] = None, run_cmd: Optional[Callable[..., Any]] = None) -> None - Bind platform family, procfs root, and injectable command seam.
  - parseProcNetDev(cls, raw_text: str) -> Dict[str, Dict[str, int]] - Parse Linux /proc/net/dev into per-interface rx/tx counters.
  - parseNetstatIb(cls, raw_text: str) -> Dict[str, Dict[str, int]] - Parse macOS netstat -ib Link rows into per-interface counters.
  - computeDeltas(cls, prev: Optional[Mapping[str, Mapping[str, Any]]], curr: Mapping[str, Mapping[str, Any]]) -> Dict[str, Dict[str, int]] - Compute counter-wrap-safe interface byte and packet deltas.
  - classifyBind(cls, host: str) -> str - Classify bind address as loopback or exposed.
  - parseSsOutput(cls, raw_text: str) -> Dict[str, List[Dict[str, Any]]] - Parse Linux ss -tunap output into listeners and established peers.
  - parseLsofOutput(cls, raw_text: str) -> Dict[str, List[Dict[str, Any]]] - Parse macOS lsof -nP -i output into listeners and remote peers.
  - parseNetstatSock(cls, raw_text: str) -> Dict[str, List[Dict[str, Any]]] - Parse BSD/macOS netstat -an fallback for listeners and endpoints.
  - diffListeners(cls, prev: Iterable[Mapping[str, Any]], curr: Iterable[Mapping[str, Any]]) -> Dict[str, Any] - Detect added and removed listening sockets relative to baseline.
  - scan(self, prev_counters: Optional[Mapping[str, Mapping[str, Any]]] = None, prev_listeners: Optional[Iterable[Mapping[str, Any]]] = None) -> Dict[str, Any] - Sample interface deltas, sockets, exposure counts, and anomalies.

### node/lib/python/mxy/node/Paths.py (159 lines, 5,781 bytes | Test: OK (node/tests/python/mxy/node/TestPaths.py))

- Summary: Zero-CWD path resolver, host slug normalizer, and timestamp stamper.
- WMC Imports: mxy.core (workspace)
- Class Paths - Resolves hostmon directories, host slugs, and UTC/local timestamps.
  - __init__(self, projects_root: Optional[str | Path] = None, data_dir: Optional[str | Path] = None, environ: Optional[Mapping[str, str]] = None) -> None - Anchor hostmon workspace and data roots without Path.cwd().
  - dataDir(self) -> Path - Return active node/data root directory.
  - docsDir(self) -> Path - Return node/docs governance directory.
  - binDir(self) -> Path - Return node/bin executable CLI directory.
  - normalizeHost(cls, raw_host: Any) -> str - Normalize a hostname or slug into a safe lowercase host token.
  - localHost(cls, hostname_fn: Optional[Callable[[], str]] = None) -> str - Return normalized local host slug via socket.gethostname.
  - rawDir(self, host: str = '', ym: str = '') -> Path - Return node/data/raw[/<host>[/YYYY-MM]] directory path.
  - episodesDir(self, host: str = '', ym: str = '') -> Path - Return node/data/episodes[/<host>[/YYYY-MM]] directory path.
  - stateDir(self, host: str = '') -> Path - Return node/data/state[/<host>] directory path.
  - usbcDir(self) -> Path - Return node/data/usbc directory for USB-C benchmark artifacts.
  - resolveZone(cls, tz_name: Optional[str] = None) -> datetime.tzinfo - Resolve an IANA timezone or fall back to local system timezone.
  - stampNow(cls, epoch: Optional[float] = None, tz_name: Optional[str] = None) -> Dict[str, Any] - Build UTC float ts, local-offset iso, UTC iso, ym, and date_ymd.
  - formatRel(self, target_path: str | Path) -> str - Format target_path relative to projects_root when contained.

### node/lib/python/mxy/node/ProcessScanner.py (227 lines, 8,567 bytes | Test: OK (node/tests/python/mxy/node/TestProcessScanner.py))

- Summary: Cross-platform stdlib process table scanner with secret scrubbing.
- Class ProcessScanner - Scans active processes, scrubs command lines, and ranks consumers.
  - __init__(self, platform_name: Optional[str] = None, proc_root: Optional[str | Path] = None, run_cmd: Optional[Callable[..., Any]] = None, max_cmd_chars: int = DEFAULT_MAX_CMD_CHARS) -> None - Bind platform family, procfs fallback root, and subprocess seam.
  - parsePsLine(cls, raw_line: str, max_cmd_chars: int = DEFAULT_MAX_CMD_CHARS) -> Optional[Dict[str, Any]] - Parse one ps -axo row and scrub secrets from its command line.
  - parsePsOutput(cls, raw_text: str, max_cmd_chars: int = DEFAULT_MAX_CMD_CHARS) -> List[Dict[str, Any]] - Parse full ps -axo output into scrubbed process dictionaries.
  - scanProcfs(self) -> List[Dict[str, Any]] - Fallback Linux /proc process table reader when ps is unavailable.
  - summarize(cls, rows: Sequence[Dict[str, Any]], top_n: int = DEFAULT_TOP_N) -> Dict[str, Any] - Compute aggregate CPU/RSS totals and top-N consumer lists.
  - scan(self, top_n: int = DEFAULT_TOP_N, include_all: bool = False) -> Dict[str, Any] - Capture active process snapshot with secret scrubbing and totals.

### node/lib/python/mxy/node/SecretScrubber.py (262 lines, 9,374 bytes | Test: OK (node/tests/python/mxy/node/TestSecretScrubber.py))

- Summary: Pre-persistence secret scrubber and executable normalizer for hostmon.
- Class SecretScrubber - Scrubs credentials from process command lines and normalizes exes.
  - redact(cls, text: str) -> Dict[str, Any] - Scrub inline secrets from text and return text, count, categories.
  - redactText(cls, text: str) -> str - Return deterministically redacted string.
  - hasSecrets(cls, text: str) -> bool - Return True when text contains at least one scrubbable secret.
  - normalizeExe(cls, raw_exe: str, cmdline: str = '') -> str - Extract a clean executable basename from a process comm or cmdline.
  - scrubCmdline(cls, cmdline: str, exe: str = '', max_chars: int = 512) -> Dict[str, Any] - Normalize exe and scrub secrets from cmdline with length cap.
  - redactEnvMap(cls, env_map: Mapping[str, Any]) -> Dict[str, str] - Return a copy of env_map with sensitive keys or values redacted.

### node/lib/python/mxy/node/SnapshotStore.py (274 lines, 10,811 bytes | Test: OK (node/tests/python/mxy/node/TestSnapshotStore.py))

- Summary: Monthly rotated JSONL storage and atomic per-host state for hostmon.
- WMC Imports: mxy.core (workspace)
- Class SnapshotStore - Persists monthly raw snapshots, distilled episodes, and host state.
  - __init__(self, paths: Optional[Paths] = None) -> None - Bind hostmon.Paths resolver without relying on Path.cwd().
  - rawPath(self, host: str, ym: str) -> Path - Return monthly raw snapshots.jsonl path for host and YYYY-MM.
  - episodePath(self, host: str, ym: str) -> Path - Return monthly distilled episodes.jsonl path for host and YYYY-MM.
  - statePath(self, host: str) -> Path - Return atomic per-host state.json path.
  - appendSnapshot(self, snapshot: Mapping[str, Any]) -> Path - Append one operational snapshot to its monthly raw JSONL file.
  - appendEpisodes(self, host: str, episodes: Sequence[Mapping[str, Any]], dedup: bool = True, replace: bool = False) -> Dict[str, Any] - Append distilled QS episodes into monthly JSONL files by UTC ym.
  - iterSnapshots(self, host: str, ym: str = '', since_ts: float = 0.0) -> Iterator[Dict[str, Any]] - Stream raw snapshots for host in chronological month order.
  - iterEpisodes(self, host: str, ym: str = '', kind: str = '') -> Iterator[Dict[str, Any]] - Stream distilled QS episodes for host with optional kind filter.
  - loadState(self, host: str) -> Dict[str, Any] - Load per-host counters, listener baseline, and distill watermark.
  - saveState(self, host: str, state: Mapping[str, Any]) -> Path - Persist per-host state.json atomically via AtomicFileWriter.
  - listHosts(self) -> List[str] - Return sorted host slugs discovered across raw, episodes, and state.
  - hostStats(self, host: str) -> Dict[str, Any] - Compute snapshot, episode, byte, and listener totals for host.

### node/lib/python/mxy/node/usbc/BenchRunner.py (657 lines, 23,523 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestBenchRunner.py))

- Summary: Orchestrates USB-C cable/charger benchmarks across PD, Kasa, and storage.
- Class BenchRunner - Coordinates USB-C registration, taring, probing, benchmarks, and reports.
  - __init__(self, paths: Optional[node.Paths] = None, catalog: Optional[CableCatalog] = None, pd_probe: Optional[MacPdProbe] = None, storage_bench: Optional[StorageBench] = None, kasa_factory: Optional[Callable[..., KasaMeter]] = None, tz_name: Optional[str] = None, clock_fn: Optional[Callable[[], float]] = None, sleep_fn: Optional[Callable[[float], None]] = None) -> None - Bind Paths, CableCatalog, collectors, clock, and sleep seams.
  - registerItem(self, item_id: str, kind: str = 'cable', label: str = '', brand: str = '', length_m: Optional[float] = None, claimed_w: Optional[float] = None, claimed_gbps: Optional[float] = None, notes: str = '') -> Dict[str, Any] - Register or update a cable or charger in CableCatalog.
  - tareOutlet(self, outlet: int | str = 0, kasa_host: str = '', kasa_port: int = KasaMeter.DEFAULT_PORT, samples: int = 5, interval_sec: float = 0.25, mock_watts: Optional[float] = None, mock_series: Optional[Sequence[float]] = None, persist: bool = True) -> Dict[str, Any] - Measure idle AC baseline watts on a Kasa outlet and optionally save.
  - probeLive(self, device_match: str = '') -> Dict[str, Any] - Run one macOS USB-PD, E-Marker, and USB link-speed probe.
  - watchLive(self, interval_sec: float = UsbcWatch.DEFAULT_INTERVAL_SEC, count: int = 0, device_match: str = '', drop_v_threshold: float = UsbcWatch.DEFAULT_DROP_V, outlet: int | str = 0, kasa_host: str = '', kasa_port: int = KasaMeter.DEFAULT_PORT, tare_w: Optional[float] = None, mock_watts: Optional[float] = None, mock_series: Optional[Sequence[float]] = None, out_stream: Optional[TextIO] = None, quiet: bool = False, json_mode: bool = False) -> Dict[str, Any] - Continuously watch live USB-C PD, V-drop deltas, and optional AC.
  - runBench(self, item_id: str, kind: str = 'cable', outlet: int | str = 0, kasa_host: str = '', kasa_port: int = KasaMeter.DEFAULT_PORT, tare_w: Optional[float] = None, samples: int = 5, interval_sec: float = 0.25, mock_watts: Optional[float] = None, mock_series: Optional[Sequence[float]] = None, device_match: str = '', volume_dir: str = '', size_mb: int = StorageBench.DEFAULT_SIZE_MB, allow_any_path: bool = False, dc_v: Optional[float] = None, dc_i: Optional[float] = None, src_v: Optional[float] = None, load_v: Optional[float] = None, notes: str = '', persist: bool = True) -> Dict[str, Any] - Run combined USB-PD, AC, storage, and DC math benchmark for item.
  - scorecard(self, kind: str = '') -> Dict[str, Any] - Return aggregated scorecard rows across cataloged USB-C items.
  - history(self, item_id: str = '', limit: int = 20) -> Dict[str, Any] - Return recent timestamped benchmark run records from runs.jsonl.
  - recordPinout(self, cable_id: str, preset: str = '', lit_pins: Optional[Iterable[str]] = None, missing_pins: Optional[Iterable[str]] = None, short_pins: Optional[Iterable[str]] = None, shield_ok: Optional[bool] = None, notes: str = '', run_probe: bool = False, device_match: str = '', persist: bool = True) -> Dict[str, Any] - Record Treedix 24-LED pinout and optional SSD link cross-check.
  - runPair(self, charger_id: str, cable_id: str, load_v: float, dc_i: float, src_v: Optional[float] = None, idle_v: Optional[float] = None, ac_w: Optional[float] = None, tare_w: Optional[float] = None, net_ac_w: Optional[float] = None, outlet: int | str = 0, kasa_host: str = '', kasa_port: int = KasaMeter.DEFAULT_PORT, samples: int = 5, interval_sec: float = 0.25, mock_watts: Optional[float] = None, mock_series: Optional[Sequence[float]] = None, run_probe: bool = False, device_match: str = '', notes: str = '', persist: bool = True) -> Dict[str, Any] - Run paired charger+cable DC drop and tared AC-to-DC benchmark.
  - buildReport(self, cable_id: str = '', charger_id: str = '', run_probe: bool = False, device_match: str = '') -> Dict[str, Any] - Build combined cable continuity, mOhm, and pair efficiency report.
  - runMatrix(self, cables: Optional[Iterable[str]] = None, ports: Optional[Iterable[str]] = None, host_id: str = '', samples: int = PortCableMatrix.DEFAULT_SAMPLES, interval_sec: float = PortCableMatrix.DEFAULT_INTERVAL, device_match: str = '', expected_w: Optional[float] = None, expected_mbps: Optional[float] = None, fixture_path: str = '', interactive: bool = True, input_fn: Optional[Callable[[], str]] = None, out_stream: Optional[TextIO] = None, persist: bool = True) -> Dict[str, Any] - Run or load a multi-sample Cable x Port matrix and optionally persist.

### node/lib/python/mxy/node/usbc/CableCatalog.py (406 lines, 15,469 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestCableCatalog.py))

- Summary: Persistent USB-C cable/charger catalog and append-only benchmark ledger.
- WMC Imports: mxy.core (workspace)
- Class CableCatalog - Persists USB-C cable/charger metadata, tare state, and benchmark runs.
  - __init__(self, paths: Optional[node.Paths] = None, tz_name: Optional[str] = None, clock_fn: Optional[Callable[[], float]] = None) -> None - Bind node.Paths, timezone, and clock seam without Path.cwd().
  - catalogPath(self) -> Path - Return node/data/usbc/catalog.json path.
  - runsPath(self) -> Path - Return node/data/usbc/runs.jsonl append-only ledger path.
  - normalizeId(cls, raw_id: Any) -> str - Normalize an item slug into a safe lowercase identifier.
  - upsertItem(self, item_id: str, kind: str = 'cable', label: str = '', brand: str = '', length_m: Optional[float] = None, claimed_w: Optional[float] = None, claimed_gbps: Optional[float] = None, notes: str = '') -> Dict[str, Any] - Create or update a cable or charger entry in catalog.json.
  - getItem(self, item_id: str) -> Optional[Dict[str, Any]] - Return stored catalog record for item_id, or None when absent.
  - listItems(self, kind: str = '') -> List[Dict[str, Any]] - Return sorted catalog entries optionally filtered by kind.
  - saveTare(self, outlet: int | str, tare_rec: Mapping[str, Any]) -> Path - Persist latest Kasa outlet tare baseline into catalog.json.
  - loadTare(self, outlet: int | str) -> Optional[Dict[str, Any]] - Load cached Kasa outlet tare baseline from catalog.json, or None.
  - savePinout(self, cable_id: str, profile: Mapping[str, Any]) -> Path - Persist Treedix pin continuity profile for cable_id.
  - getPinout(self, cable_id: str) -> Optional[Dict[str, Any]] - Load stored Treedix continuity profile for cable_id, or None.
  - recordRun(self, item_id: str, run_data: Mapping[str, Any], kind: str = 'cable') -> Dict[str, Any] - Append one timestamped benchmark or pair run and update rollups.
  - iterRuns(self, item_id: str = '', limit: int = 0) -> Iterator[Dict[str, Any]] - Stream benchmark run records, optionally filtered and tail-capped.
  - buildScorecard(self, kind: str = '') -> List[Dict[str, Any]] - Build sorted flat scorecard rows across registered items.

### node/lib/python/mxy/node/usbc/KasaMeter.py (312 lines, 11,849 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestKasaMeter.py))

- Summary: TP-Link Kasa HS300 tared AC outlet poller with deterministic mock mode.
- Class KasaMeter - Polls TP-Link Kasa HS300 AC outlets via XOR-TCP or mock wattage feeds.
  - __init__(self, host: str = '', port: int = DEFAULT_PORT, timeout_sec: float = DEFAULT_TIMEOUT_SEC, transport_fn: Optional[Callable[[str, int, bytes], bytes]] = None, clock_fn: Optional[Callable[[], float]] = None, sleep_fn: Optional[Callable[[float], None]] = None, mock_watts: Optional[float] = None, mock_series: Optional[Sequence[float]] = None) -> None - Bind Kasa host, mock wattage feeds, and injectable I/O seams.
  - xorEncode(cls, payload: Any) -> bytes - Encode JSON dict or text into 4-byte framed Kasa XOR-autokey bytes.
  - xorDecode(cls, framed: bytes) -> Dict[str, Any] - Decode 4-byte framed Kasa XOR-autokey response into a JSON dict.
  - listOutlets(self) -> List[Dict[str, Any]] - Return HS300 child outlet descriptors with slot, id, alias, state.
  - readOutlet(self, outlet: int | str = 0) -> Dict[str, Any] - Read one AC power sample from the requested HS300 outlet or mock.
  - tareBaseline(self, outlet: int | str = 0, samples: int = 5, interval_sec: float = 0.25) -> Dict[str, Any] - Measure idle AC baseline wattage on outlet and cache tare_w.
  - pollDelta(self, outlet: int | str = 0, tare_w: Optional[float] = None, samples: int = 5, interval_sec: float = 0.25) -> Dict[str, Any] - Poll AC wattage under load and subtract tare_w for net_w delta.

### node/lib/python/mxy/node/usbc/LinuxUsbProbe.py (340 lines, 13,086 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestLinuxUsbProbe.py))

- Summary: Linux sysfs and lsusb USB link-speed inspector for downgraded SSD cables.
- Class LinuxUsbProbe - Inspects Linux USB link speeds via sysfs and lsusb to flag slow cables.
  - __init__(self, sysfs_root: Optional[str | Path] = None, run_cmd: Optional[Callable[..., Any]] = None) -> None - Bind injectable sysfs root directory and subprocess execution seam.
  - scanSysfs(self) -> List[Dict[str, Any]] - Scan /sys/bus/usb/devices for attached devices and link speeds.
  - parseLsusb(cls, raw_text: str) -> List[Dict[str, Any]] - Parse lsusb -t tree output into device speed and driver records.
  - detectDowngrades(cls, devices: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[str]] - Flag storage/SSD devices running on USB2 or degraded 5G links.
  - probe(self, device_match: str = '') -> Dict[str, Any] - Collect Linux USB link speeds and flag downgraded SSD cables.

### node/lib/python/mxy/node/usbc/MacPdProbe.py (576 lines, 21,386 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestMacPdProbe.py))

- Summary: macOS ioreg and system_profiler USB-PD, E-Marker, and link-speed parser.
- Class MacPdProbe - Parses macOS USB-PD wattage, E-Marker capability, and USB link speeds.
  - __init__(self, platform_name: Optional[str] = None, run_cmd: Optional[Callable[..., Any]] = None, linux_probe: Optional[LinuxUsbProbe] = None) -> None - Bind platform family, subprocess seam, and Linux USB probe.
  - parseCableVdo(cls, raw_vdo: Any) -> Dict[str, Any] - Decode 32-bit USB-PD Cable VDO for 3A/5A, 240W EPR, and speed.
  - parsePdoWord(cls, raw_pdo: Any) -> Dict[str, Any] - Decode 32-bit USB-PD Fixed/EPR PDO or APDO into V, A, and W.
  - parsePortState(cls, raw_text: str) -> Dict[str, Any] - Parse nested Adapter, CableCharacteristics, and PortCapabilities.
  - parseIoregPd(cls, raw_text: str) -> Dict[str, Any] - Parse AppleSmartBattery, IOPort, TransportState, and AppleTypeC.
  - parseSpPower(cls, raw_json: str) -> Dict[str, Any] - Parse system_profiler SPPowerDataType JSON for AC charger fields.
  - parseSpeedMbps(cls, raw_speed: Any) -> Optional[float] - Convert system_profiler link speed strings into float Mbps.
  - parseSpUsb(cls, raw_json: str) -> List[Dict[str, Any]] - Walk system_profiler SPUSBDataType JSON and extract device speeds.
  - probe(self, device_match: str = '') -> Dict[str, Any] - Collect macOS USB-PD/E-Marker or Linux USB link-speed telemetry.

### node/lib/python/mxy/node/usbc/PinContinuityProfile.py (463 lines, 17,065 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestPinContinuityProfile.py))

- Summary: Treedix 24-LED USB-C pin continuity model and SSD link cross-checker.
- Class PinContinuityProfile - Models Treedix 24-LED USB-C pin continuity and SSD link cross-checks.
  - normalizePin(cls, raw_pin: str) -> str - Normalize a USB-C pin label or Treedix silkscreen alias.
  - normalizePins(cls, pins: Optional[Iterable[str]]) -> List[str] - Return sorted unique canonical pin tokens from an iterable.
  - presetPins(cls, preset: str) -> List[str] - Return canonical lit pin list for a named Treedix LED preset.
  - analyzeLanes(cls, lit_pins: Iterable[str], missing_pins: Iterable[str] = (), short_pins: Iterable[str] = ()) -> Dict[str, Any] - Analyze power rails, CC, USB 2.0 pairs, and SuperSpeed lanes.
  - classify(cls, lit_pins: Iterable[str], missing_pins: Iterable[str] = (), short_pins: Iterable[str] = ()) -> Tuple[str, List[str]] - Classify Treedix LED continuity into one of 4 cable classes.
  - buildProfile(cls, cable_id: str, preset: str = '', lit_pins: Optional[Iterable[str]] = None, missing_pins: Optional[Iterable[str]] = None, short_pins: Optional[Iterable[str]] = None, shield_ok: Optional[bool] = None, notes: str = '', recorded_at: str = '') -> Dict[str, Any] - Build a normalized Treedix 24-LED continuity profile dictionary.
  - extractLinkInfo(cls, probe_result: Mapping[str, Any], device_match: str = '') -> Dict[str, Any] - Extract negotiated SSD link speed from macOS or Linux probe data.
  - crossCheckLink(cls, profile: Mapping[str, Any], probe_result: Mapping[str, Any], device_match: str = '') -> Dict[str, Any] - Cross-check Treedix continuity against macOS/Linux SSD link rate.

### node/lib/python/mxy/node/usbc/PortCableMatrix.py (698 lines, 26,537 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestPortCableMatrix.py))

- Summary: Multi-sample Cable x Port USB-C matrix sampler and anomaly classifier.
- Class PortCableMatrix - Runs timed Cable x Port matrices and isolates sag, cable, and port faults.
  - __init__(self, paths: Optional[node.Paths] = None, probe_fn: Optional[Callable[..., Dict[str, Any]]] = None, clock_fn: Optional[Callable[[], float]] = None, sleep_fn: Optional[Callable[[float], None]] = None, input_fn: Optional[Callable[[], str]] = None, out_stream: Optional[TextIO] = None, tz_name: Optional[str] = None) -> None - Bind Paths, probe callable, clock, sleep, input, and stream seams.
  - matrixPath(self) -> Path - Return node/data/usbc/matrix_runs.jsonl append-only ledger path.
  - summarizeCell(cls, cable_id: str, port_id: str, host_id: str, raw_samples: Sequence[Mapping[str, Any]], expected_w: Optional[float] = None, expected_mbps: Optional[float] = None) -> Dict[str, Any] - Compute multi-sample PD, voltage, E-Marker, and link cell stats.
  - sampleCell(self, cable_id: str, port_id: str, host_id: str = '', samples: int = DEFAULT_SAMPLES, interval_sec: float = DEFAULT_INTERVAL, device_match: str = '', expected_w: Optional[float] = None, expected_mbps: Optional[float] = None) -> Dict[str, Any] - Collect N timed probe samples for one (cable, host, port) cell.
  - loadFixture(cls, fixture_path: str | Path, expected_w: Optional[float] = None, expected_mbps: Optional[float] = None) -> Dict[str, Any] - Load JSON or JSONL matrix fixture and classify Cable x Port faults.
  - runWalk(self, cables: Iterable[str], ports: Iterable[str], host_id: str = '', samples: int = DEFAULT_SAMPLES, interval_sec: float = DEFAULT_INTERVAL, device_match: str = '', expected_w: Optional[float] = None, expected_mbps: Optional[float] = None, interactive: bool = True) -> Dict[str, Any] - Walk Cable x Port combinations interactively or in batch mode.
  - classifyMatrix(cls, cells: Sequence[Mapping[str, Any]], expected_w: Optional[float] = None, expected_mbps: Optional[float] = None, meta: Optional[Mapping[str, Any]] = None) -> Dict[str, Any] - Build Cable x Port matrix grid and classify row, column, and sag faults.
  - saveRun(self, report: Mapping[str, Any]) -> Dict[str, Any] - Append one timestamped matrix report to node/data/usbc/matrix_runs.jsonl.

### node/lib/python/mxy/node/usbc/PowerEfficiencyCalc.py (391 lines, 14,157 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestPowerEfficiencyCalc.py))

- Summary: Loaded DC resistance and tared AC-to-DC charger efficiency calculator.
- Class PowerEfficiencyCalc - Computes cable mOhm resistance, charger efficiency, and run rollups.
  - gradeResistance(cls, loop_mohm: Optional[float], v_drop_v: Optional[float], dc_i: Optional[float] = None) -> Tuple[str, List[str]] - Grade cable loop resistance (mOhm) and voltage drop per USB-IF.
  - calcResistance(cls, load_v: float, dc_i: float, src_v: Optional[float] = None, idle_v: Optional[float] = None) -> Dict[str, Any] - Compute loaded DC cable loop resistance (mOhm) and I2R loss.
  - calcEfficiency(cls, load_v: float, dc_i: float, ac_w: Optional[float] = None, tare_w: Optional[float] = None, net_ac_w: Optional[float] = None) -> Dict[str, Any] - Compute tared Kasa HS300 + YOJOCK AC-to-DC charger efficiency.
  - evaluatePair(cls, charger_id: str, cable_id: str, load_v: float, dc_i: float, src_v: Optional[float] = None, idle_v: Optional[float] = None, ac_w: Optional[float] = None, tare_w: Optional[float] = None, net_ac_w: Optional[float] = None) -> Dict[str, Any] - Evaluate combined cable mOhm resistance and charger efficiency.
  - summarizeCableResistance(cls, runs: Iterable[Mapping[str, Any]]) -> List[Dict[str, Any]] - Aggregate loaded mOhm resistance and max V-drop per cable ID.
  - summarizePairEfficiency(cls, runs: Iterable[Mapping[str, Any]]) -> List[Dict[str, Any]] - Aggregate AC-to-DC charger efficiency and V-drop per pair.

### node/lib/python/mxy/node/usbc/PowerMath.py (170 lines, 6,257 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestPowerMath.py))

- Summary: Inline DC V/I efficiency, cable resistance, and USB-C tier math.
- Class PowerMath - Computes USB-C DC power, efficiency, loop resistance, and tier labels.
  - dcWatts(cls, volts: float, amps: float) -> float - Compute inline DC power in watts from non-negative voltage and amps.
  - efficiency(cls, dc_w: float, ac_w: float) -> Optional[float] - Compute AC-to-DC efficiency ratio (dc_w / ac_w), or None if <= 0.
  - voltageDrop(cls, src_v: float, load_v: float) -> float - Compute cable voltage drop (src_v - load_v) in volts.
  - loopResistance(cls, v_drop: float, amps: float) -> Optional[float] - Compute round-trip cable loop resistance (ohms) from V drop and A.
  - cableLoss(cls, amps: float, ohms: float) -> float - Compute resistive I2R power dissipation in watts along a cable.
  - powerTier(cls, watts: Optional[float]) -> str - Classify USB-PD wattage into a concise standard capability tier.
  - linkTier(cls, speed_mbps: Optional[float]) -> str - Classify negotiated USB/Thunderbolt link speed (Mbps) into a tier.
  - evaluate(cls, net_ac_w: Optional[float] = None, dc_v: Optional[float] = None, dc_i: Optional[float] = None, src_v: Optional[float] = None, load_v: Optional[float] = None, pd_w: Optional[float] = None, speed_mbps: Optional[float] = None) -> Dict[str, Any] - Compute inline DC metrics, efficiencies, tiers, and anomaly flags.

### node/lib/python/mxy/node/usbc/StorageBench.py (185 lines, 6,538 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestStorageBench.py))

- Summary: Bounded sequential write and read MB/s benchmark for external volumes.
- Class StorageBench - Measures bounded sequential MB/s throughput on mounted USB-C volumes.
  - __init__(self, platform_name: Optional[str] = None, clock_fn: Optional[Callable[[], float]] = None, chunk_bytes: int = CHUNK_BYTES) -> None - Bind platform family, monotonic clock seam, and I/O chunk size.
  - validateTarget(cls, target_dir: str | Path, allow_any_path: bool = False) -> Path - Validate target_dir exists and is a safe external volume mount.
  - tryNoCache(self, fd: int) -> bool - Attempt macOS F_NOCACHE on fd and return True if applied.
  - measureWrite(self, file_path: Path, total_bytes: int) -> Dict[str, Any] - Write total_bytes sequentially with fsync and return MB/s stats.
  - measureRead(self, file_path: Path, total_bytes: int) -> Dict[str, Any] - Read file_path sequentially in chunks and return MB/s stats.
  - run(self, target_dir: str | Path, size_mb: int = DEFAULT_SIZE_MB, allow_any_path: bool = False) -> Dict[str, Any] - Run bounded sequential write+read benchmark and clean up scratch.

### node/lib/python/mxy/node/usbc/UsbcCli.py (710 lines, 30,372 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestUsbcCli.py))

- Summary: Zero-CWD CLI parser and <=80-column TextTable formatter for USB-C bench.
- WMC Imports: mxy.core (log)
- Class UsbcCli - Executes USB-C register, tare, probe, bench, scorecard, and history.
  - buildParser(cls) -> argparse.ArgumentParser - Construct zero-CWD ArgumentParser for node_usbc.py.
  - formatProbe(cls, res: Mapping[str, Any]) -> str - Render concise <=80-column summary of a live USB-C probe.
  - formatWatch(cls, res: Mapping[str, Any]) -> str - Render concise <=80-column aggregate summary for a watch session.
  - formatBench(cls, res: Mapping[str, Any]) -> str - Render concise <=80-column summary and Output receipt for bench.
  - formatScorecard(cls, res: Mapping[str, Any]) -> str - Render <=80-column TextTable scorecard across cataloged USB-C items.
  - formatHistory(cls, res: Mapping[str, Any]) -> str - Render <=80-column TextTable of recent benchmark runs.
  - formatPinout(cls, res: Mapping[str, Any]) -> str - Render concise <=80-column Treedix pinout and cross-check summary.
  - formatPairRun(cls, res: Mapping[str, Any]) -> str - Render concise <=80-column pair resistance and efficiency summary.
  - formatReport(cls, res: Mapping[str, Any]) -> str - Render <=80-column cable continuity/mOhm and pair efficiency tables.
  - formatMatrix(cls, res: Mapping[str, Any]) -> str - Render <=80-column Cable x Port matrix, faults, and Output receipt.
  - run(cls, argv: Optional[Sequence[str]] = None, runner: Optional[BenchRunner] = None, out_stream: Optional[TextIO] = None, err_stream: Optional[TextIO] = None, in_stream: Optional[TextIO] = None) -> int - Parse CLI arguments, execute USB-C subcommand, and return exit code.
  - main(cls, argv: Optional[Sequence[str]] = None) -> int - CLI entrypoint returning POSIX exit status.

### node/lib/python/mxy/node/usbc/UsbcFormatter.py (221 lines, 9,344 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestUsbcFormatter.py))

- Summary: <=80-column TextTable formatters for USB-C probes, reports, and matrices.
- WMC Imports: mxy.core (log)
- Class UsbcFormatter - Renders <=80-column USB-C probe, report, and Cable x Port tables.
  - formatProbe(cls, res: Mapping[str, Any]) -> str - Render concise <=80-column summary of a live USB-C probe.
  - formatReport(cls, res: Mapping[str, Any]) -> str - Render <=80-column cable continuity/mOhm and pair efficiency tables.
  - formatMatrix(cls, res: Mapping[str, Any]) -> str - Render <=80-column Cable x Port matrix, faults, and Output receipt.

### node/lib/python/mxy/node/usbc/UsbcWatch.py (305 lines, 11,461 bytes | Test: OK (node/tests/python/mxy/node/usbc/TestUsbcWatch.py))

- Summary: Continuous 1-2s USB-C PD, E-Marker, link-speed, and voltage-drop watcher.
- Class UsbcWatch - Samples live USB-C telemetry continuously and tracks PDO/V-drop deltas.
  - __init__(self, probe_fn: Optional[Callable[..., Dict[str, Any]]] = None, clock_fn: Optional[Callable[[], float]] = None, sleep_fn: Optional[Callable[[float], None]] = None, kasa_meter: Optional[KasaMeter] = None, tz_name: Optional[str] = None) -> None - Bind probe callable, clock, sleep, optional KasaMeter, and tz.
  - diffSample(cls, prev: Optional[Mapping[str, Any]], curr: Mapping[str, Any], peak_v: Optional[float] = None, drop_v_threshold: float = DEFAULT_DROP_V) -> Dict[str, Any] - Compute per-tick V/A/W deltas, peak sag, PDO changes, and alerts.
  - formatRow(cls, sample: Mapping[str, Any]) -> str - Format one timestamped <=80-column watch sample line.
  - summarize(cls, samples: Sequence[Mapping[str, Any]], interrupted: bool = False) -> Dict[str, Any] - Aggregate voltage range, max sag, peak watts, and PDO changes.
  - watch(self, interval_sec: float = DEFAULT_INTERVAL_SEC, count: int = 0, device_match: str = '', drop_v_threshold: float = DEFAULT_DROP_V, outlet: int | str = 0, tare_w: float = 0.0, out_stream: Optional[TextIO] = None, quiet: bool = False, json_mode: bool = False) -> Dict[str, Any] - Stream live USB-C samples every interval_sec until count or Ctrl-C.
