# The Clutch Index — top-level tasks.
# Pipeline commands run from ./pipeline inside the project virtualenv.

PYTHON  ?= python3
VENV    := .venv
PY      := $(abspath $(VENV))/bin/python
PIPE    := cd pipeline &&

.PHONY: help setup data db model score export build-data test lint format clean serve og

help: ## List available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

$(VENV)/bin/python:
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/pip install --upgrade pip
	$(VENV)/bin/pip install -r pipeline/requirements.txt

setup: $(VENV)/bin/python ## Create the virtualenv and install pipeline dependencies

data: setup ## Download fresh Cricsheet data and rebuild the DuckDB database
	$(PIPE) $(PY) -m clutch data

db: setup ## Rebuild the DuckDB database from already-downloaded data (no network)
	$(PIPE) $(PY) -m clutch data --skip-download

model: setup ## Train and validate the win-probability models (~5 min); writes reports/model/
	$(PIPE) $(PY) -m clutch model

score: setup ## Score every ball with the saved model, no retraining (after adding a competition)
	$(PIPE) $(PY) -m clutch score

export: setup ## Leverage, WPA, Clutch Index and robustness check; writes site/data/
	$(PIPE) $(PY) -m clutch export

build-data: data model export ## Run the whole pipeline end to end: download, build, model, export

test: setup ## Run pipeline tests
	$(PIPE) $(PY) -m pytest

PORT ?= 8000

serve: ## Serve the static site locally
	$(PYTHON) -m http.server $(PORT) --bind 127.0.0.1 --directory site

CHROME ?= /Applications/Google Chrome.app/Contents/MacOS/Google Chrome

og: ## Render the link-preview image (site/og-image.png) from design/og-image.html with headless Chrome
	"$(CHROME)" --headless=new --disable-gpu --hide-scrollbars --window-size=1200,630 \
		--virtual-time-budget=5000 --screenshot=$(abspath site/og-image.png) "file://$(abspath design/og-image.html)"

lint: setup ## Lint and format-check pipeline code
	$(PIPE) $(PY) -m ruff check . && $(PY) -m ruff format --check .

format: setup ## Auto-format pipeline code
	$(PIPE) $(PY) -m ruff check --fix . && $(PY) -m ruff format .

clean: ## Remove downloaded data and the database
	rm -rf pipeline/data
