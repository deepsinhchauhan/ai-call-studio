param(
    [ValidateSet('Plan','Deploy','Rollback','ConfigureTelephony')][string]$Mode='Plan',
    [string]$ReleaseId,
    [string]$Session='',
    [string]$PuttyDirectory='',
    [string]$ConfigPath='deploy.local.json'
)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if ($Mode -ne 'Plan') {
    if (-not (Test-Path -LiteralPath $ConfigPath)) { throw 'Create ignored deploy.local.json from deploy.example.json first' }
    $deployment=Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json
    if (-not $Session) { $Session=$deployment.putty_session }
    if (-not $PuttyDirectory) { $PuttyDirectory=$deployment.putty_directory }
    $remoteRoot=$deployment.remote_root
    $remoteHost=$deployment.host
    $remoteUser=$deployment.ssh_user
    $publicUrl=$deployment.public_url
    if ($remoteRoot -notmatch '^/[a-zA-Z0-9_/-]+$' -or $remoteRoot -eq '/') { throw 'Invalid project directory' }
    if ($remoteHost -notmatch '^[a-zA-Z0-9.-]+$' -or $remoteUser -notmatch '^[a-zA-Z0-9_-]+$') { throw 'Invalid SSH target' }
    if (-not $Session -or -not $PuttyDirectory -or $publicUrl -notmatch '^https://') { throw 'Incomplete deployment configuration' }
    $plink=Join-Path $PuttyDirectory 'plink.exe'
    $pscp=Join-Path $PuttyDirectory 'pscp.exe'
}
function Invoke-Remote([string]$Action,[string]$Argument) {
    Get-Content -LiteralPath scripts/deploy_remote.py -Raw | & $plink -load $Session -batch -T "cd $remoteRoot && CALL_STUDIO_ROOT=$remoteRoot python3 -B - $Action $Argument"
    if ($LASTEXITCODE -ne 0) { throw 'Remote operation failed. Review the error and service state before retrying.' }
}
if ($Mode -eq 'ConfigureTelephony') {
    Write-Host 'Applying the separately approved one-time Call Studio Asterisk configuration.'
    Get-Content -LiteralPath scripts/provision_telephony.py -Raw | & $plink -load $Session -batch -T "sudo -n env CALL_STUDIO_ROOT=$remoteRoot $remoteRoot/backend/.venv/bin/python -B - --apply"
    if ($LASTEXITCODE -ne 0) { throw 'Telephony setup failed; review its rollback result before retrying' }
    exit
}
if ($Mode -eq 'Rollback') {
    if ($ReleaseId -notmatch '^\d{8}T\d{6}Z-[0-9a-f]{8}$') { throw 'A valid ReleaseId is required for rollback' }
    Invoke-Remote 'rollback' $ReleaseId
    if (Test-Path -LiteralPath .artifacts/deployed-baseline.json) {
        # The correct previous baseline is in this release's local manifest.
        $manifest=Get-Content -LiteralPath ".artifacts/releases/$ReleaseId/manifest.json" -Raw | ConvertFrom-Json
        $manifest.previous | ConvertTo-Json | Set-Content -LiteralPath .artifacts/deployed-baseline.json -Encoding utf8
    }
    exit
}
if ($Mode -eq 'Deploy' -and $ReleaseId) {
    if ($ReleaseId -notmatch '^\d{8}T\d{6}Z-[0-9a-f]{8}$') { throw 'A valid reviewed ReleaseId is required' }
    $releasePath=Join-Path (Get-Location).Path ".artifacts/releases/$ReleaseId"
    $verifiedId=(& ./.venv-local/Scripts/python.exe scripts/release.py --verify $releasePath | Select-Object -Last 1)
    if ($LASTEXITCODE -ne 0 -or $verifiedId -ne $ReleaseId) { throw 'Reviewed release validation failed; no upload performed' }
    Write-Host "Using the previously tested, reviewed release $ReleaseId without rebuilding it."
} else {
    & ./scripts/test.ps1
    if ($LASTEXITCODE -ne 0) { throw 'Validation failed; no upload performed' }
    $releasePath=(& ./.venv-local/Scripts/python.exe scripts/release.py | Select-Object -Last 1).Trim()
    if ($LASTEXITCODE -ne 0) { throw 'Release packaging failed' }
}
$manifest=Get-Content -LiteralPath (Join-Path $releasePath 'manifest.json') -Raw | ConvertFrom-Json
Write-Host "Prepared source-only release $($manifest.release_id) at $releasePath"
Write-Host 'Includes additive migration, database backup, idle-call checks, service health checks and source rollback.'
Write-Host 'Production .env, virtual environments, Caddy and Asterisk configurations are excluded.'
if ($Mode -eq 'Plan') { Write-Host 'Plan complete. No production connection or changes performed.'; exit }
if (-not (Test-Path -LiteralPath $plink) -or -not (Test-Path -LiteralPath $pscp)) { throw 'PuTTY command-line tools not found' }
$remoteBundle="$remoteRoot/../call-studio-$($manifest.release_id).zip"
& $pscp -load $Session -batch (Join-Path $releasePath 'release.zip') "${remoteUser}@${remoteHost}:$remoteBundle"
if ($LASTEXITCODE -ne 0) { throw 'Release upload failed; services were not changed' }
Invoke-Remote 'deploy' $remoteBundle
try {
    $response=Invoke-WebRequest -Uri $publicUrl -TimeoutSec 15
    if ($response.StatusCode -ne 200) { throw 'Public dashboard check failed' }
} catch {
    Invoke-Remote 'rollback' $manifest.release_id
    throw 'Public HTTPS health check failed; source rollback was requested'
}
$manifest.files | ConvertTo-Json | Set-Content -LiteralPath .artifacts/deployed-baseline.json -Encoding utf8
Write-Host 'Deployment verified. A consenting real cellular call is still required for telephony acceptance.'
