. (Join-Path $PSScriptRoot 'common.ps1')
if (-not (Test-Path -LiteralPath (Join-Path $repo '.env'))) { throw 'Create .env and run scripts/new-secrets.ps1 first.' }
if (-not (Test-Path -LiteralPath $pythonExe)) { throw 'Run scripts/bootstrap.ps1 first.' }
$node = (Get-Command node -ErrorAction Stop).Source
$vite = Join-Path $repo 'frontend\node_modules\vite\bin\vite.js'
if (-not (Test-Path -LiteralPath $vite)) { throw 'Frontend dependencies missing. Run npm.cmd ci from frontend (or scripts/bootstrap.ps1).' }
& $pythonExe --version
if ($LASTEXITCODE -ne 0) { throw 'The existing virtual environment cannot access its base Python. Repair Python 3.11 first.' }
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$back = Get-OwnedProcess 'backend'
$front = Get-OwnedProcess 'frontend'
if ((Test-Port $backendPort) -and -not $back) { throw "Port $backendPort is occupied by an unowned process. Inspect it with scripts/doctor.ps1; it will not be killed." }
if ((Test-Port $frontendPort) -and -not $front) { throw "Port $frontendPort is occupied by an unowned process. Inspect it with scripts/doctor.ps1; it will not be killed." }
$started = @()
try {
    if (-not $back) {
        Push-Location $repo
        try {
            New-Item -ItemType Directory -Force -Path (Join-Path $repo 'data') | Out-Null
            & $pythonExe scripts/backup-and-migrate.py
            if ($LASTEXITCODE -ne 0) { throw 'Database migration or backup failed; check the reported error.' }
        } finally { Pop-Location }
        $back = Start-Process -FilePath $pythonExe -ArgumentList @('-m','uvicorn','app.main:app','--app-dir','backend','--host','127.0.0.1','--port',$backendPort) -WorkingDirectory $repo -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDir 'backend.log') -RedirectStandardError (Join-Path $logDir 'backend-error.log')
        Save-OwnedProcess 'backend' $back
        $started += 'backend'
    }
    Wait-Service 'backend' "$apiUrl/api/v1/health/ready"
    if (-not $front) {
        $front = Start-Process -FilePath $node -ArgumentList @('node_modules/vite/bin/vite.js','--host','127.0.0.1','--port',$frontendPort,'--strictPort') -WorkingDirectory (Join-Path $repo 'frontend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDir 'frontend.log') -RedirectStandardError (Join-Path $logDir 'frontend-error.log')
        Save-OwnedProcess 'frontend' $front
        $started += 'frontend'
    }
    Wait-Service 'frontend' $uiUrl
    $proxy = Invoke-RestMethod "$uiUrl/api/v1/health/live" -TimeoutSec 5
    if ($proxy.status -ne 'alive') { throw 'Frontend API proxy did not reach NexusRAG.' }
    Write-Host "NexusRAG ready at $uiUrl (API $apiUrl)."
    try {
        $setupState = Invoke-RestMethod "$apiUrl/api/v1/auth/status" -TimeoutSec 5
        if ($setupState.needs_bootstrap) { & $pythonExe (Join-Path $repo 'scripts/show-setup-code.py') }
    } catch { Write-Host 'For first-time owner setup run .\scripts\show-setup-code.ps1.' }
    Write-Host 'Logs: data\logs. Status: scripts/status.ps1. Stop: scripts/stop.ps1.'
} catch {
    foreach ($name in $started) {
        $owned = Get-OwnedProcess $name
        if ($owned) { & taskkill.exe /PID $owned.Id /T /F | Out-Null }
    }
    throw
}
