param([switch]$NoBrowser, [switch]$Lan, [int]$Port)
& (Join-Path $PSScriptRoot 'start.ps1') -Lan:$Lan -Port $Port -OpenBrowser:(-not $NoBrowser)
