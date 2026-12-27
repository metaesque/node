# WORKSPACE INVENTORY: projects
Scope: node | Listed Files: 62 (601.5K) | Collapsed Cache Dirs: 3 (3 files)

## node (5 files, 13.9K)
- .gitignore | 546B 36L 12-27
- LICENSE | 10.5K 190L 12-27
- Makefile | 2.2K 52L 12-26
- project.json | 141B 9L 12-26 | json:dict(name,version,style)
- README.md | 533B 21L 12-27

## node/bin (2 files, 1.7K)
- node_cli.py | 849B 31L 12-26 | cli; fn:buildParser,main
- node_usbc.py | 848B 31L 12-26 | cli; fn:buildParser,main

## node/data (0 files, 0B)
- [cache/archive] episodes/ | 1 files, 1.2K (collapsed)
- [cache/archive] raw/ | 1 files, 40.4K (collapsed)
- [cache/archive] state/ | 1 files, 7.9K (collapsed)

## node/data/usbc (2 files, 3.9K)
- catalog.json | 1.6K 73L 12-24 | json:dict(schema_version,items,tare,+1)
- matrix_runs.jsonl | 2.3K 1L 12-24

## node/docs (5 files, 65.5K)
- AGENTS.md | 4.0K 61L 12-26
- CHANGELOG.md | 2.4K 45L 12-24
- CLI.md | 2.0K 34L 12-26
- DESIGN.md | 18.4K 300L 12-27
- INTERFACE.md | 38.6K 316L 12-27

## node/lib/python/mxy/node (11 files, 113.2K)
- __init__.py | 401B 12L 12-26
- AppFocusSampler.py | 9.8K 251L 12-19 | ✓test; cls:AppFocusSampler(5m:parseHidIdle,parseLsappinfo,parseOsascript,parseLinuxFocus,sample)
- CliRunner.py | 12.6K 323L 12-26 | ✓test; cls:CliRunner(7m:buildParser,formatSample,formatDistill,formatStatus,runLint,run,main)
- EpisodeDistiller.py | 18.7K 470L 12-19 | ✓test; cls:EpisodeDistiller(4m:emptyWatermark,episodeId,distill,toQsEvent)
- HostLoadSampler.py | 10.6K 283L 12-19 | ✓test; cls:HostLoadSampler(8m:parseMeminfo,parseVmStat,parseDiskstats,parseIostat,sampleCpu,sampleMemory,sampleDisk,sample)
- MonitorRunner.py | 10.7K 263L 12-26 | ✓test; cls:MonitorRunner(5m:resolveHost,sampleOnce,distill,watch,status)
- NetFlowScanner.py | 16.6K 400L 12-19 | ✓test; cls:NetFlowScanner(9m:parseProcNetDev,parseNetstatIb,computeDeltas,classifyBind,parseSsOutput,parseLsofOutput,parseNetstatSock,diffListeners,+1)
- Paths.py | 5.6K 159L 12-26 | ✓test; cls:Paths(12m:dataDir,docsDir,binDir,normalizeHost,localHost,rawDir,episodesDir,stateDir,+4)
- ProcessScanner.py | 8.4K 227L 12-19 | ✓test; cls:ProcessScanner(5m:parsePsLine,parsePsOutput,scanProcfs,summarize,scan)
- SecretScrubber.py | 9.2K 262L 12-19 | ✓test; cls:SecretScrubber(6m:redact,redactText,hasSecrets,normalizeExe,scrubCmdline,redactEnvMap)
- SnapshotStore.py | 10.6K 274L 12-26 | ✓test; cls:SnapshotStore(11m:rawPath,episodePath,statePath,appendSnapshot,appendEpisodes,iterSnapshots,iterEpisodes,loadState,+3)

