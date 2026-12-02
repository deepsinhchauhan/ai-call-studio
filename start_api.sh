#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
exec backend/.venv/bin/python -m uvicorn --app-dir backend app:app --host 127.0.0.1 --port 8765
