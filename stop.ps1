# ScholarPilot 安全停止脚本：查找并结束监听 8765 端口的服务进程，同时清理托管的 cloudflared 隧道进程
$Conns = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue

if (-not $Conns) {
    Write-Host "当前 8765 端口没有正在运行的 ScholarPilot 服务。" -ForegroundColor Yellow
} else {
    $Pids = $Conns | Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($PidItem in $Pids) {
        Stop-Process -Id $PidItem -Force -ErrorAction SilentlyContinue
        Write-Host "已停止 ScholarPilot 服务进程（PID: $PidItem）。" -ForegroundColor Green
    }
}

# 同步清理可能残留的 cloudflared 外网随行进程（仅在进程名确认匹配时结束，防止误杀）
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$TunnelPidFile = Join-Path $RootDir "data\cloudflared.pid"
if (Test-Path $TunnelPidFile) {
    $TunnelPidText = (Get-Content $TunnelPidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($TunnelPidText -match '^\d+$') {
        $TunnelProc = Get-Process -Id ([int]$TunnelPidText) -ErrorAction SilentlyContinue
        if ($TunnelProc -and $TunnelProc.ProcessName -like "*cloudflared*") {
            Stop-Process -Id $TunnelProc.Id -Force -ErrorAction SilentlyContinue
            Write-Host "已停止外网随行隧道进程（PID: $($TunnelProc.Id)）。" -ForegroundColor Green
        }
    }
    Remove-Item $TunnelPidFile -Force -ErrorAction SilentlyContinue
}
