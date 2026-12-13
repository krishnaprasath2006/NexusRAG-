. (Join-Path $PSScriptRoot 'common.ps1')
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
