# End-to-end release checks using only isolated acceptance datasets.
param([switch]$SkipBrowser)
. (Join-Path $PSScriptRoot 'common.ps1')
Push-Location $repo
try {
    & (Join-Path $PSScriptRoot 'test.ps1')
    & $pythonExe scripts/acceptance.py --port 8011
    if ($LASTEXITCODE -ne 0) { throw 'Real RAG acceptance failed.' }
    if ($SkipBrowser) { Write-Warning 'Browser acceptance skipped; release is not fully locally validated.' }
    else {
        & $pythonExe scripts/browser-acceptance.py --compiled
        if ($LASTEXITCODE -ne 0) { throw 'Real browser acceptance failed.' }
    }
    Write-Host 'Requested checks passed. Review the report.json files and remaining production gates in docs/LOCAL_RELEASE.md.'
} finally { Pop-Location }
