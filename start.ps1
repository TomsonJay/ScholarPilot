param([switch]$Lan, [int]$Port, [switch]$OpenBrowser)
$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw "Python environment missing. See README.md." }
$action = if ($OpenBrowser) { 'open' } else { 'start' }
$arguments = @((Join-Path $PSScriptRoot 'backend\serve.py'), $action)
if ($Lan) { $arguments += '--lan' }
if ($Port) { $arguments += @('--port', $Port) }
& $python @arguments
if ($LASTEXITCODE) { throw "ScholarPilot startup failed." }
