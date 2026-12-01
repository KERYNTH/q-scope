# Q-Scope developer commands. Run `make help` to list them.
# Requires: docker, uv, npm, python. On Windows run from Git Bash or PowerShell.

COMPOSE = docker compose -f infrastructure/compose.yaml --env-file .env

# Pick up host ports from .env when present (falls back to the defaults).
-include .env
BACKEND_PORT  = $(or $(QSCOPE_BACKEND_HOST_PORT),8000)
FRONTEND_PORT = $(or $(QSCOPE_FRONTEND_HOST_PORT),5173)

.DEFAULT_GOAL := help
.PHONY: help setup up dev down reset ps logs logs-worker health open \
        db-up test test-backend test-frontend lint format check \
        migrate migrate-down db-shell types

help:
	@echo "Setup and run"
	@echo "  make setup          Create .env with generated secrets (never overwrites)"
	@echo "  make up             Build and start all services in the background"
	@echo "  make dev            Build and start all services in the foreground (live logs)"
	@echo "  make down           Stop services (keeps database data)"
	@echo "  make reset          Stop services and DELETE database data"
	@echo "  make ps             Show service status"
	@echo "  make logs           Follow logs of all services"
	@echo "  make logs-worker    Follow worker logs"
	@echo "  make health         Call the backend health endpoint"
	@echo "  make open           Print the local URLs"
	@echo "Quality"
	@echo "  make test           Run backend and frontend tests"
	@echo "  make test-backend   Backend tests only"
	@echo "  make test-frontend  Frontend tests only"
	@echo "  make lint           Lint and type-check both projects"
	@echo "  make format         Auto-format both projects"
	@echo "  make check          Everything: lint + tests + frontend build"
	@echo "Database and API"
	@echo "  make db-up          Start only the database (tests use it)"
	@echo "  make migrate        Apply database migrations"
	@echo "  make migrate-down   Roll all migrations back"
	@echo "  make db-shell       Open psql in the database container"
	@echo "  make types          Regenerate frontend API types from docs/api/openapi.yaml"

setup:
	python scripts/create_local_env.py

up:
	$(COMPOSE) up -d --build

dev:
	$(COMPOSE) up --build

down:
	$(COMPOSE) down

reset:
	$(COMPOSE) down -v

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs -f

logs-worker:
	$(COMPOSE) logs -f worker

health:
	curl -s http://localhost:$(BACKEND_PORT)/api/v1/health

open:
	@echo "Frontend : http://localhost:$(FRONTEND_PORT)"
	@echo "API      : http://localhost:$(BACKEND_PORT)/api/v1/health"
	@echo "API docs : http://localhost:$(BACKEND_PORT)/docs"

test: test-backend test-frontend

db-up:
	$(COMPOSE) up -d database --wait

test-backend: db-up
	cd backend && uv run pytest

test-frontend:
	cd frontend && npm test

lint:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports
	cd frontend && npm run lint && npm run format:check && npm run typecheck

format:
	cd backend && uv run ruff format . && uv run ruff check . --fix
	cd frontend && npx prettier --write src

check: lint test
	cd frontend && npm run build

migrate:
	cd backend && uv run alembic upgrade head

migrate-down:
	cd backend && uv run alembic downgrade base

db-shell:
	$(COMPOSE) exec database psql -U $(or $(QSCOPE_DATABASE_USER),qscope) -d $(or $(QSCOPE_DATABASE_NAME),qscope)

types:
	cd frontend && npm run generate:api-types
