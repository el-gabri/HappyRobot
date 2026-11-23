test:
	cd api && uv run pytest -q

live:
	cd api && LIVE_TMS=1 uv run pytest -m live -v -s

up:
	docker compose up --build -d

down:
	docker compose down

deploy:
	./scripts/deploy.sh railway

smoke:
	./scripts/smoke.sh $(URL)

pdf:
	uv run --with markdown==3.7 python scripts/build_pdf.py docs/deliverables/build-description.md

.PHONY: test live up down deploy smoke pdf
