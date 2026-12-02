# Local development

Use Python 3.12, Git, Node.js for tests, Chrome for browser tests, and an installed MySQL Server 8.x binary. The production dashboard needs no Node build. Tested Python dependencies are pinned in `requirements-dev.lock.txt`; npm dependencies are locked in `package-lock.json`.

From the project directory in PowerShell:

```powershell
./scripts/dev.ps1 -Setup
```

This creates/reuses `.venv-local`, installs local dependencies and starts a separate MySQL process on **127.0.0.1:13307**, with data in ignored `.artifacts/mysql`. It does not change the existing MySQL80 service or production. It creates `.env.local` with separate random credentials and database `callstudio_local`. The API/dashboard then runs at **http://127.0.0.1:8765**. The dashboard password is the `ADMIN_PASSWORD` value in `.env.local`; do not use the production password.

The local preview contains real local database records, initially empty. Sample calls are available separately at **http://127.0.0.1:8765/demo.html**, or via **Preview with sample calls** in the empty dashboard. The clearly labeled demo needs no password: explore summaries, transcripts, search, filters, settings and simulated outgoing/live calls. Use **Preview live call** to see a sample incoming conversation, then **End call** to see its summary. All changes are kept in JavaScript memory in that tab; **Reset demo** or a reload restores the samples. The demo never reads or writes the database, contacts the API, dials a number or uses Gemini. Its page policy blocks network connections. **Exit demo** returns to the real sign-in page. AMI credentials and the Gemini key are blank, so it cannot place real calls. Automated UI tests use intercepted API fixtures in a separate test server on port 8876. Those fixtures never enter the application's database or production.

Run all checks with:

```powershell
./scripts/test.ps1
```

The script starts/reuses the isolated database, runs Python tests with coverage, Node state tests and Chrome browser tests. Real MySQL tests create uniquely named `callstudio_test_*` databases on **13307 only**, test the lifecycle/migration, then remove only those disposable test databases. Telephony and Google calls are mocked. Windows environments that block child processes need permission to start the test runner/Chrome.

To use another installed Chromium browser, set `CALL_STUDIO_BROWSER` to its executable path before running browser tests. The default is the installed Chrome at `C:/Program Files/Google/Chrome/Application/chrome.exe`.

Stop the API with Ctrl+C in its terminal. Stop only the isolated local database with:

```powershell
./scripts/dev.ps1 -StopDatabase
```

VS Code tasks provide local setup/preview, tests, deployment planning and an explicitly named approved deployment action. The local Git repository has no remote configured. Choose a private remote before publishing source, and confirm `git check-ignore .env .env.local backend/.venv/pyvenv.cfg` continues to exclude secrets and Linux environments.

Do not run `setup.sh`, `patch_bridge.py`, the fallback bridge or the production start scripts as local preview commands. The old patch utility would regenerate an older integrated bridge and remove newer hangup changes. Use the maintained source directly.
