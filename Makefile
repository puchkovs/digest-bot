.PHONY: help install test lint run docker build docker-up docker-down clean-db

PY := .venv/bin/python
PIP := .venv/bin/pip

help:
	@echo "make install   - create venv and install deps"
	@echo "make test      - run pytest"
	@echo "make lint      - ruff check"
	@echo "make run       - run locally"
	@echo "make docker-build   - build the image"
	@echo "make docker-up      - docker compose up -d"
	@echo "make docker-down    - docker compose down"
	@echo "make clean-db  - delete ./data/*.db"

install:
	python3 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check src tests

run:
	$(PY) -m digest_bot.main

docker-build:
	docker build -t digest-bot:latest .

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

clean-db:
	rm -f data/*.db data/*.db-wal data/*.db-shm