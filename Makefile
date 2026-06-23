.PHONY: setup install install-dev test lint fmt run-api run-worker run-ui forge demo docker sandbox-image

setup:
	bash scripts/setup.sh

install:
	pip install -r requirements.txt

install-dev:
	pip install -r requirements-dev.txt

test:
	pytest

lint:
	ruff check .

fmt:
	ruff check --fix .

run-api:
	uvicorn specforge.api:app --reload --port 8000

run-worker:
	arq specforge.worker.WorkerSettings

run-ui:
	streamlit run specforge/ui_streamlit.py

forge:
	python -m specforge.forge samples/sample.har

demo:
	DEMO_MODE=1 streamlit run specforge/ui_streamlit.py

docker:
	docker compose up --build

sandbox-image:
	docker build -t specforge-sandbox:latest -f docker/sandbox.Dockerfile .
