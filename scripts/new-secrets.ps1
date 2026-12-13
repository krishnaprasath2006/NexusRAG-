$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$envPath = Join-Path $repo '.env'
if (-not (Test-Path -LiteralPath $envPath)) { Copy-Item (Join-Path $repo '.env.example') $envPath }
function New-Token {
    $bytes = [byte[]]::new(48)
    $generator = [System.Security.Cryptography.RNGCryptoServiceProvider]::new()
    try { $generator.GetBytes($bytes) } finally { $generator.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
}
$key = New-Token
$bootstrap = New-Token
$content = [System.IO.File]::ReadAllText($envPath)
$content = [regex]::Replace($content, '(?m)^NEXUS_SECRET_KEY=.*$', "NEXUS_SECRET_KEY=$key")
$content = [regex]::Replace($content, '(?m)^NEXUSRAG_BOOTSTRAP_TOKEN=.*$', "NEXUSRAG_BOOTSTRAP_TOKEN=$bootstrap")
[System.IO.File]::WriteAllText($envPath, $content, [System.Text.UTF8Encoding]::new($false))
Write-Host 'Local secrets written to .env. Keep that file private.'
Write-Host 'First-run setup uses a short local code instead of the long secret.'
$venvPython = Join-Path $repo 'backend\.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $venvPython) { & $venvPython (Join-Path $repo 'scripts\show-setup-code.py') }
else { Write-Host 'Run .\scripts\show-setup-code.ps1 after installing Python 3.11.' }
