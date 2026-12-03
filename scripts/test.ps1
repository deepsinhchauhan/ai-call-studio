$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
& ./.venv-local/Scripts/python.exe scripts/local_database.py start
if ($LASTEXITCODE -ne 0) { throw 'The isolated local test database did not start' }
$env:CALL_STUDIO_TEST_MYSQL='1'
& ./.venv-local/Scripts/python.exe -m pytest --cov=ai_engine --cov=backend --cov=bridge_hooks --cov=bridge_control --cov=live_gemini_studio --cov=asterisk --cov-branch --cov-report=term-missing --cov-report=json:.artifacts/coverage.json -q
if ($LASTEXITCODE -ne 0) { throw 'Python tests failed' }
& npm.cmd test
if ($LASTEXITCODE -ne 0) { throw 'Frontend state tests failed' }
& npm.cmd run test:browser
if ($LASTEXITCODE -ne 0) { throw 'Browser tests failed' }
