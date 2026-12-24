"""
ScholarPilot 内置 Cloudflare Tunnel（外网随行）进程管理模块
封装本机 cloudflared 进程的拉起、日志解析、断线状态追踪与安全停止，
让用户无需手敲命令行即可在网页设置页一键打通外网访问通道。
"""

from collections import deque
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import psutil

from app.config import SERVER_PORT, DATA_DIR, PROJECT_ROOT
from app.database import now_iso
from app.hostc_tunnel import HostcTunnelRunner

# 持久化记录当前拉起的 cloudflared PID，方便服务异常重启或 stop.ps1 清理残留进程
PID_FILE = DATA_DIR / "cloudflared.pid"

# 匹配 Cloudflare Quick Tunnel 输出的临时公网 HTTPS 地址
_QUICK_URL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


def find_cloudflared() -> str | None:
    """按优先级查找本机可用的 cloudflared 可执行文件。"""
    candidates = [
        str(PROJECT_ROOT / "bin" / "cloudflared.exe"),
        shutil.which("cloudflared") or "",
        r"C:\Program Files (x86)\cloudflared\cloudflared.exe",
        r"C:\Program Files\cloudflared\cloudflared.exe",
    ]
    for path_str in candidates:
        if path_str and Path(path_str).is_file():
            return path_str
    return None


def _kill_stale_pid() -> None:
    """安全清理上次遗留的 cloudflared 进程（校验进程名避免误杀已复用 PID）。"""
    if not PID_FILE.exists():
        return
    try:
        pid_text = PID_FILE.read_text(encoding="utf-8").strip()
        if pid_text.isdigit():
            pid = int(pid_text)
            if psutil.pid_exists(pid):
                proc = psutil.Process(pid)
                if "cloudflared" in proc.name().lower():
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except psutil.TimeoutExpired:
                        proc.kill()
    except (OSError, psutil.Error):
        pass
    finally:
        try:
            PID_FILE.unlink(missing_ok=True)
        except OSError:
            pass


def _normalize_custom_url(raw_url: str) -> str:
    """规范化用户填写的固定域名地址，自动补全 https:// 并去掉末尾斜杠。"""
    url = (raw_url or "").strip().rstrip("/")
    if not url:
        return ""
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url
    return url


def _is_transient_429(raw_err: str) -> bool:
    """判断错误日志是否属于 Cloudflare 临时免费通道的瞬时限流（HTTP 429）。"""
    lower = (raw_err or "").lower()
    return "429" in lower or "tunnelstore" in lower


def _format_friendly_error(raw_err: str) -> str:
    """把 cloudflared 底层英文报错转换成用户一眼看懂的中文指引。"""
    if not raw_err:
        return ""
    lower = raw_err.lower()
    if _is_transient_429(raw_err):
        return "Cloudflare 临时免费通道当前出口节点暂时触发限流（HTTP 429），请稍等几秒再点一次开启，或切换到「固定域名通道」（不限流）。"
    if "timeout" in lower or "eof" in lower or "no such host" in lower:
        return f"连接 Cloudflare 节点超时或网络波动，请检查当前网络/代理后重试（原始信息：{raw_err}）"
    return raw_err


