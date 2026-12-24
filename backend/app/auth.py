"""
ScholarPilot 外网访问安全鉴权模块
提供：
1. 本机直连识别（严格校验来源 IP、代理头与 Host 头，避免把 Cloudflare 隧道流量误判为本机直连）
2. PBKDF2-SHA256 口令哈希与校验（零第三方依赖）
3. HMAC-SHA256 签名会话 Cookie（支持全设备密钥轮换踢下线）
4. 登录防爆破限流器（5 分钟内最多允许 5 次失败尝试）
"""

import hashlib
import hmac
import secrets
import threading
import time
from fastapi import Request

from app.database import db_session, now_iso
from app.logger import get_logger
from app.utils import get_app_settings_map

logger = get_logger("auth")

# 会话 Cookie 名称与默认有效期（30 天）
SESSION_COOKIE_NAME = "sp_session"
SESSION_TTL_SECONDS = 30 * 24 * 3600

# 防爆破限流参数：同一 IP 在 300 秒内最多连续失败 5 次；内存跟踪最多 2000 个 IP 防止字典膨胀
RATE_LIMIT_MAX_ATTEMPTS = 5
RATE_LIMIT_WINDOW_SECONDS = 300
MAX_TRACKED_IPS = 2000


def _extract_host_name(raw_host: str) -> str:
    """从 HTTP Host 头中剥离端口号，统一返回小写主机名。"""
    host = (raw_host or "").strip().lower()
    if not host:
        return ""
    # 处理带方括号的 IPv6 地址，例如 [::1]:8765
    if host.startswith("["):
        end_idx = host.find("]")
        if end_idx != -1:
            return host[1:end_idx]
    # 处理常规 host:port（仅当只有一个冒号时视为带端口）
    if host.count(":") == 1:
        return host.split(":", 1)[0]
    return host


def is_local_direct(request: Request) -> bool:
    """
    严格判断请求是否来自本机浏览器直接访问（127.0.0.1 / localhost / ::1）。
    注意：cloudflared 隧道也是跑在本机并转发到 127.0.0.1:8765，因此必须同时检查代理头与 Host 头，
    绝不能只看 client.host == 127.0.0.1！
    """
    # 1. TCP 直连来源必须是本机回环地址
    client_host = request.client.host if request.client else ""
    if client_host not in ("127.0.0.1", "::1"):
        return False

    # 2. 只要带有任意反向代理或 Cloudflare 转发头，一律视为非本机直连
    proxy_headers = (
        "cf-connecting-ip",
        "cf-ray",
        "x-forwarded-for",
        "x-forwarded-host",
        "forwarded",
    )
    for header_name in proxy_headers:
        if (request.headers.get(header_name) or "").strip():
            return False

    origin = request.headers.get("origin")
    if origin:
        from urllib.parse import urlsplit
        try:
            if urlsplit(origin).hostname not in ("localhost", "127.0.0.1", "::1"):
                return False
        except ValueError:
            return False

    # 3. 请求头 Host 也必须是本机回环域名或 IP
    hostname = _extract_host_name(request.headers.get("host", ""))
    return hostname in ("127.0.0.1", "localhost", "::1")


def get_client_ip(request: Request) -> str:
    """获取真实客户端 IP（优先取 Cloudflare 透传头，其次 X-Forwarded-For，最后取直连 IP）。"""
    cf_ip = (request.headers.get("cf-connecting-ip") or "").strip()
    if cf_ip:
        return cf_ip
    xff = (request.headers.get("x-forwarded-for") or "").strip()
    if xff:
        # X-Forwarded-For 可能包含多级代理，第一个才是客户端源 IP
        return xff.split(",", 1)[0].strip()
    return request.client.host if request.client else "unknown"


def is_https_request(request: Request) -> bool:
    """判断当前请求是否走 HTTPS（兼容 Cloudflare 终止 TLS 后转发到本地 HTTP 的场景）。"""
    if request.url.scheme.lower() == "https":
        return True
    proto = (request.headers.get("x-forwarded-proto") or "").strip().lower()
    return proto == "https"


def hash_password(password: str) -> str:
    """使用随机 16 字节盐 + PBKDF2-SHA256（12 万次迭代）生成不可逆口令哈希。"""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """恒定时间校验用户输入的口令是否与数据库存储的哈希匹配。"""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected_dk = bytes.fromhex(parts[2])
    except ValueError:
        return False
    actual_dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return hmac.compare_digest(actual_dk, expected_dk)


