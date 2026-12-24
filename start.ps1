# ScholarPilot 一键后台启动脚本（全部运行在 D 盘，不占用 C 盘）
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$PythonExe = Join-Path $BackendDir ".venv\Scripts\python.exe"
$LogDir = Join-Path $RootDir "data"
$StdoutLog = Join-Path $LogDir "server.stdout.log"
$StderrLog = Join-Path $LogDir "server.stderr.log"

# 1. 确保日志与数据目录存在
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

# 2. 检查虚拟环境是否存在
if (-not (Test-Path $PythonExe)) {
    Write-Host "未找到 Python 虚拟环境：$PythonExe" -ForegroundColor Red
    exit 1
}

# 3. 检查 8765 端口是否已经在运行，避免重复启动
$Existing = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
if ($Existing) {
    Write-Host "ScholarPilot 已在 8765 端口运行中（PID: $($Existing[0].OwningProcess)）！" -ForegroundColor Yellow
    Write-Host "本机访问：http://127.0.0.1:8765" -ForegroundColor Green
    exit 0
}

# 4. 后台拉起 Uvicorn 服务，监听 0.0.0.0:8765 以支持同 Wi-Fi 安卓手机访问
$ArgsList = @("-m", "uvicorn", "app.main:app", "--app-dir", $BackendDir, "--host", "0.0.0.0", "--port", "8765")
$Proc = Start-Process -FilePath $PythonExe -ArgumentList $ArgsList -WorkingDirectory $BackendDir -WindowStyle Hidden -RedirectStandardOutput $StdoutLog -RedirectStandardError $StderrLog -PassThru

Start-Sleep -Seconds 2
Write-Host "ScholarPilot 已启动！（后台进程 PID: $($Proc.Id)）" -ForegroundColor Green
Write-Host "电脑浏览器打开：http://127.0.0.1:8765" -ForegroundColor Cyan

# 5. 输出局域网地址，方便安卓手机同 Wi-Fi 打开
$LanIps = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {
    $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*"
} | Select-Object -ExpandProperty IPAddress
foreach ($ip in $LanIps) {
    Write-Host "手机同 Wi-Fi 打开：http://${ip}:8765" -ForegroundColor Cyan
}