## node/lib/python/mxy/node/usbc (14 files, 202.6K)
- __init__.py | 406B 12L 12-26
- BenchRunner.py | 23.0K 657L 12-26 | ✓test; cls:BenchRunner(11m:registerItem,tareOutlet,probeLive,watchLive,runBench,scorecard,history,recordPinout,+3)
- CableCatalog.py | 15.1K 406L 12-26 | ✓test; cls:CableCatalog(13m:catalogPath,runsPath,normalizeId,upsertItem,getItem,listItems,saveTare,loadTare,+5)
- KasaMeter.py | 11.6K 312L 12-23 | ✓test; cls:KasaMeter(6m:xorEncode,xorDecode,listOutlets,readOutlet,tareBaseline,pollDelta)
- LinuxUsbProbe.py | 12.8K 340L 12-24 | ✓test; cls:LinuxUsbProbe(4m:scanSysfs,parseLsusb,detectDowngrades,probe)
- MacPdProbe.py | 20.9K 576L 12-24 | ✓test; cls:MacPdProbe(8m:parseCableVdo,parsePdoWord,parsePortState,parseIoregPd,parseSpPower,parseSpeedMbps,parseSpUsb,probe)
- PinContinuityProfile.py | 16.7K 463L 12-24 | ✓test; cls:PinContinuityProfile(8m:normalizePin,normalizePins,presetPins,analyzeLanes,classify,buildProfile,extractLinkInfo,crossCheckLink)
- PortCableMatrix.py | 25.9K 698L 12-26 | ✓test; cls:PortCableMatrix(7m:matrixPath,summarizeCell,sampleCell,loadFixture,runWalk,classifyMatrix,saveRun)
- PowerEfficiencyCalc.py | 13.8K 391L 12-24 | ✓test; cls:PowerEfficiencyCalc(6m:gradeResistance,calcResistance,calcEfficiency,evaluatePair,summarizeCableResistance,summarizePairEfficiency)
- PowerMath.py | 6.1K 170L 12-23 | ✓test; cls:PowerMath(8m:dcWatts,efficiency,voltageDrop,loopResistance,cableLoss,powerTier,linkTier,evaluate)
- StorageBench.py | 6.4K 185L 12-23 | ✓test; cls:StorageBench(5m:validateTarget,tryNoCache,measureWrite,measureRead,run)
- UsbcCli.py | 29.7K 710L 12-26 | ✓test; cls:UsbcCli(12m:buildParser,formatProbe,formatWatch,formatBench,formatScorecard,formatHistory,formatPinout,formatPairRun,+4)
- UsbcFormatter.py | 9.1K 221L 12-26 | ✓test; cls:UsbcFormatter(3m:formatProbe,formatReport,formatMatrix)
- UsbcWatch.py | 11.2K 305L 12-26 | ✓test; cls:UsbcWatch(4m:diffSample,formatRow,summarize,watch)

## node/tests/python/mxy/node (10 files, 71.7K)
- TestAppFocusSampler.py | 5.7K 148L 12-26 | cli; cls:TestAppFocusSampler(10m)
- TestCliRunner.py | 8.9K 248L 12-26 | cli; cls:_FakeLoad(1m),_FakeProc(1m),+3
- TestEpisodeDistiller.py | 9.3K 205L 12-26 | cli; cls:TestEpisodeDistiller(11m)
- TestHostLoadSampler.py | 6.8K 171L 12-26 | cli; cls:TestHostLoadSampler(9m)
- TestMonitorRunner.py | 7.4K 193L 12-26 | cli; cls:_StubLoad(1m),_StubProc(1m),+3
- TestNetFlowScanner.py | 8.8K 185L 12-26 | cli; cls:TestNetFlowScanner(12m)
- TestPaths.py | 6.1K 153L 12-26 | cli; cls:TestPaths(13m)
- TestProcessScanner.py | 5.7K 142L 12-26 | cli; cls:TestProcessScanner(7m)
- TestSecretScrubber.py | 4.8K 118L 12-26 | cli; cls:TestSecretScrubber(9m)
- TestSnapshotStore.py | 8.2K 177L 12-26 | cli; cls:TestSnapshotStore(13m)

## node/tests/python/mxy/node/usbc (13 files, 129.0K)
- TestBenchRunner.py | 16.6K 422L 12-26 | cli; cls:_FakeProbe(1m),_FakeStorage(1m),+1
- TestCableCatalog.py | 8.9K 210L 12-26 | cli; cls:TestCableCatalog(11m)
- TestKasaMeter.py | 5.8K 159L 12-26 | cli; cls:TestKasaMeter(8m)
- TestLinuxUsbProbe.py | 7.7K 204L 12-26 | cli; cls:TestLinuxUsbProbe(6m)
- TestMacPdProbe.py | 14.0K 335L 12-26 | cli; cls:TestMacPdProbe(14m)
- TestPinContinuityProfile.py | 8.0K 204L 12-26 | cli; cls:TestPinContinuityProfile(10m)
- TestPortCableMatrix.py | 14.0K 351L 12-26 | cli; cls:TestPortCableMatrix(13m)
- TestPowerEfficiencyCalc.py | 6.3K 155L 12-26 | cli; cls:TestPowerEfficiencyCalc(8m)
- TestPowerMath.py | 5.3K 132L 12-26 | cli; cls:TestPowerMath(12m)
- TestStorageBench.py | 4.1K 106L 12-26 | cli; cls:TestStorageBench(7m)
- TestUsbcCli.py | 26.5K 743L 12-26 | cli; cls:_StubProbe(1m),_StubStorage(1m),+1
- TestUsbcFormatter.py | 4.9K 132L 12-26 | cli; cls:TestUsbcFormatter(5m)
- TestUsbcWatch.py | 6.8K 196L 12-26 | cli; cls:TestUsbcWatch(8m)