class TunnelManager:
    """单实例外网隧道生命周期管理器（线程安全：quick 模式优先走纯 Python hostc，失败自动回退 cloudflared）。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._status: str = "stopped"  # stopped | starting | running | error
        self._mode: str = "quick"  # quick | named
        self._provider: str = ""  # hostc | cloudflared | ""
        self._public_url: str = ""
        self._last_error: str = ""
        self._started_at: str = ""
        self._logs: deque[str] = deque(maxlen=40)
        self._proc: subprocess.Popen | None = None
        self._hostc: HostcTunnelRunner | None = None
        self._intentional_stop: bool = False
        self._ready_event = threading.Event()

    def _stop_cloudflared_locked(self) -> None:
        """在持有锁的前提下停止当前托管的 cloudflared 子进程。"""
        self._intentional_stop = True
        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                except OSError:
                    pass
        _kill_stale_pid()

    def _stop_all_runners(self) -> None:
        """安全停止所有正在运行的外网隧道（在锁外 join hostc 线程以避免状态回调死锁）。"""
        with self._lock:
            self._stop_cloudflared_locked()
            hostc = self._hostc
            self._hostc = None
        if hostc is not None:
            hostc.stop()

    def _monitor_output(
        self,
        proc: subprocess.Popen,
        mode: str,
        token: str,
        custom_url: str,
    ) -> None:
        """后台线程持续读取 cloudflared 输出日志，提取公网 URL 并感知异常退出。"""
        assert proc.stdout is not None
        last_err_line = ""
        try:
            for raw_line in proc.stdout:
                line = raw_line.rstrip("\r\n")
                # 严禁把固定隧道 Token 明文放进日志缓存
                safe_line = line.replace(token, "***TOKEN***") if token else line
                with self._lock:
                    # 避免旧进程在被替换后污染新进程状态
                    if self._proc is not proc:
                        return
                    self._logs.append(safe_line)

                    if mode == "quick":
                        match = _QUICK_URL_RE.search(line)
                        if match and not self._public_url:
                            self._public_url = match.group(0)
                            self._status = "running"
                            self._last_error = ""
                            self._started_at = now_iso()
                            self._ready_event.set()
                    else:
                        if "registered tunnel connection" in line.lower():
                            self._public_url = custom_url
                            self._status = "running"
                            self._last_error = ""
                            if not self._started_at:
                                self._started_at = now_iso()
                            self._ready_event.set()

                    # 记录最近一条告警或错误日志，方便排查连接失败原因
                    lower_line = line.lower()
                    if " err " in lower_line or "error" in lower_line or "failed" in lower_line:
                        last_err_line = safe_line

            exit_code = proc.wait()
            with self._lock:
                if self._proc is not proc:
                    return
                self._proc = None
                try:
                    PID_FILE.unlink(missing_ok=True)
                except OSError:
                    pass
                if not self._intentional_stop:
                    self._status = "error"
                    self._public_url = ""
                    self._last_error = last_err_line or f"cloudflared 意外退出（退出码 {exit_code}）"
                    self._ready_event.set()
        except Exception as exc:
            with self._lock:
                if self._proc is proc:
                    self._proc = None
                    if not self._intentional_stop:
                        self._status = "error"
                        self._last_error = f"隧道日志监听异常：{exc}"
                        self._ready_event.set()

    def _start_cloudflared_once(
        self,
        norm_mode: str,
        norm_token: str,
        norm_url: str,
        local_port: int,
        exe_path: str,
    ) -> dict:
        """执行单次 cloudflared 进程拉起并等待公网通道就绪。"""
        with self._lock:
            self._stop_cloudflared_locked()
            self._logs.clear()
            self._public_url = ""
            self._last_error = ""
            self._started_at = ""
            self._mode = norm_mode
            self._provider = "cloudflared"

            # 强制对本地回环端口绕过系统代理，防止代理软件拦截 127.0.0.1:8765 回源流量
            env = os.environ.copy()
            env["NO_PROXY"] = "127.0.0.1,localhost,::1"
            env["no_proxy"] = "127.0.0.1,localhost,::1"

            # 使用 --protocol http2 走标准 TCP 443 端口，校园网/公司网络下连通率远高于 QUIC(UDP)
            if norm_mode == "named":
                cmd = [
                    exe_path,
                    "tunnel",
                    "--no-autoupdate",
                    "--protocol",
                    "http2",
                    "run",
                    "--token",
                    norm_token,
                ]
            else:
                cmd = [
                    exe_path,
                    "tunnel",
                    "--no-autoupdate",
                    "--protocol",
                    "http2",
                    "--url",
                    f"http://127.0.0.1:{local_port}",
                ]

            self._intentional_stop = False
            self._status = "starting"
            self._ready_event = threading.Event()
            ready_event = self._ready_event

            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as exc:
                self._status = "error"
                self._last_error = f"启动 cloudflared 失败：{exc}"
                return self._snapshot_locked()

            self._proc = proc
            try:
                PID_FILE.write_text(str(proc.pid), encoding="utf-8")
            except OSError:
                pass

            reader = threading.Thread(
                target=self._monitor_output,
                args=(proc, norm_mode, norm_token, norm_url),
                daemon=True,
                name="sp-cloudflared-monitor",
            )
            reader.start()

        # 等待拿到公网地址或注册成功（quick 模式最长等 20 秒，named 模式最长等 15 秒）
        wait_seconds = 20 if norm_mode == "quick" else 15
        ready_event.wait(timeout=wait_seconds)

        with self._lock:
            # 若 quick 模式超过 20 秒仍未拿到公网地址，主动中止并返回友好报错提示
            if norm_mode == "quick" and self._status == "starting" and not self._public_url:
                self._stop_cloudflared_locked()
                self._status = "error"
                self._last_error = "连接 Cloudflare 超时，未获取到临时外网地址，请检查网络或代理后重试。"
            return self._snapshot_locked()

    def _start_cloudflared_with_retry(
        self,
        norm_mode: str,
        norm_token: str,
        norm_url: str,
        local_port: int,
        exe_path: str,
    ) -> dict:
        """拉起 cloudflared；quick 模式遇瞬时 429 自动重试 1 次，并输出中文友好错误提示。"""
        max_attempts = 2 if norm_mode == "quick" else 1
        snap: dict = {}
        for attempt in range(max_attempts):
            snap = self._start_cloudflared_once(norm_mode, norm_token, norm_url, local_port, exe_path)
            if snap.get("status") != "error":
                return snap
            with self._lock:
                if self._intentional_stop:
                    break
            if attempt + 1 < max_attempts and _is_transient_429(snap.get("last_error", "")):
                time.sleep(2.5)
                continue
            break

        with self._lock:
            if self._status == "error" and self._last_error:
                self._last_error = _format_friendly_error(self._last_error)
            return self._snapshot_locked()

    def start(
        self,
        mode: str = "quick",
        token: str = "",
        custom_url: str = "",
        local_port: int = SERVER_PORT,
    ) -> dict:
        """
        启动外网隧道：
        - quick 模式：优先使用纯 Python 内置 hostc 隧道（免额外程序且不触发 CF 429 限流），失败时自动回退 cloudflared
        - named 模式：使用用户配置的 Cloudflare 固定域名 Token 启动 cloudflared
        """
        norm_mode = "named" if mode == "named" else "quick"
        norm_token = (token or "").strip()
        norm_url = _normalize_custom_url(custom_url)

        # 先彻底清理上一次运行的任意隧道实例
        self._stop_all_runners()

        # 1. 零配置免费模式：优先尝试内置 hostc v6 隧道
        if norm_mode == "quick":
            with self._lock:
                self._mode = "quick"
                self._provider = "hostc"
                self._status = "starting"
                self._public_url = ""
                self._last_error = ""
                self._started_at = ""
                self._logs.clear()

            # 用引用变量绑定当前 runner，防止旧实例回调污染后续新实例
            runner_box: list[HostcTunnelRunner] = []

            def on_hostc_state(new_status: str, new_url: str, new_err: str) -> None:
                with self._lock:
                    if not runner_box or self._hostc is not runner_box[0]:
                        return
                    self._status = new_status
                    if new_url:
                        self._public_url = new_url
                    elif new_status == "error":
                        self._public_url = ""
                    self._last_error = new_err

            runner = HostcTunnelRunner(local_port=local_port, on_state_change=on_hostc_state)
            runner_box.append(runner)
            with self._lock:
                self._hostc = runner

            ok, public_url, err_msg = runner.start(timeout=15.0)
            if ok and public_url:
                with self._lock:
                    if self._hostc is runner:
                        self._status = "running"
                        self._provider = "hostc"
                        self._public_url = public_url
                        self._last_error = ""
                        self._started_at = now_iso()
                        self._logs.append(f"hostc 隧道已就绪：{public_url}")
                    return self._snapshot_locked()

            # 内置 hostc 失败时先回收实例，再判断是否回退到本机 cloudflared
            with self._lock:
                if self._hostc is runner:
                    self._hostc = None
            runner.stop()

            exe_path = find_cloudflared()
            if exe_path:
                fb_snap = self._start_cloudflared_with_retry("quick", "", "", local_port, exe_path)
                if fb_snap.get("status") != "error":
                    return fb_snap
                with self._lock:
                    self._last_error = (
                        f"内置通道连接失败（{err_msg}）；备选 Cloudflare 也未连通：{self._last_error}"
                    )
                    return self._snapshot_locked()

            with self._lock:
                self._status = "error"
                self._provider = ""
                self._public_url = ""
                self._last_error = err_msg or "内置外网通道连接失败，请检查网络后重试。"
                return self._snapshot_locked()

        # 2. 固定域名模式：校验 Token/域名并使用本机 cloudflared
        exe_path = find_cloudflared()
        if not exe_path:
            with self._lock:
                self._status = "error"
                self._provider = "cloudflared"
                self._last_error = "固定域名模式需要本机 cloudflared.exe，请先安装或放置到项目 bin 目录。"
                return self._snapshot_locked()

        if not norm_token or not norm_url:
            with self._lock:
                self._status = "error"
                self._provider = "cloudflared"
                self._last_error = "固定域名模式需要同时填写 Tunnel Token 和固定访问网址。"
                return self._snapshot_locked()

        return self._start_cloudflared_with_retry("named", norm_token, norm_url, local_port, exe_path)

    def stop(self) -> dict:
        """停止当前运行的外网隧道（hostc 或 cloudflared）并清理状态与 PID 文件。"""
        self._stop_all_runners()
        with self._lock:
            self._status = "stopped"
            self._provider = ""
            self._public_url = ""
            self._last_error = ""
            self._started_at = ""
            return self._snapshot_locked()

    def _snapshot_locked(self) -> dict:
        """在持有锁时生成当前隧道运行状态快照。"""
        if self._proc is not None and self._proc.poll() is not None and self._status in ("starting", "running"):
            self._status = "error"
            self._public_url = ""
            if not self._last_error:
                self._last_error = f"cloudflared 进程已停止（退出码 {self._proc.returncode}）"
            self._proc = None

        exe_path = find_cloudflared()
        return {
            "status": self._status,
            "mode": self._mode,
            "provider": self._provider,
            "public_url": self._public_url,
            "last_error": self._last_error,
            "started_at": self._started_at,
            "cloudflared_available": bool(exe_path),
            "cloudflared_path": exe_path or "",
            "recent_logs": list(self._logs)[-10:],
        }

    def get_status(self) -> dict:
        """获取当前外网隧道状态快照。"""
        with self._lock:
            return self._snapshot_locked()


# 全局单例隧道管理器
tunnel_manager = TunnelManager()
