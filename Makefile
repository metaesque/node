PROJECT_DESC := Cross-platform security and resource host telemetry with QS bridge

include ../.Makefile.inherit

.PHONY: lint sample distill status watch \
	usbc-probe usbc-watch usbc-tare usbc-scorecard usbc-history \
	usbc-report usbc-matrix

lint: ## Verify hostmon Python syntax, AST hygiene, and stdlib-only imports
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_cli.py" lint

sample: ## Collect one host telemetry snapshot and append monthly raw JSONL
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_cli.py" sample

distill: ## Distill raw hostmon snapshots into compact QS episode JSONL
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_cli.py" distill

distill-%: ## Distill raw snapshots for one host slug (e.g. distill-peridot)
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_cli.py" distill --host "$*"

status: ## Print <=80-column host telemetry, snapshot, episode, and listener table
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_cli.py" status

status-%: ## Print hostmon status filtered to one host slug (e.g. status-spark1)
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_cli.py" status --host "$*"

watch: ## Continuously collect host snapshots every 30s with periodic distillation
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_cli.py" watch --interval 30 --distill-every 10

usbc-probe: ## Probe live USB-PD wattage, E-Marker, and USB link speeds
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_usbc.py" probe

usbc-watch: ## Continuously watch USB-PD, voltage drop deltas, and link speeds (1.5s)
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_usbc.py" watch --interval 1.5

usbc-tare: ## Measure and cache Kasa HS300 idle AC baseline watts (outlet 0)
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_usbc.py" tare

usbc-bench-%: ## Run USB-C benchmark for one catalog slug (e.g. usbc-bench-owc-1m)
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_usbc.py" bench "$*"

usbc-scorecard: ## Print <=80-column USB-C cable and charger scorecard table
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_usbc.py" scorecard

usbc-history: ## Print <=80-column recent USB-C benchmark run history table
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_usbc.py" history

usbc-report: ## Print <=80-column USB-C pinout, mOhm, and efficiency tables
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_usbc.py" report

usbc-matrix: ## Run interactive multi-sample Cable x Port USB-C matrix walk
	@$(PYTHON) "$(PROJECT_DIR)/bin/node_usbc.py" matrix
