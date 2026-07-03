VENV := .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
UVICORN := $(VENV)/bin/uvicorn
PORT ?= 8000

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

$(VENV): ## Create the virtualenv
	python3 -m venv $(VENV)

.PHONY: install
install: $(VENV) ## Install pegged dependencies into the venv
	$(PIP) install -q -r requirements.txt

.PHONY: run
run: install ## Run the app (PORT=8000 by default)
	$(UVICORN) app.main:app --reload --port $(PORT)

.PHONY: update
update: install ## Update yt-dlp only to the latest nightly (fixes most Instagram breakage)
	$(PIP) install -q -U --pre yt-dlp

.PHONY: upgrade
upgrade: $(VENV) ## Upgrade all dependencies to latest (leaves requirements.txt pegs unchanged)
	$(PIP) install -q -U fastapi "uvicorn[standard]" httpx
	$(PIP) install -q -U --pre yt-dlp

.PHONY: clean
clean: ## Remove caches and build artifacts (keeps the venv)
	find . -type d -name __pycache__ -not -path './$(VENV)/*' -exec rm -rf {} +
	find . -type f -name '*.pyc' -not -path './$(VENV)/*' -delete

.PHONY: distclean
distclean: clean ## Remove everything, including the venv
	rm -rf $(VENV)
