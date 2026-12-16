#!/usr/bin/env bash
# Trage ultima versiune, reinstalează, reconstruiește site-ul și repornește serviciile.
set -euo pipefail
cd "$(dirname "$0")/.."
git pull --ff-only
.venv/bin/pip install -q -e ".[dev]"
(cd web && npm ci --silent && npm run build --silent)
.venv/bin/python -m pytest -q -x
sudo systemctl restart kairo-core
systemctl is-enabled --quiet kairo-telegram && sudo systemctl restart kairo-telegram || true
systemctl is-enabled --quiet kairo-voice && sudo systemctl restart kairo-voice || true
echo "Actualizat."
