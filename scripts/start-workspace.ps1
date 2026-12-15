# Explicit local desktop mode: opens the existing owner dashboard without typing
# a NexusRAG password or using email. Backend authentication remains enforced.
& (Join-Path $PSScriptRoot 'start-release.ps1') -OpenWorkspace
