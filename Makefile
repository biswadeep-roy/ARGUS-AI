.PHONY: help install dev lint format type test test-cov run worker ui review \
	migrate revision docker-build docker-up docker-down docker-logs clean

PYTHON ?= python3
PIP    ?= pip

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-18s\033[0m %s\n", $$1, $$2}'

install: ## Install runtime deps
	$(PIP) install -e ".[frontend]"

dev: ## Install dev deps + pre-commit
	$(PIP) install -e ".[dev,frontend]"
	pre-commit install

lint: ## Ruff
	ruff check src tests

format: ## Black + ruff fix
	black src tests
	ruff check --fix src tests

type: ## mypy
	mypy src

test: ## Pytest
	pytest

test-cov: ## Pytest with coverage HTML
	pytest --cov-report=html

run: ## Run FastAPI
	uvicorn argus.api.main:app --reload --host 0.0.0.0 --port 8000

worker: ## Run Celery worker
	celery -A argus.workers.celery_app worker --loglevel=info

ui: ## Run Streamlit dashboard
	streamlit run frontend/app.py

review: ## Run a one-off review locally (use REPO=... PR=...)
	argus review --repo $(REPO) --pr $(PR)

migrate: ## Apply Alembic migrations
	alembic upgrade head

revision: ## New migration (msg="...")
	alembic revision --autogenerate -m "$(msg)"

docker-build: ## Build images
	docker compose build

docker-up: ## Start the stack
	docker compose up -d

docker-down: ## Stop the stack
	docker compose down -v

docker-logs: ## Tail logs
	docker compose logs -f --tail=200

clean: ## Remove build artifacts
	rm -rf build dist *.egg-info .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage coverage.xml
	find . -type d -name __pycache__ -exec rm -rf {} +