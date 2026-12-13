$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$logDir = Join-Path $repo 'data\logs'
$pythonExe = Join-Path $repo 'backend\.venv\Scripts\python.exe'
function Get-LocalSetting([string]$Name, [string]$Default) {
    $value = [Environment]::GetEnvironmentVariable($Name)
    if ($value) { return $value }
    $envPath = Join-Path $repo '.env'
    if (Test-Path -LiteralPath $envPath) {
        foreach ($line in Get-Content -LiteralPath $envPath) {
            if ($line -match ('^' + [regex]::Escape($Name) + '=(.*)$')) { return $Matches[1].Trim().Trim('"').Trim("'") }
        }
    }
    return $Default
}
$backendPort = [int](Get-LocalSetting 'BACKEND_PORT' '8000')
$frontendPort = [int](Get-LocalSetting 'FRONTEND_PORT' '5173')
$apiUrl = "http://127.0.0.1:$backendPort"
$uiUrl = "http://127.0.0.1:$frontendPort"
function Test-Port([int]$Port) {
    $client = New-Object Net.Sockets.TcpClient
    try { return $client.ConnectAsync('127.0.0.1', $Port).Wait(500) -and $client.Connected } catch { return $false } finally { $client.Dispose() }
}
function Get-OwnedProcess([string]$Name) {
    $path = Join-Path $logDir "$Name.process.json"
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    try { $record = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json } catch { return $null }
    $process = Get-Process -Id $record.id -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().Ticks.ToString() -eq $record.startTicks -and $process.Path -eq $record.path) { return $process }
    return $null
}
function Save-OwnedProcess([string]$Name, $Process) {
    # Start-Process can return before Windows exposes MainModule/Path. Never persist
    # a null executable path: it makes a live process fail the ownership check.
    $deadline = (Get-Date).AddSeconds(5)
    do {
        $fresh = Get-Process -Id $Process.Id -ErrorAction SilentlyContinue
        if (-not $fresh) { throw "$Name exited before process registration. Read data\logs\$Name-error.log." }
        if ($fresh.Path -and $fresh.StartTime) {
            @{ id=$fresh.Id; startTicks=$fresh.StartTime.ToUniversalTime().Ticks.ToString(); path=$fresh.Path } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $logDir "$Name.process.json")
            return
        }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $deadline)
    throw "Cannot verify the executable path for $Name (PID $($Process.Id)). Startup has not been confirmed."
}
function Wait-Service([string]$Name, [string]$Url) {
    $deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $deadline) {
        if (-not (Get-OwnedProcess $Name)) { throw "$Name exited. Read data\logs\$Name-error.log and $Name.log." }
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 4
            if ($response.StatusCode -eq 200) {
                if ($Name -ne 'backend' -or ($response.Content | ConvertFrom-Json).status -eq 'ready') { return }
            }
        } catch { }
        Start-Sleep -Milliseconds 400
    }
    throw "$Name did not become ready at $Url within 60 seconds. Inspect data\logs."
}
