.PHONY: dev web test lint demo voice-sim migrate

dev:        ## core + web API on :8420 (simulators, no hardware)
	python -m app.main
web:        ## web UI with hot reload on :5173 (proxies /api to :8420)
	cd web && npm run dev
test:
	python -m pytest -q
lint:
	ruff check . && cd web && npx tsc -b
demo:       ## invented demo data in /tmp/kairo-demo, then the server
	DATA_DIR=/tmp/kairo-demo python scripts/demo.py && DATA_DIR=/tmp/kairo-demo BRAIN_ENABLED=false python -m app.main
voice-sim:  ## talk to Kairo by typing (needs the core running)
	python -m app.voice --sim
migrate:    ## make migrate SRC=~/chronos_data.zip
	python -m migrations.chronos_data $(SRC)
