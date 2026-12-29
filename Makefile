# This computer's own settings, if it has any: fewer test workers and a memory limit on one
# that a full run could fill (docs/DEVELOPMENT.md). CI and most computers have no such file.
-include $(HOME)/.config/themi/make.mk

# Uses .venv if present, otherwise the python on PATH (as in CI).
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
PYTEST := $(PYTHON) -m pytest
# Tests run in parallel, one worker per CPU (pytest-xdist), each file kept on one worker.
# PARALLEL= runs them in one process, e.g. to debug with pdb.
TEST_WORKERS ?= auto
PARALLEL ?= -n $(TEST_WORKERS) --dist loadfile
# What the parallel runs are started through, e.g. tools/limited_run.sh 6G. Empty: nothing.
TEST_RUNNER ?=
# The unit, integration and scenario tests: what test-all and cov run.
TESTS := tests/unit tests/integration tests/scenarios
# CI splits them across runners: SPLIT=1/2 runs the first half, SPLIT=2/2 the rest
# (pytest-split, balanced by the times in .test_durations; make durations refreshes them).
SPLIT ?=
SPLIT_ARGS = $(if $(SPLIT),--splits $(word 2,$(subst /, ,$(SPLIT))) --group $(word 1,$(subst /, ,$(SPLIT))))
# More pytest options for test, test-py and test-changed, e.g. PYTEST_ARGS=--ff (last
# failures first) or PYTEST_ARGS='-x -k gram'.
PYTEST_ARGS ?=
# Override to pin a specific interpreter, e.g. make venv VENV_PYTHON=/path/to/python3.13
VENV_PYTHON ?= python3

.PHONY: golden venv install fmt lint test test-all test-py test-changed test-live evals router-eval naming-eval cov cov-run cov-report durations pictures dev dev-reset dev-invite dev-prod fresh fresh-reset

venv:
	$(VENV_PYTHON) -m venv .venv

install:
	$(PYTHON) -m pip install -e '.[dev]'

fmt:
	$(PYTHON) -m ruff format .
	$(PYTHON) -m ruff check --fix .

lint:
	$(PYTHON) -m ruff format --check .
	$(PYTHON) -m ruff check .
	$(PYTHON) -m pyright --pythonpath "$$($(PYTHON) -c 'import sys; print(sys.executable)')"
	$(PYTHON) tools/check_clock.py
	$(PYTHON) tools/check_layers.py
	$(PYTHON) tools/check_mail.py
	$(PYTHON) tools/check_packs.py
	$(PYTHON) tools/check_tables.py
	$(PYTHON) tools/check_words.py
	$(PYTHON) tools/prompts.py check

test:
	$(TEST_RUNNER) $(PYTEST) $(PARALLEL) $(PYTEST_ARGS) tests/unit

