.PHONY: test lint check-sources init-db run frontend docker
test:
	python -m pytest -q
lint:
	python -m ruff check .
	python -m ruff format --check .
check-sources:
	python -m scripts.data_source_check
init-db:
	python -m scripts.init_db
run:
	python -m backend.app.api --port 8000
frontend:
	cd frontend && npm ci && npm run build
docker:
	docker compose up --build
