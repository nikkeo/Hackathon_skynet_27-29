.PHONY: setup dev status test init-db
setup:
	uv sync --group dev --group evaluation
	@test -f .env || cp .env.example .env
	chmod 600 .env
	uv run skynet init-db
dev:
	uv run skynet serve --reload
status:
	uv run skynet status
test:
	uv run pytest
init-db:
	uv run skynet init-db
