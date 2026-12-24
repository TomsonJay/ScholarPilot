param([int]$Port)
$ErrorActionPreference = "Stop"
$arguments = @((Join-Path $PSScriptRoot 'backend\serve.py'), 'stop')
if ($Port) { $arguments += @('--port', $Port) }
& (Join-Path $PSScriptRoot 'backend\.venv\Scripts\python.exe') @arguments
if ($LASTEXITCODE) { throw "ScholarPilot shutdown failed." }
