# ScholarPilot 一键启动与打开网页脚本（全部运行在 D 盘，避免占用 C 盘）
param(
    # 可选开关：仅启动后台服务但不自动弹浏览器（方便脚本自动化测试）
    [switch]$NoBrowser
)

# 遇到未捕获异常时及时暴露，避免静默失败
$ErrorActionPreference = "Stop"

# 1. 初始化核心路径与访问地址常量
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path          # 获取当前脚本所在根目录（D:\MovedWorkspace\ScholarPilot）
$StartScript = Join-Path $RootDir "start.ps1"                       # 指向现有的后台拉起脚本
$HealthUrl = "http://127.0.0.1:8765/api/health"                     # 后端健康检查接口地址
$AppUrl = "http://127.0.0.1:8765"                                   # 浏览器默认打开的本地主页地址
$StderrLog = Join-Path $RootDir "data\server.stderr.log"            # 后端标准错误日志路径，用于异常排错提示

# 2. 定义健康检查辅助函数：向 /api/health 发请求，返回 HTTP 200 则认为后端已就绪
function Test-ScholarPilotHealth {
    try {
        # 设置 2 秒短超时，防止端口未监听或卡死时拖慢轮询
        $Resp = Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
        return ($Resp.StatusCode -eq 200)
    } catch {
        # 请求失败或超时均视为服务尚未就绪
        return $false
    }
}

# 3. 定义打开网页辅助函数：除非指定 -NoBrowser，否则用默认浏览器打开主页
function Open-ScholarPilotBrowser {
    if (-not $NoBrowser) {
        Start-Process $AppUrl
    }
}

# 4. 如果服务已经在健康运行中，直接打开网页并退出（秒开体验）
if (Test-ScholarPilotHealth) {
    Open-ScholarPilotBrowser
    exit 0
}

# 5. 检查 start.ps1 是否存在，防止路径缺失时直接报错闪退
if (-not (Test-Path $StartScript)) {
    $Shell = New-Object -ComObject WScript.Shell
    [void]$Shell.Popup("未找到启动脚本：`n$StartScript", 0, "ScholarPilot 启动失败", 16)
    exit 1
}

# 6. 调用现有 start.ps1 在后台拉起 Uvicorn 服务
try {
    & $StartScript | Out-Null
    if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) {
        throw "start.ps1 返回非零退出码：$LASTEXITCODE"
    }
} catch {
    # 若拉起脚本本身执行异常，弹出友好中文提示框并退出
    $Shell = New-Object -ComObject WScript.Shell
    $Msg = "启动脚本执行出错：$($_.Exception.Message)`n请查看日志：$StderrLog"
    [void]$Shell.Popup($Msg, 0, "ScholarPilot 启动失败", 16)
    exit 1
}

# 7. 轮询等待后端健康就绪（每 400 毫秒检查一次，最多 35 次 ≈ 14 秒）
$Ready = $false
for ($i = 0; $i -lt 35; $i++) {
    if (Test-ScholarPilotHealth) {
        $Ready = $true
        break
    }
    Start-Sleep -Milliseconds 400
}

# 8. 根据就绪结果决定：打开浏览器 或 弹窗提示排查日志
if ($Ready) {
    Open-ScholarPilotBrowser
    exit 0
} else {
    $Shell = New-Object -ComObject WScript.Shell
    $FailMsg = "ScholarPilot 后端在 14 秒内未完成响应。`n请检查错误日志：`n$StderrLog"
    [void]$Shell.Popup($FailMsg, 0, "ScholarPilot 启动超时", 48)
    exit 1
}