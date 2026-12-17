. (Join-Path $PSScriptRoot 'common.ps1')
if (Test-Path -LiteralPath (Join-Path $logDir 'desktop.json')) {
    & $pythonExe (Join-Path $repo 'scripts\desktop.py') stop
    if ($LASTEXITCODE -ne 0) { Write-Warning 'Desktop shutdown not confirmed. Check the server window.' }
}
foreach ($name in @('frontend', 'backend')) {
    $owned = Get-OwnedProcess $name
    if ($owned) {
        & taskkill.exe /PID $owned.Id /T /F | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not stop $name." }
        Write-Host "Stopped $name."
    } else { Write-Host "$name has no live process owned by this launcher." }
    $record = Join-Path $logDir "$name.process.json"
    if (Test-Path -LiteralPath $record) { Remove-Item -LiteralPath $record }
}
