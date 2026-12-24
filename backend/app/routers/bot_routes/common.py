"""
ScholarPilot 机器人与推送路由共享模块：
包含 Pydantic 模型、安全配置读写（敏感密钥自动加密）、Token 初始化、通道脱敏与头像文件定位。
"""

import json
from pathlib import Path
import secrets
import sqlite3
from typing import Any, Literal
from pydantic import BaseModel, Field

from app.config import DATA_DIR
from app.database import now_iso
from app.utils import get_app_settings_map, mask_api_key, upsert_app_settings

# 需要掩码脱敏的推送通道敏感键名集合
_SENSITIVE_CHANNEL_KEYS = {
    "corp_secret",
    "token",
    "sendkey",
    "secret",
    "device_key",
    "auth_header",
    "app_secret",
    "client_secret",
    "auth_code",
}

# 允许上传的机器人头像后缀与最大体积（5 MB）
_ALLOWED_AVATAR_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
_MAX_AVATAR_BYTES = 5 * 1024 * 1024


class BotConfigUpdate(BaseModel):
    """更新机器人名称、头像、人设与全渠道接入配置。"""

    bot_name: str | None = Field(default=None, min_length=1, max_length=30)
    bot_avatar: str | None = Field(default=None, max_length=500)
    bot_persona: str | None = Field(default=None, max_length=1000)
    wecom_corp_id: str | None = Field(default=None, max_length=120)
    wecom_agent_id: str | None = Field(default=None, max_length=60)
    wecom_corp_secret: str | None = Field(default=None, max_length=256)
    wecom_token: str | None = Field(default=None, max_length=128)
    wecom_encoding_aes_key: str | None = Field(default=None, max_length=128)
    wecom_api_base: str | None = Field(default=None, max_length=300)
    wecom_default_touser: str | None = Field(default=None, max_length=120)
    wechat_mp_token: str | None = Field(default=None, max_length=128)
    wechat_mp_app_id: str | None = Field(default=None, max_length=120)
    wechat_mp_app_secret: str | None = Field(default=None, max_length=256)
    wechat_mp_template_id: str | None = Field(default=None, max_length=128)
    feishu_app_id: str | None = Field(default=None, max_length=120)
    feishu_app_secret: str | None = Field(default=None, max_length=256)
    feishu_enabled: bool | None = None
    dingtalk_client_id: str | None = Field(default=None, max_length=120)
    dingtalk_client_secret: str | None = Field(default=None, max_length=256)
    dingtalk_enabled: bool | None = None
    rotate_bot_token: bool = False
    rotate_ingest_token: bool = False
    sync_wecom_push_channel: bool = True
    sync_push_channel: bool = True


class PushplusWizardBody(BaseModel):
    """（旧/可选）PushPlus 一键绑定与测试请求体。"""

    token: str = Field(..., min_length=6, max_length=128)
    bot_name: str | None = Field(default=None, max_length=30)
    test_now: bool = True


class EmailWizardBody(BaseModel):
    """方案 1（永久免费主力）：QQ / 163 邮箱 SMTP → 微信自带「QQ邮箱提醒」配置体。"""

    email: str = Field(..., min_length=5, max_length=120)
    auth_code: str = Field(default="", max_length=128)
    smtp_host: str = Field(default="", max_length=120)
    bot_name: str | None = Field(default=None, max_length=30)
    test_now: bool = True


class NtfyWizardBody(BaseModel):
    """方案 1（免注册极速弹窗备选）：ntfy 手机订阅频道配置体。"""

    topic: str = Field(..., min_length=3, max_length=100)
    server_url: str = Field(default="https://ntfy.sh", max_length=200)
    test_now: bool = True


class WechatMpTestBody(BaseModel):
    """方案 3：微信测试号一键验收推送请求体。"""

    prefer_template: bool = False


class BotChatBody(BaseModel):
    """网页端与 AI 助手聊天请求体（阶段 4 支持可选附图发图讲题）。"""

    message: str = Field(default="", max_length=2000)
    session_id: str = Field(default="web_default", max_length=80)
    image_base64: str | None = Field(default=None, max_length=6000000)
    image_mime: str | None = Field(default=None, max_length=60)


