$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Get-Command py -ErrorAction SilentlyContinue
if (-not $python) { throw 'Install Python 3.11 x64, including the py launcher, then rerun this script.' }
& py -3.11 --version
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 was not found. The available py launcher may point to an obsolete interpreter; install Python 3.11 x64 first.' }
$node = Get-Command node -ErrorAction SilentlyContinue
if (-not $node) { throw 'Install Node.js 20.19 or newer, then rerun this script.' }
$nodeVersion = [version]((& node --version).Trim().TrimStart('v'))
if ($nodeVersion -lt [version]'20.19') { throw 'Vite requires Node.js 20.19 or newer for this repository.' }
$venv = Join-Path $repo 'backend\.venv'
if (-not (Test-Path -LiteralPath $venv)) { & py -3.11 -m venv $venv }
$pythonExe = Join-Path $venv 'Scripts\python.exe'
& $pythonExe -m pip install -e "$repo\backend[dev]"
if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed.' }
Push-Location (Join-Path $repo 'frontend')
try {
    $installCommand = if (Test-Path 'package-lock.json') { 'ci' } else { 'install' }
    & (Join-Path (Split-Path $node.Source) 'npm.cmd') $installCommand --cache (Join-Path $repo '.npm-cache')
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
}
finally { Pop-Location }
Write-Host 'Dependencies installed. Next: Copy-Item .env.example .env; ./scripts/new-secrets.ps1; ./scripts/dev.ps1'
