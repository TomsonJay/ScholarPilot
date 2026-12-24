"""
ScholarPilot 安全与隐私防护核心模块
职责：
1. SSRF（服务端请求伪造）防御：阻止雷达抓取、快捷投喂、乐高 API 技能访问本机回环或局域网内网地址；
2. 本地凭据透明加密：使用 D 盘专属密钥（data/.secret.key + Fernet 对称加密）保护数据库里的 API Key 与机器人密钥，
   同时 100% 向后兼容历史上已明文存库的旧配置；
3. 备份脱敏器：在导出外传/分享备份时，可选自动剥离 API Key、口令哈希与第三方平台密钥。
"""

import ipaddress
import os
from pathlib import Path
import socket
import sqlite3
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken

from app.config import DATA_DIR
from app.logger import get_logger

logger = get_logger("security")

# 加密秘钥存放在 D 盘工作区，绝不占用 C 盘
KEY_FILE = DATA_DIR / ".secret.key"
_ENC_PREFIX = "enc:v1:"

# app_settings 表中需要加密与脱敏的敏感配置键名集合
SENSITIVE_SETTING_KEYS: set[str] = {
    "wecom_corp_secret",
    "wecom_encoding_aes_key",
    "wechat_mp_app_secret",
    "feishu_app_secret",
    "dingtalk_client_secret",
    "remote_tunnel_token",
    "bot_webhook_token",
    "ingest_webhook_token",
}

# 禁止访问的常见内网主机名后缀
_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}
_BLOCKED_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".arpa")


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """判断单个 IP 地址是否属于回环、内网、链路本地或保留地址段。"""
    # 处理 IPv4-mapped IPv6 地址（如 ::ffff:127.0.0.1），还原为 IPv4 再校验
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return bool(
        ip_obj.is_loopback
        or ip_obj.is_private
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_external_url(url: str, allow_private: bool = False) -> str:
    """
    校验外部 HTTP/HTTPS URL 是否安全，防止 SSRF 攻击把请求拐回本机或局域网：
    - 只允许 http / https 协议；
    - 拦截 localhost、*.local 等内网主机名；
    - 解析目标域名对应 IP，拦截 127.0.0.0/8、10.0.0.0/8、172.16.0.0/12、192.168.0.0/16、169.254.0.0/16、::1 等内网段。
    """
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("网址不能为空")

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError("仅支持 http:// 或 https:// 协议的网址")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("网址缺少有效的域名或 IP")

    if not allow_private:
        if host in _BLOCKED_HOSTNAMES or any(host.endswith(suf) for suf in _BLOCKED_SUFFIXES):
            raise ValueError("安全拦截：不允许访问本机或局域网内部域名")

        # 1. 若本身是 IP 字面量，直接判定是否内网
        try:
            ip_lit = ipaddress.ip_address(host)
            if _is_forbidden_ip(ip_lit):
                raise ValueError("安全拦截：不允许访问本机回环或局域网私有 IP 地址")
            return cleaned
        except ValueError as ip_exc:
            # 区分“合法内网 IP 被拦截”与“不是 IP 字面量（属于域名）”
            if "安全拦截" in str(ip_exc):
                raise

        # 2. 对域名做 DNS 解析，校验全部解析结果，避免 DNS 指向 127.0.0.1 / 192.168.x.x
        port = parsed.port or (443 if scheme == "https" else 80)
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise ValueError(f"无法解析目标域名（{host}）：{exc}") from exc

        for info in infos:
            addr_raw = info[4][0].split("%", 1)[0]
            try:
                ip_obj = ipaddress.ip_address(addr_raw)
            except ValueError:
                continue
            if _is_forbidden_ip(ip_obj):
                raise ValueError(f"安全拦截：目标域名 {host} 解析到了内网保留地址，已拒绝访问")

    return cleaned


def _get_fernet() -> Fernet:
    """加载或初始化 D 盘本地对称加密钥匙，用于静默加密敏感凭据。"""
    key_path = KEY_FILE
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if key_path.is_file():
        raw_key = key_path.read_bytes().strip()
        return Fernet(raw_key)

    # 首次使用时自动生成独立钥匙并持久化在 D 盘
    new_key = Fernet.generate_key()
    key_path.write_bytes(new_key)
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return Fernet(new_key)


def encrypt_secret(value: str) -> str:
    """将敏感文本加密为 enc:v1:... 密文；空字符串保持为空，已是密文则不重复加密。"""
    raw = value or ""
    if not raw.strip():
        return ""
    if raw.startswith(_ENC_PREFIX):
        return raw
    token = _get_fernet().encrypt(raw.encode("utf-8")).decode("ascii")
    return f"{_ENC_PREFIX}{token}"


def decrypt_secret(value: str) -> str:
    """解密 enc:v1:... 密文；若属于历史遗留明文，则原样透传以保证无缝兼容。"""
    raw = value or ""
    if not raw:
        return ""
    if not raw.startswith(_ENC_PREFIX):
        return raw
    payload = raw[len(_ENC_PREFIX) :]
    try:
        return _get_fernet().decrypt(payload.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        logger.warning("解密本地敏感配置失败（可能更换过 .secret.key）：%s", exc)
        return ""


def encrypt_setting_value(key: str, value: str) -> str:
    """按配置键名判断是否属于敏感凭据，自动决定是否加密落库。"""
    if key in SENSITIVE_SETTING_KEYS:
        return encrypt_secret(value)
    return value


def decrypt_setting_value(key: str, value: str) -> str:
    """读取配置时，若属于敏感键则自动解密还原。"""
    if key in SENSITIVE_SETTING_KEYS:
        return decrypt_secret(value)
    return value


def sanitize_sqlite_backup(db_file: Path) -> None:
    """
    备份脱敏清理器：
    在分享或外传备份包前，清空临时库副本中的大模型 API Key、平台密钥、访问口令哈希与会话密钥。
    """
    conn = sqlite3.connect(str(db_file))
    try:
        # 1. 清空大模型 API Key，保留厂商与模型名骨架
        conn.execute("UPDATE llm_profiles SET api_key = ''")
        # 2. 清空所有敏感应用设置与外网口令哈希
        purge_keys = sorted(SENSITIVE_SETTING_KEYS | {"remote_password_hash", "remote_session_secret"})
        placeholders = ",".join("?" for _ in purge_keys)
        conn.execute(f"UPDATE app_settings SET value = '' WHERE key IN ({placeholders})", purge_keys)
        # 3. 清空推送渠道里的 Webhook/Token 密钥详情
        conn.execute("UPDATE push_channels SET config_json='{}',is_enabled=0,last_test_ok=0,last_tested_at='',last_error=''")
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='private_bindings'").fetchone():
            conn.execute("DELETE FROM private_bindings")
            conn.execute("DELETE FROM private_events")
            conn.execute("UPDATE push_channels SET confirmed_at=''")
        conn.execute("""UPDATE app_settings SET value='' WHERE key LIKE '%_last_%'
                        OR key IN ('feishu_enabled','dingtalk_enabled','remote_auth_enabled')""")
        conn.commit()
        # 4. 重整数据库页空间，彻底抹除已删除页中的残留明文碎片
        conn.execute("VACUUM")
    finally:
        conn.close()
