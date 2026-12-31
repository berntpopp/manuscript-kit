.PHONY: help sync check lint typecheck test build

help: ## Show available targets
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

sync: ## Install package and dev dependencies with uv
	uv sync --extra dev

lint: ## Run ruff lint and format check
	uv run ruff check src tests
	uv run ruff format --check src tests

typecheck: ## Run strict mypy typechecking
	uv run mypy src

test: ## Run full pytest suite (Python + Lua AST + scaffold end-to-end)
	uv run pytest -v

check: lint typecheck test ## Run all quality gates

build: ## Build wheel and sdist via uv
	uv build
