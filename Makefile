.PHONY: dist dist-check manual manual-serve check lint format typecheck test sim-calibrate sim-rounds sim-footprint sim-video sim-video-curve regtest regtest-up regtest-down regtest-reset regtest-validate wasabi-gui

check: lint typecheck test

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

typecheck:
	uv run mypy

test:
	uv run pytest

# The public manual (docs/manual): a static
# site in site/ that loads nothing from other hosts. Needs the "docs" group.
manual:
	uv run --group docs zensical build --strict --clean
	python3 -I scripts/manual.py check-site

MANUAL_ADDR ?= 127.0.0.1:8000
manual-serve:
	uv run --group docs zensical serve --dev-addr $(MANUAL_ADDR)

# Integration tests against the regtest stack.
COMPOSE = docker compose -f regtest/compose.yaml

regtest-up:
	$(COMPOSE) up -d --build

regtest-down:
	$(COMPOSE) down

regtest-reset:
	$(COMPOSE) down -v

regtest:
	uv run pytest -m regtest tests/integration

# Step 10 of the v0.2 plan: TheGreyCow against Wasabi over several rounds.
ROUNDS ?= 5
OUT ?= regtest/results
regtest-validate:
	PYTHONPATH=regtest uv run python regtest/scenarios.py --rounds $(ROUNDS) --out $(OUT)

# Part 2 of the manual walkthrough (regtest/README.md): the Wasabi desktop GUI,
# built from the stack's pinned commit into a folder outside the repository.
WASABI_GUI ?= $(HOME)/.cache/thegreycow/wasabi-gui
wasabi-gui:
	docker build --output type=local,dest=$(WASABI_GUI) regtest/wasabi-gui
	chmod +x $(WASABI_GUI)/WalletWasabi.Fluent.Desktop

# Usage simulator. The footprint study needs the "sim" group.
SIM = PYTHONPATH=sim uv run --group sim python -m tgcsim
SEEDS ?= 200
sim-calibrate:
	$(SIM) calibrate --seeds 100

sim-rounds:
	$(SIM) rounds --seeds $(SEEDS) --out sim/results/rounds.csv

# Headline measurements of the simulator: about 20 minutes
# with 24 cores.
sim-video:
	$(SIM) video --seeds $(SEEDS)

sim-video-curve:
	$(SIM) video-curve --seeds $(SEEDS)

WALLETS ?= 200
sim-footprint:
	$(SIM) footprint --wallets $(WALLETS) --out sim/results/footprint

# Reproducible wheel and sdist from HEAD.
# dist-check builds twice in two checkouts and compares the bytes.
dist:
	scripts/dist.sh build

dist-check:
	scripts/dist.sh check
