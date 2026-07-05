.PHONY: help build dev test lint format clean docker-build docker-test docker-run emulator emulator-login

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

build: ## Build the Docker dev image
	docker compose build

dev: ## Run the app in windowed dev mode (live source mount)
	docker compose run --rm dev

deck: ## Run windowed at the 3.5in device grid (60x20) inside Docker
	docker compose run --rm -e COLUMNS=60 -e LINES=20 deck

screenshots: ## Render device-size SVG screenshots in Docker (docs/screenshots)
	docker compose run --rm dev python scripts/screenshot.py 60 20

native-screenshots: ## Same, natively (.venv)
	.venv/bin/python scripts/screenshot.py 60 20

emulator: ## Serve the live TUI in a browser, framed as the 2.8in SPI TFT (native)
	.venv/bin/python deck_emulator/run.py

emulator-login: ## Same, but boot to the PIN pad
	.venv/bin/python deck_emulator/run.py --login

test: ## Run pytest inside Docker
	docker compose run --rm dev pytest tests/ -v

test-%: ## Run a specific test file, e.g. make test-auth
	docker compose run --rm dev pytest tests/test_$*.py -v

lint: ## Run ruff linter (inside Docker)
	docker compose run --rm dev ruff check src/ tests/ cyberdeck_input/

format: ## Auto-format with ruff (inside Docker)
	docker compose run --rm dev ruff format src/ tests/ cyberdeck_input/

clean: ## Remove __pycache__, build artifacts
	find src tests -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name '*.pyc' -delete

shell: ## Interactive bash inside the dev container
	docker compose run --rm dev bash

fmt: format ## Alias for format

check: lint test ## Run lint + tests

# Native (non-Docker) targets — available if you have Python locally
native-venv: ## Create local venv (not recommended on NixOS)
	python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"

native-test: ## Run pytest natively (.venv must exist)
	.venv/bin/pytest tests/ -v
