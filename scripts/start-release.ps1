# Run the compiled React UI and FastAPI together on loopback, in the foreground.
# Do not apply migrations or reset data automatically.
param([switch]$OpenWorkspace)
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not (Test-Path -LiteralPath (Join-Path $repo '.env'))) { throw 'Missing .env. Follow the Windows setup guide.' }
if (-not (Test-Path -LiteralPath $pythonExe)) { throw 'Run scripts/bootstrap.ps1 first.' }
if ((Get-OwnedProcess 'backend') -or (Get-OwnedProcess 'frontend') -or (Test-Port $backendPort) -or (Test-Port $frontendPort)) {
    throw 'Another app or service is running on a configured port. Stop only your existing NexusRAG services with scripts/stop.ps1; do not kill unrelated processes.'
}
if ((Get-LocalSetting 'APP_ENV' 'development') -eq 'production') {
    throw 'The local HTTP launcher cannot use HTTPS-only production cookies. Follow docs/LOCAL_RELEASE.md.'
}
$oldLaunch = $env:LOCAL_WORKSPACE_LAUNCH
$oldServe = $env:SERVE_FRONTEND
$oldOffline = $env:MODELS_OFFLINE
$oldHub = $env:HF_HUB_OFFLINE
Push-Location $repo
try {
    if (-not (Test-Path -LiteralPath (Join-Path $repo 'frontend\dist\index.html'))) {
        throw 'Build frontend first: cd frontend; npm.cmd run build'
    }
    $env:SERVE_FRONTEND = 'true'
    $env:MODELS_OFFLINE = 'true'
    $env:HF_HUB_OFFLINE = '1'
    Write-Host "Starting compiled local release at $apiUrl. Press Ctrl+C to stop gracefully."
    Write-Host 'A current database schema and cached model weights are required. No migration is performed here.'
    if ($OpenWorkspace) {
        $env:LOCAL_WORKSPACE_LAUNCH = 'true'
        & $pythonExe scripts/open-local-workspace.py --port $backendPort
    } else {
        $env:LOCAL_WORKSPACE_LAUNCH = 'false'
        & $pythonExe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port $backendPort --workers 1 --no-proxy-headers
    }
    if ($LASTEXITCODE -ne 0) { throw 'Release server exited with an error. Check its output.' }
} finally {
    $env:LOCAL_WORKSPACE_LAUNCH = $oldLaunch
    $env:SERVE_FRONTEND = $oldServe
    $env:MODELS_OFFLINE = $oldOffline
    $env:HF_HUB_OFFLINE = $oldHub
    Pop-Location
}
