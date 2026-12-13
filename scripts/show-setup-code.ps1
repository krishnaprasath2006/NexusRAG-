$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $repo 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run .\scripts\bootstrap.ps1 first.' }
& $python (Join-Path $repo 'scripts\show-setup-code.py')
if ($LASTEXITCODE -ne 0) { throw 'Unable to read the local setup code.' }
