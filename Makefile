UV_CACHE_DIR ?= $(CURDIR)/.uv-cache
UV_AVAILABLE := $(shell command -v uv >/dev/null 2>&1 && echo yes || echo no)

ifneq ($(wildcard ./.venv/bin/python),)
PYTHON := ./.venv/bin/python
RUFF := ./.venv/bin/ruff
else ifneq ($(wildcard ./venv/bin/python),)
PYTHON := ./venv/bin/python
RUFF := ./venv/bin/ruff
else
PYTHON := python3
endif

ifeq ($(UV_AVAILABLE),yes)
PIP := UV_CACHE_DIR=$(UV_CACHE_DIR) uv pip
PIP_INSTALL := $(PIP) install --python $(PYTHON)
else
PIP := $(PYTHON) -m pip
PIP_INSTALL := $(PIP) install
endif

.PHONY: install
install:
	$(PIP_INSTALL) --require-hashes -r requirements.txt

# requirements.txt is the pip-compatible export of the complete dev environment.
REQUIREMENTS_EXPORT = UV_CACHE_DIR=$(UV_CACHE_DIR) uv export --locked --extra dev --no-emit-project --format requirements.txt --no-header

.PHONY: requirements-export
requirements-export:
	@$(REQUIREMENTS_EXPORT) --output-file requirements.txt > /dev/null

.PHONY: requirements-check
requirements-check:
	@requirements_tmp="$$(mktemp)"; \
	trap 'rm -f "$$requirements_tmp"' EXIT; \
	$(REQUIREMENTS_EXPORT) --output-file "$$requirements_tmp" > /dev/null && \
	diff -u requirements.txt "$$requirements_tmp"

.PHONY: test
test:
	$(PYTHON) -m pytest

.PHONY: run-backend
run-backend:
	$(PYTHON) -m uvicorn api.main:app --reload --port 8000

.PHONY: run-frontend
run-frontend:
	cd web && pnpm dev

.PHONY: web-lint
web-lint:
	cd web && pnpm lint

.PHONY: web-complexity-check
web-complexity-check:
	cd web && pnpm complexity-check

.PHONY: web-ui-language-check
web-ui-language-check:
	cd web && pnpm ui-language-check

.PHONY: web-test
web-test:
	cd web && pnpm test

.PHONY: web-typecheck
web-typecheck:
	cd web && pnpm typecheck

.PHONY: web-build
web-build:
	cd web && pnpm build

.PHONY: web-verify
web-verify:
	cd web && pnpm verify

.PHONY: lint
lint:
	@if [ -n "$(RUFF)" ] && [ -x "$(RUFF)" ]; then \
		$(RUFF) check . --force-exclude; \
	elif command -v ruff >/dev/null 2>&1; then \
		ruff check . --force-exclude; \
	else \
		echo "ruff is not installed. Create a virtual environment, then run: make install"; \
		exit 1; \
	fi

.PHONY: arch-check
arch-check:
	$(PYTHON) -m scripts.checks.arch_check

.PHONY: bloat-check
bloat-check:
	$(PYTHON) -m scripts.checks.bloat_check

.PHONY: script-entrypoint-check
script-entrypoint-check:
	$(PYTHON) -m scripts.checks.script_entrypoints_check

.PHONY: safety-traceability-check
safety-traceability-check:
	$(PYTHON) -m scripts.checks.safety_traceability_check

.PHONY: security-traceability-check
security-traceability-check:
	$(PYTHON) -m scripts.checks.security_traceability_check

.PHONY: docs-check
docs-check:
	$(PYTHON) -m scripts.checks.documentation_check

.PHONY: format
format:
	@if [ -n "$(RUFF)" ] && [ -x "$(RUFF)" ]; then \
		$(RUFF) format . --force-exclude; \
	elif command -v ruff >/dev/null 2>&1; then \
		ruff format . --force-exclude; \
	else \
		echo "ruff is not installed. Create a virtual environment, then run: make install"; \
		exit 1; \
	fi

.PHONY: run-local
run-local:
	LLM_PROVIDER=openrouter DATABASE_PATH=./tmp/local.db EMBEDDING_PREFER_LOCAL=true $(PYTHON) -m uvicorn api.main:app --reload --port 8000

.PHONY: run-dev
run-dev:
	LLM_PROVIDER=gemini $(PYTHON) -m uvicorn api.main:app --reload --port 8000

.PHONY: db-init
db-init:
	$(PYTHON) -m shared.db.connection

.PHONY: db-migrate
db-migrate:
	$(PYTHON) -m shared.db.connection

.PHONY: db-validate-migrate
db-validate-migrate:
	$(PYTHON) -m shared.db.connection

.PHONY: db-reset
db-reset:
	@DB_PATH="$$( $(PYTHON) -c "from shared.db.connection import DEFAULT_DB_PATH; print(DEFAULT_DB_PATH)" )"; \
	ROOT="$$(pwd -P)"; \
	if [ "$${ENV:-}" = "prod" ] || [ "$${ENV:-}" = "production" ]; then \
		echo "Refusing to reset DB in production environment (ENV=$${ENV})."; \
		exit 1; \
	fi; \
	case "$$DB_PATH" in \
		"$$ROOT"/*) ;; \
		*) if [ "$${CONFIRM_DB_RESET:-}" != "1" ]; then \
			echo "DB path '$$DB_PATH' is outside repo. Re-run with CONFIRM_DB_RESET=1 to override."; \
			exit 1; \
		   fi ;; \
	esac; \
	rm -f "$$DB_PATH"; \
	$(PYTHON) -m shared.db.connection

.PHONY: db-path
db-path:
	@$(PYTHON) -c "from shared.db.connection import DEFAULT_DB_PATH; print(DEFAULT_DB_PATH)"

.PHONY: seed-demo
seed-demo:
	$(PYTHON) -m scripts.seed.seed_demo_competitors

.PHONY: seed-canonical
seed-canonical:
	$(PYTHON) -m scripts.seed.seed_canonical_intent_specs

.PHONY: seed-demo-acme
seed-demo-acme:
	$(PYTHON) -m scripts.seed.seed_demo_acme

.PHONY: loop-maintenance
loop-maintenance:
	$(PYTHON) -m scripts.ops.run_learning_loop_maintenance

.PHONY: agent-runtime-tick
agent-runtime-tick:
	$(PYTHON) -m scripts.ops.run_agent_runtime_worker

.PHONY: agent-runtime-scheduler
agent-runtime-scheduler:
	$(PYTHON) -m scripts.ops.run_agent_runtime_scheduler
