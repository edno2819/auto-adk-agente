.PHONY: help setup setup-dev run test test-cov lint clean docker-build docker-run

PYTHON ?= python3.11
VENV   ?= .venv
PIP    := $(VENV)/bin/pip
PY     := $(VENV)/bin/python

help:
	@echo "Targets:"
	@echo "  setup        - create venv + install runtime deps"
	@echo "  setup-dev    - create venv + install dev deps"
	@echo "  run          - start uvicorn on :8000 (reload)"
	@echo "  test         - run pytest"
	@echo "  test-cov     - run pytest with coverage"
	@echo "  docker-build - build the Docker image"
	@echo "  docker-run   - run the service in Docker (port 8000)"

$(VENV):
	$(PYTHON) -m venv $(VENV)
	$(PIP) install --upgrade pip

setup: $(VENV)
	$(PIP) install -r requirements.txt

setup-dev: $(VENV)
	$(PIP) install -r requirements-dev.txt

run:
	$(VENV)/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

test:
	$(VENV)/bin/pytest -v

test-cov:
	$(VENV)/bin/pytest --cov=app --cov-report=term-missing --cov-report=html

clean:
	rm -rf $(VENV) .pytest_cache .coverage htmlcov __pycache__ app/**/__pycache__ tests/__pycache__

docker-build:
	docker build -t scheduling-api:local .

docker-run:
	docker run --rm -p 8000:8000 --env-file .env scheduling-api:local
