# node CLI & Make Target Reference

Auto-generated Zero-CWD CLI and Make target index for node.

## 1. Make Targets

- **make -C node lint** - Verify hostmon Python syntax, AST hygiene, and stdlib-only imports
- **make -C node sample** - Collect one host telemetry snapshot and append monthly raw JSONL
- **make -C node distill** - Distill raw hostmon snapshots into compact QS episode JSONL
- **make -C node distill-%** (pattern) - Distill raw snapshots for one host slug (e.g. distill-peridot)
- **make -C node status** - Print =80-column host telemetry, snapshot, episode, and listener table
- **make -C node status-%** (pattern) - Print hostmon status filtered to one host slug (e.g. status-spark1)
- **make -C node watch** - Continuously collect host snapshots every 30s with periodic distillation
- **make -C node usbc-probe** - Probe live USB-PD wattage, E-Marker, and USB link speeds
- **make -C node usbc-watch** - Continuously watch USB-PD, voltage drop deltas, and link speeds (1.5s)
- **make -C node usbc-tare** - Measure and cache Kasa HS300 idle AC baseline watts (outlet 0)
- **make -C node usbc-bench-%** (pattern) - Run USB-C benchmark for one catalog slug (e.g. usbc-bench-owc-1m)
- **make -C node usbc-scorecard** - Print =80-column USB-C cable and charger scorecard table
- **make -C node usbc-history** - Print =80-column recent USB-C benchmark run history table
- **make -C node usbc-report** - Print =80-column USB-C pinout, mOhm, and efficiency tables
- **make -C node usbc-matrix** - Run interactive multi-sample Cable x Port USB-C matrix walk
- **Inherited (.Makefile.inherit):** help, test, index, bundle, bundle-dl, bundle-tests, scan, build, version-check, release-preflight, clean-temp, clean

## 2. CLI Entrypoints (bin/)

### node/bin/node_cli.py

- **Summary:** Zero-CWD CLI entrypoint for hostmon host telemetry and QS episode bridge.
- **Invoke:** python3 node/bin/node_cli.py

### node/bin/node_usbc.py

- **Summary:** Zero-CWD CLI entrypoint for hostmon USB-C cable and charger benchmarks.
- **Invoke:** python3 node/bin/node_usbc.py
