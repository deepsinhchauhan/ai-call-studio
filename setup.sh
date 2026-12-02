#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [[ -e .env ]]; then echo '.env already exists; refusing to overwrite credentials.'; exit 1; fi
command -v python3 >/dev/null
command -v ss >/dev/null
if ss -ltnH '( sport = :8765 )' | grep -q .; then echo 'Port 8765 already in use; no changes made.'; exit 1; fi
[[ -f ../live_gemini.py && -x ../gemini-venv/bin/python ]] || { echo 'Existing Gemini bridge or venv not found'; exit 1; }
python3 patch_bridge.py ../live_gemini.py
sudo -v
read -rsp 'Gemini API key (not shown): ' GEMINI_API_KEY; echo
[[ "$GEMINI_API_KEY" =~ ^[a-zA-Z0-9_-]+$ ]] || { echo 'Invalid key format'; exit 1; }
DB_PASSWORD=$(python3 -c 'import secrets;print(secrets.token_hex(24))')
ADMIN_PASSWORD=$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')
ENGINE_TOKEN=$(python3 -c 'import secrets;print(secrets.token_hex(32))')
# Abort rather than modifying an existing database/account.
EXISTING=$(sudo mysql -N -B -e "SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME='callstudio'; SELECT COUNT(*) FROM mysql.user WHERE User='callstudio_app';")
if [[ "$EXISTING" != $'0\n0' ]]; then echo 'Database or account already exists. No changes made.'; exit 1; fi
sudo mysql <<SQL
CREATE DATABASE callstudio CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'callstudio_app'@'127.0.0.1' IDENTIFIED BY '$DB_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, REFERENCES ON callstudio.* TO 'callstudio_app'@'127.0.0.1';
SQL
printf 'DB_PASSWORD=%s\nADMIN_PASSWORD=%s\nENGINE_TOKEN=%s\nGEMINI_API_KEY=%s\nSUMMARY_MODEL=gemini-3.8-flash\n' "$DB_PASSWORD" "$ADMIN_PASSWORD" "$ENGINE_TOKEN" "$GEMINI_API_KEY" > .env
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
printf '\nSetup complete. Dashboard password: %s\n' "$ADMIN_PASSWORD"