def ensure_session_secret(conn) -> str:
    """读取签名密钥；若数据库尚无密钥则自动生成一条并持久化。"""
    row = conn.execute(
        "SELECT value FROM app_settings WHERE key = 'remote_session_secret'"
    ).fetchone()
    existing = (row["value"] if row else "").strip()
    if existing:
        return existing

    # 生成 32 字节（64 位十六进制）随机签名密钥
    new_secret = secrets.token_hex(32)
    conn.execute(
        """
        INSERT INTO app_settings (key, value, updated_at)
        VALUES ('remote_session_secret', ?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        """,
        (new_secret, now_iso()),
    )
    return new_secret


def rotate_session_secret(conn) -> str:
    """轮换签名密钥（修改口令时调用，使之前已登录的其他设备 Cookie 立即失效）。"""
    new_secret = secrets.token_hex(32)
    conn.execute(
        """
        INSERT INTO app_settings (key, value, updated_at)
        VALUES ('remote_session_secret', ?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        """,
        (new_secret, now_iso()),
    )
    return new_secret


def create_session_token(secret: str, ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
    """签发带过期时间的会话令牌（格式：sp1.<过期时间戳>.<HMAC-SHA256 签名>）。"""
    exp = int(time.time()) + ttl_seconds
    payload = f"sp1.{exp}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session_token(token: str, secret: str) -> bool:
    """校验会话令牌的格式、签名和有效期。"""
    if not token or not secret:
        return False
    parts = token.split(".")
    if len(parts) != 3:
        return False
    ver, exp_str, sig = parts
    if ver != "sp1":
        return False
    try:
        exp = int(exp_str)
    except ValueError:
        return False
    # 已过期的令牌直接拒绝
    if exp <= int(time.time()):
        return False
    payload = f"{ver}.{exp_str}"
    expected_sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected_sig, sig)


def get_auth_state(request: Request) -> dict:
    """汇总当前请求的鉴权状态：是否启用密码锁、是否本机直连、是否需要拦截及是否已解锁。"""
    with db_session() as conn:
        settings = get_app_settings_map(conn)

    auth_enabled = (
        settings.get("remote_auth_enabled", "0") == "1"
        and bool(settings.get("remote_password_hash", "").strip())
    )
    is_local = is_local_direct(request)
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME, "")
    secret = settings.get("remote_session_secret", "")
    cookie_valid = verify_session_token(cookie_token, secret) if auth_enabled else False

    # 本机直连默认免密；外网或局域网其他设备需启用密码锁并校验会话 Cookie
    auth_required = not is_local
    authenticated = is_local or cookie_valid
    return {
        "auth_enabled": auth_enabled,
        "auth_required": auth_required,
        "authenticated": authenticated,
        "is_local": is_local,
        "app_title": settings.get("app_title", "ScholarPilot 学业副驾驶"),
    }


class LoginRateLimiter:
    """线程安全的内存级登录限流器，防止外网口令被暴力枚举。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}

    def _prune(self, ip: str, now: float) -> list[float]:
        """清理超过统计时间窗口的旧失败时间戳。"""
        timestamps = [t for t in self._failures.get(ip, []) if now - t < RATE_LIMIT_WINDOW_SECONDS]
        if timestamps:
            self._failures[ip] = timestamps
        else:
            self._failures.pop(ip, None)
        return timestamps

    def is_blocked(self, ip: str) -> tuple[bool, int]:
        """检查指定 IP 当前是否处于锁定冷却期，并返回剩余等待秒数。"""
        now = time.time()
        with self._lock:
            recent = self._prune(ip, now)
            if len(recent) >= RATE_LIMIT_MAX_ATTEMPTS:
                wait_seconds = max(1, int(RATE_LIMIT_WINDOW_SECONDS - (now - recent[0])))
                logger.warning("触发登录防爆破拦截：IP=%s，剩余冷却 %d 秒", ip, wait_seconds)
                return True, wait_seconds
            return False, 0

    def record_failure(self, ip: str) -> None:
        """记录一次口令验证失败（同时保护字典容量不无限增长）。"""
        now = time.time()
        with self._lock:
            # 当追踪 IP 数量达到上限时，先全量清理过期条目，仍超限则淘汰最早记录
            if ip not in self._failures and len(self._failures) >= MAX_TRACKED_IPS:
                for k in list(self._failures.keys()):
                    self._prune(k, now)
                while len(self._failures) >= MAX_TRACKED_IPS:
                    oldest_key = next(iter(self._failures))
                    self._failures.pop(oldest_key, None)

            recent = self._prune(ip, now)
            recent.append(now)
            self._failures[ip] = recent

    def reset(self, ip: str) -> None:
        """登录成功后清空该 IP 的失败计数。"""
        with self._lock:
            self._failures.pop(ip, None)


# 全局单例登录限流器
login_rate_limiter = LoginRateLimiter()
