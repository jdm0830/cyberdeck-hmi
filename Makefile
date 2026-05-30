.PHONY: help build dev test lint format clean docker-build docker-test docker-run

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

build: ## Build the Docker dev image
	docker compose build

dev: ## Run the app in windowed dev mode (live source mount)
	docker compose run --rm dev

test: ## Run pytest inside Docker
	docker compose run --rm dev pytest tests/ -v

test-%: ## Run a specific test file, e.g. make test-auth
	docker compose run --rm dev pytest tests/test_$*.py -v

lint: ## Run ruff linter (inside Docker)
	docker compose run --rm dev ruff check src/ tests/

format: ## Auto-format with ruff (inside Docker)
	docker compose run --rm dev ruff format src/ tests/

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
