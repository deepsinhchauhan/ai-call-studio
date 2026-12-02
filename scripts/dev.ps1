param([switch]$Setup, [switch]$StopDatabase)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
& python -c "import sys; assert sys.version_info[:2] == (3,12), 'Use Python 3.12 because the bridge requires audioop'"
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 is required' }
$localPython = Join-Path (Get-Location) '.venv-local/Scripts/python.exe'
if ($Setup -or -not (Test-Path -LiteralPath $localPython)) {
    & python -m venv --without-pip .venv-local
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the separate Windows environment' }
    & python -m pip --python .venv-local install -r requirements-dev.lock.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
    & npm.cmd ci
    if ($LASTEXITCODE -ne 0) { throw 'Browser test dependency installation failed' }
}
if ($StopDatabase) {
    & $localPython scripts/local_database.py stop
    exit $LASTEXITCODE
}
& $localPython scripts/local_database.py start
if ($LASTEXITCODE -ne 0) { throw 'The isolated local database did not start' }
$env:CALL_STUDIO_ENV_FILE = '.env.local'
Write-Host 'Dashboard: http://127.0.0.1:8765. Local password is in .env.local.'
Write-Host 'The local gateway integration is disabled. No real calls can be started.'
& $localPython -m uvicorn --app-dir backend app:app --host 127.0.0.1 --port 8765
