. (Join-Path $PSScriptRoot 'common.ps1')
Push-Location $repo
try {
    & $pythonExe -m pytest backend/tests -q --junitxml=data/test-results/backend.xml
    if ($LASTEXITCODE -ne 0) { throw 'Backend tests failed.' }
    Push-Location (Join-Path $repo 'frontend')
    try {
        & npm.cmd run typecheck
        if ($LASTEXITCODE -ne 0) { throw 'Type checking failed.' }
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
    } finally { Pop-Location }
} finally { Pop-Location }
