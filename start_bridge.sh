#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
set -a
source .env
set +a
exec "$HOME/ai-calling/gemini-venv/bin/python" -u live_gemini_studio.py
