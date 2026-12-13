. (Join-Path $PSScriptRoot 'common.ps1')
Write-Host "Host: $env:COMPUTERNAME; repository: $repo"
foreach ($command in @('node', 'npm.cmd')) {
    try { & $command --version } catch { Write-Host "$command missing" }
}
if (Test-Path -LiteralPath $pythonExe) {
    & $pythonExe --version
    & $pythonExe -m pip check
    & $pythonExe -c "import sys,sqlite3,numpy,faiss,fastembed,onnxruntime,langgraph; print('Interpreter:',sys.executable); print('SQLite:',sqlite3.sqlite_version); print('NumPy:',numpy.__version__); print('Core imports: OK')"
} else { Write-Host 'Project virtual environment missing.' }
Write-Host "Frontend installed: $(Test-Path (Join-Path $repo 'frontend/node_modules/vite/bin/vite.js'))"
Write-Host "Lockfile: $(Test-Path (Join-Path $repo 'frontend/package-lock.json'))"
foreach ($key in @('NEXUS_SECRET_KEY','NEXUSRAG_BOOTSTRAP_TOKEN')) {
    $value = Get-LocalSetting $key ''
    Write-Host "${key}: configured=$($value.Length -ge 32 -and $value -notlike 'replace-*')"
}
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in $backendPort,$frontendPort,11434 } | Select-Object LocalAddress,LocalPort,OwningProcess | Format-Table
try { $tags = Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 5; Write-Host "Ollama models: $($tags.models.name -join ', ')" } catch { Write-Host 'Ollama unavailable.' }
& (Join-Path $PSScriptRoot 'status.ps1')
