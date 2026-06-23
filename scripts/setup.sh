#!/usr/bin/env bash
# One-shot setup on macOS/Linux: venv + deps + .env.
# Usage:  bash scripts/setup.sh
set -euo pipefail
cd "$(dirname "$0")/.."

echo "Creating virtual environment (.venv) ..."
python3 -m venv .venv

echo "Installing dependencies (first run downloads a lot) ..."
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/python -m pip install -r requirements-dev.txt

echo "Installing Playwright Chromium (for live discovery; optional) ..."
./.venv/bin/python -m playwright install chromium || true

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from template - edit it (DEMO_MODE / GROQ_API_KEY / VERIFIER)."
fi

echo
echo "Setup complete."
echo "Try:  source .venv/bin/activate ; pytest ; python -m specforge.forge samples/sample.har"
