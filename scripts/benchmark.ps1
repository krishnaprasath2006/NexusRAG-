param([ValidateRange(1,31)][int]$GenerationLimit = 31, [switch]$EnableReranker)
. (Join-Path $PSScriptRoot 'common.ps1')
Push-Location $repo
try {
    $benchmarkArgs = @('scripts/benchmark.py','--generation-limit',"$GenerationLimit")
    if ($EnableReranker) { $benchmarkArgs += '--enable-reranker' }
    & $pythonExe @benchmarkArgs
    if ($LASTEXITCODE -ne 0) { throw 'Benchmark failed; inspect the printed report path.' }
} finally { Pop-Location }