class PushChannelCreate(BaseModel):
    """新增主动推送通道请求体。"""

    name: str = Field(..., min_length=1, max_length=80)
    channel_type: Literal[
        "email_smtp",
        "wecom_app",
        "wechat_mp_app",
        "feishu_app",
        "dingtalk_app",
        "wecom_webhook",
        "dingtalk",
        "feishu",
        "pushplus",
        "serverchan",
        "ntfy",
        "bark",
        "custom_webhook",
        "windows_toast",
    ]
    config: dict[str, Any] = Field(default_factory=dict)
    scenes: list[str] = Field(default_factory=lambda: ["course", "ddl", "radar", "digest"])
    is_enabled: bool = True


class PushChannelUpdate(BaseModel):
    """编辑主动推送通道请求体。"""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    config: dict[str, Any] | None = None
    scenes: list[str] | None = None
    is_enabled: bool | None = None


class NotificationRulesUpdate(BaseModel):
    """更新勿扰时段、早晚报时间与课前/DDL 提醒规则。"""

    dnd_enabled: bool | None = None
    dnd_start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    dnd_end: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    course_push_enabled: bool | None = None
    ddl_alert_days: str | None = Field(default=None, max_length=40)
    digest_morning_enabled: bool | None = None
    digest_morning_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    digest_evening_enabled: bool | None = None
    digest_evening_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    digest_catchup_enabled: bool | None = None


class DigestPreviewBody(BaseModel):
    """早晚报预览或立即试发请求体。"""

    mode: Literal["morning", "evening"] = "morning"


def _save_settings(conn: sqlite3.Connection, updates: dict[str, str]) -> None:
    """批量写入 app_settings 配置表（敏感密钥自动加密）。"""
    upsert_app_settings(conn, updates, ts=now_iso())


def _ensure_tokens(conn: sqlite3.Connection) -> tuple[str, str]:
    """确保机器人 Webhook Token、快捷投喂 Token 与测试号随机 Token 已自动生成。"""
    settings = get_app_settings_map(conn)
    bot_tok = settings.get("bot_webhook_token", "").strip()
    ing_tok = settings.get("ingest_webhook_token", "").strip()
    mp_tok = settings.get("wechat_mp_token", "").strip()
    updates: dict[str, str] = {}
    if not bot_tok:
        bot_tok = secrets.token_hex(16)
        updates["bot_webhook_token"] = bot_tok
    if not ing_tok:
        ing_tok = secrets.token_hex(16)
        updates["ingest_webhook_token"] = ing_tok
    if not mp_tok:
        updates["wechat_mp_token"] = f"sp_{secrets.token_hex(6)}"
    if updates:
        _save_settings(conn, updates)
    return bot_tok, ing_tok


def _ensure_auto_push_channel(
    conn: sqlite3.Connection,
    channel_type: str,
    default_name: str,
) -> None:
    """若该原生应用类型尚未建过主动推送通道，自动补充一条等待确认的默认通道。"""
    exists = conn.execute(
        "SELECT id FROM push_channels WHERE channel_type = ? LIMIT 1",
        (channel_type,),
    ).fetchone()
    if not exists:
        ts = now_iso()
        conn.execute(
            """
            INSERT INTO push_channels (name, channel_type, config_json, scenes_json, is_enabled, created_at, updated_at)
            VALUES (?, ?, '{}', '["course","ddl","radar","digest"]', 0, ?, ?)
            """,
            (default_name, channel_type, ts, ts),
        )


def _mask_channel_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """把推送通道里的密钥字段做脱敏处理后返回给前端。"""
    masked = {}
    for k, v in cfg.items():
        s = str(v or "")
        if k in _SENSITIVE_CHANNEL_KEYS and s:
            masked[k] = mask_api_key(s)
        else:
            masked[k] = v
    return masked


def _serialize_channel(row) -> dict[str, Any]:
    """序列化 push_channels 行。"""
    d = dict(row)
    try:
        raw_cfg = json.loads(d.pop("config_json", "{}") or "{}")
    except json.JSONDecodeError:
        raw_cfg = {}
    try:
        d["scenes"] = json.loads(d.pop("scenes_json", "[]") or "[]")
    except json.JSONDecodeError:
        d["scenes"] = ["course", "ddl", "radar", "digest"]
    d["config"] = _mask_channel_config(raw_cfg)
    d["is_enabled"] = bool(d.get("is_enabled"))
    d["last_test_ok"] = bool(d.get("last_test_ok"))
    return d


def _find_local_avatar_file() -> Path | None:
    """查找 D 盘 data 目录下保存的机器人头像文件。"""
    for ext in _ALLOWED_AVATAR_EXTS:
        cand = DATA_DIR / f"bot_avatar{ext}"
        if cand.is_file():
            return cand
    return None
