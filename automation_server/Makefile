up:
	docker compose -f deployment/docker-compose.yml up -d

down:
	docker compose -f deployment/docker-compose.yml down

migrate:
	python -c "from core import db; db.init_db()"

seed-dev:
	python scripts/seed_runner.py --environment development

test:
	pytest tests -v

dashboard:
	uvicorn src.dashboard.main:app --host 127.0.0.1 --port 8010 --reload
