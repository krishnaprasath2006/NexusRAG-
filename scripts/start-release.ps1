# Run the compiled React UI and FastAPI together on loopback, in the foreground.
# Do not apply migrations or reset data automatically.
param([switch]$OpenWorkspace)
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not (Test-Path -LiteralPath (Join-Path $repo '.env'))) { throw 'Missing .env. Follow the Windows setup guide.' }
if (-not (Test-Path -LiteralPath $pythonExe)) { throw 'Run scripts/bootstrap.ps1 first.' }
if ((Get-OwnedProcess 'backend') -or (Test-Port $backendPort)) {
    throw 'The backend port is busy. Stop only your existing NexusRAG services with scripts/stop.ps1; do not kill unrelated processes.'
}
if ((Get-LocalSetting 'APP_ENV' 'development') -eq 'production') {
    throw 'The local HTTP launcher cannot use HTTPS-only production cookies. Follow docs/LOCAL_RELEASE.md.'
}
$mode = if ($OpenWorkspace) { 'workspace' } else { 'release' }
& $pythonExe (Join-Path $repo 'scripts\desktop.py') $mode
if ($LASTEXITCODE -ne 0) { throw 'Release server exited with an error. Check its output.' }
