# Resume Builder web app. `make dev` for development, `make serve` for daily use (http://127.0.0.1:8000).
PY := .venv/bin/python
export FLASK_SKIP_DOTENV := 1

.PHONY: db dev serve serve-lan serve-tunnel test

db:            ## start Postgres (docker compose) and bring the schema up to date
	docker compose up -d --wait db
	.venv/bin/alembic upgrade head

dev: db        ## Flask on :5000 and Vite on :5173 (open http://127.0.0.1:5173)
	trap 'kill 0' EXIT; .venv/bin/flask --app backend run --debug --port 5000 & npm --prefix frontend run dev

serve: db      ## build the frontend and serve everything on http://127.0.0.1:8000
	npm --prefix frontend run build
	$(PY) -m backend $(ARGS)

serve-tunnel: ARGS := --tunnel
serve-tunnel: serve   ## serve on the internet too, through a free Cloudflare tunnel (every device needs the access key)

serve-lan:     ## serve on the local network too (devices need the access key it prints)
	scripts/serve-lan.sh

test: db       ## backend and frontend tests
	npm --prefix frontend run build
	$(PY) -m pytest -q
	npm --prefix frontend test -- --run
