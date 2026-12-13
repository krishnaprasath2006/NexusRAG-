param([int]$GenerationLimit = 31)
. (Join-Path $PSScriptRoot 'common.ps1')
Push-Location $repo
try {
    & $pythonExe scripts/benchmark.py --generation-limit $GenerationLimit
    if ($LASTEXITCODE -ne 0) { throw 'Benchmark failed; inspect the printed report path.' }
} finally { Pop-Location }