test-all: test-py
	@if command -v node >/dev/null 2>&1; then \
		node --test extension/safeway/tests/*.test.js; \
	else \
		echo "Node isn't installed: skipping the Safeway extension tests."; \
	fi

test-py:
	$(TEST_RUNNER) $(PYTEST) $(PARALLEL) $(SPLIT_ARGS) $(PYTEST_ARGS) $(TESTS)

# While working: only the tests that run code changed since the last test-changed
# (pytest-testmon, its record in .testmondata). testmon sees Python only, so for a changed
# template, stylesheet, script or golden file the tests that read it run too, whichever
# testmon picked (AR1c, tools/changed_tests.py); for anything else that isn't Python (a
# migration, pyproject.toml) every test runs, and the record is brought up to date. The
# first run is a full one too. test-all is still the check before a commit.
test-changed:
	@extra="$$($(PYTHON) tools/changed_tests.py)" || exit 1; \
	if [ "$$extra" = all ]; then \
		$(TEST_RUNNER) $(PYTEST) $(PARALLEL) --testmon-noselect $(PYTEST_ARGS) $(TESTS); \
	else \
		status=0; \
		$(TEST_RUNNER) $(PYTEST) $(PARALLEL) --testmon $(PYTEST_ARGS) $(TESTS) || status=1; \
		if [ -n "$$extra" ]; then \
			$(TEST_RUNNER) $(PYTEST) $(PARALLEL) --testmon-noselect $(PYTEST_ARGS) $$extra || status=1; \
		fi; \
		exit $$status; \
	fi

# After adding or speeding up a lot of tests, so CI's halves stay even. Commit the file.
durations:
	$(TEST_RUNNER) $(PYTEST) $(PARALLEL) $(TESTS) --store-durations --clean-durations

test-live:
	$(PYTEST) tests/live --run-live

# make evals PROVIDER=gemini (or claude, ollama, openai_compat); see tests/evals/README.md
# One slice at a time: make evals EVAL_ARGS='-k energy'
PROVIDER ?= gemini
evals:
	$(PYTEST) tests/evals --run-evals --provider $(PROVIDER) $(EVAL_ARGS)

# P3: how well the tool groups are chosen, over the eval cases (no model, no keys)
router-eval:
	$(PYTEST) tests/scenarios/test_router_eval.py -k recall -s -q

# P8a: how the "which task?" word check does on the naming cases (no model, no keys)
naming-eval:
	$(PYTHON) -c 'from tests.evals.naming import *; print(format_naming(score(load_naming_cases(), word_check)))'

cov:
	$(MAKE) cov-run
	$(MAKE) cov-report

# cov in two halves, for CI: each runner does cov-run SPLIT=n/2 and keeps its .coverage.*
# files, and one more gathers them all and does cov-report.
cov-run:
	$(PYTHON) -m coverage erase
	$(TEST_RUNNER) $(PYTHON) -m coverage run -m pytest $(PARALLEL) $(SPLIT_ARGS) $(TESTS)

cov-report:
	$(PYTHON) -m coverage combine -q
	$(PYTHON) -m coverage report
	$(PYTHON) tools/check_coverage.py

# Themi on this computer, chatting through the Telegram simulator at http://localhost:8090.
# Dev data lives in data/dev/; see tools/dev/runner.py. Outside services are played by the
# test fakes (D5a); FAKES=0 runs without them.
# CR16: make dev TEMPLATE=work, MODULES="-safeway,+travel", or CONFIG=path/to/themi.toml
dev:
	$(PYTHON) -m tools.dev $(if $(filter 0,$(FAKES)),--no-fakes) \
		$(if $(TEMPLATE),--template $(TEMPLATE)) $(if $(MODULES),--modules="$(MODULES)") \
		$(if $(CONFIG),--config $(CONFIG))

dev-reset:
	$(PYTHON) -m tools.dev reset

# A new Themi, as someone installing it meets it: the claim code, the key, an empty
# Modules page. Its data is in data/fresh/, and it runs there, so the repo's .env (the
# real bot token and keys) isn't read. `make fresh-reset` starts it over.
FRESH_DIR := $(CURDIR)/data/fresh
FRESH_PYTHON := $(if $(wildcard .venv/bin/python),$(CURDIR)/.venv/bin/python,python3)
fresh:
	@mkdir -p $(FRESH_DIR)
	cd $(FRESH_DIR) && THEMI_DB_PATH=$(FRESH_DIR)/themi.db $(FRESH_PYTHON) -m themi run

fresh-reset:
	@if lsof -t $(FRESH_DIR)/themi.db >/dev/null 2>&1; then \
		echo "That Themi is still running: stop it (Ctrl-C) first."; exit 1; \
	fi
	rm -rf $(FRESH_DIR)
	@echo "Gone. \`make fresh\` starts a new Themi, with a new claim code."

# D4: dev on a fresh, cleaned copy of the Pi's data (data/dev-prod). BACKUP=latest copies
# from the encrypted backups instead; KEEP=1 runs on the copy already there.
dev-prod:
	$(PYTHON) -m tools.dev prod $(if $(BACKUP),--from-backup $(BACKUP)) $(if $(KEEP),--keep)

# make dev-invite NAME=Sam, then send /start <code> as "Someone new" in the simulator
dev-invite:
	$(PYTHON) -m tools.dev invite "$(NAME)"


# The README's pictures (docs/images), taken again from a demo family in a headless Chrome.
# Some of them: make pictures ONLY=wall (or cook, sitter, website, drawn...). Look at them, and
# at the README's words about them, before committing.
ONLY ?=
pictures:
	$(PYTEST) tests/pictures/readme.py -q -s $(if $(ONLY),-k "$(ONLY)")

# CR1: write the golden files again (tests/golden); say why in the commit.
golden:
	THEMI_WRITE_GOLDEN=1 $(PYTEST) tests/scenarios/test_golden.py tests/unit/test_day_card.py tests/unit/test_week_card.py tests/unit/test_weather_card.py tests/unit/test_chore_card.py tests/unit/test_baby_pictures.py tests/unit/test_plan_card.py tests/unit/test_list_card.py tests/unit/test_task_card.py tests/unit/test_usage_card.py tests/scenarios/test_recipe_card.py tests/scenarios/test_gram_weights.py -q
