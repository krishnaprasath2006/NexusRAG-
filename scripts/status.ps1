. (Join-Path $PSScriptRoot 'common.ps1')
foreach ($service in @(@('backend', "$apiUrl/api/v1/health/ready"), @('frontend', $uiUrl))) {
    $owned = Get-OwnedProcess $service[0]
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $service[1] -TimeoutSec 5
        Write-Host "$($service[0]): HTTP $($response.StatusCode), launcher owned: $([bool]$owned), $($service[1])"
        if ($service[0] -eq 'backend') { Write-Host $response.Content }
    } catch { Write-Host "$($service[0]): NOT READY at $($service[1]). Inspect data\logs." }
}
