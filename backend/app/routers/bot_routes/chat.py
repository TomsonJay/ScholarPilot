"""
ScholarPilot 机器人配置、头像管理 & 网页端同步/SSE 流式聊天路由
"""

import json
import secrets
import time
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from app.bot_brain import handle_bot_message, handle_bot_message_stream
from app.config import LAN_ENABLED, SERVER_PORT, DATA_DIR, get_local_lan_ips
from app.database import db_session
from app.routers.bot_routes.common import (
    _ALLOWED_AVATAR_EXTS,
    _MAX_AVATAR_BYTES,
    BotChatBody,
    BotConfigUpdate,
    _ensure_auto_push_channel,
    _ensure_tokens,
    _find_local_avatar_file,
    _save_settings,
)
from app.stream_bots import stream_bot_manager
from app.tunnel import tunnel_manager
from app.pairing import invalidate_changed, owner
from app.utils import get_app_settings_map, mask_api_key

router = APIRouter()


@router.get("/bot/config")
def get_bot_config():
    """读取机器人名称、头像、人设、全渠道接入状态（含 PushPlus / 飞书钉钉长连接 / 微信测试号）与回调地址。"""
    with db_session() as conn:
        bot_tok, ing_tok = _ensure_tokens(conn)
        settings = get_app_settings_map(conn)
        pp_row = conn.execute(
            "SELECT id, name, config_json, is_enabled, last_test_ok, confirmed_at FROM push_channels WHERE channel_type = 'pushplus' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        email_row = conn.execute(
            "SELECT id, name, config_json, is_enabled, last_test_ok, confirmed_at FROM push_channels WHERE channel_type = 'email_smtp' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        ntfy_row = conn.execute(
            "SELECT id, name, config_json, is_enabled, last_test_ok, confirmed_at FROM push_channels WHERE channel_type = 'ntfy' ORDER BY id ASC LIMIT 1"
        ).fetchone()

    tunnel_url = (tunnel_manager.get_status().get("public_url") or "").strip().rstrip("/")
    lan_ips = get_local_lan_ips() if LAN_ENABLED else []
    lan_urls = [f"http://{ip}:{SERVER_PORT}" for ip in lan_ips]
    primary_lan = lan_urls[0] if lan_urls else f"http://127.0.0.1:{SERVER_PORT}"
    base_url = tunnel_url or primary_lan

    bot_avatar = settings.get("bot_avatar", "").strip()
    if bot_avatar.startswith("/api/bot/avatar") and _find_local_avatar_file() is None:
        bot_avatar = ""

    pp_token_raw = ""
    if pp_row:
        try:
            pp_token_raw = str(json.loads(pp_row["config_json"] or "{}").get("token") or "").strip()
        except json.JSONDecodeError:
            pp_token_raw = ""

    email_cfg: dict[str, Any] = {}
    if email_row:
        try:
            email_cfg = json.loads(email_row["config_json"] or "{}")
        except json.JSONDecodeError:
            email_cfg = {}
    email_addr = str(email_cfg.get("email") or "").strip()
    email_code = str(email_cfg.get("auth_code") or "").strip()

    ntfy_cfg: dict[str, Any] = {}
    if ntfy_row:
        try:
            ntfy_cfg = json.loads(ntfy_row["config_json"] or "{}")
        except json.JSONDecodeError:
            ntfy_cfg = {}
    ntfy_topic = str(ntfy_cfg.get("topic") or "").strip()

    stream_status = stream_bot_manager.get_status()
    mp_app_id = settings.get("wechat_mp_app_id", "").strip()
    mp_app_secret = settings.get("wechat_mp_app_secret", "").strip()
    feishu_app_id = settings.get("feishu_app_id", "").strip()
    feishu_app_secret = settings.get("feishu_app_secret", "").strip()
    dingtalk_client_id = settings.get("dingtalk_client_id", "").strip()
    dingtalk_client_secret = settings.get("dingtalk_client_secret", "").strip()

    return {
        "bot_name": settings.get("bot_name", "AI 助手") or "AI 助手",
        "bot_avatar": bot_avatar,
        "bot_persona": settings.get("bot_persona", ""),
        "bot_webhook_token": bot_tok,
        "ingest_webhook_token": ing_tok,
        "pushplus": {
            "configured": bool(pp_token_raw),
            "channel_id": pp_row["id"] if pp_row else None,
            "masked_token": mask_api_key(pp_token_raw) if pp_token_raw else "",
            "is_enabled": bool(pp_row["is_enabled"]) if pp_row else False,
            "last_test_ok": bool(pp_row["last_test_ok"]) if pp_row else False,
        },
        "email_push": {
            "configured": bool(email_addr and email_code),
            "channel_id": email_row["id"] if email_row else None,
            "email": email_addr,
            "masked_auth_code": mask_api_key(email_code) if email_code else "",
            "smtp_host": str(email_cfg.get("smtp_host") or ""),
            "is_enabled": bool(email_row["is_enabled"]) if email_row else False,
            "confirmed_at": email_row["confirmed_at"] if email_row else "",
            "last_test_ok": bool(email_row["last_test_ok"]) if email_row else False,
        },
        "ntfy_push": {
            "configured": bool(ntfy_topic),
            "channel_id": ntfy_row["id"] if ntfy_row else None,
            "topic": ntfy_topic,
            "server_url": str(ntfy_cfg.get("server_url") or "https://ntfy.sh"),
            "is_enabled": bool(ntfy_row["is_enabled"]) if ntfy_row else False,
            "confirmed_at": ntfy_row["confirmed_at"] if ntfy_row else "",
            "last_test_ok": bool(ntfy_row["last_test_ok"]) if ntfy_row else False,
        },
        "feishu": {
            "app_id": feishu_app_id,
            "has_app_secret": bool(feishu_app_secret),
            "masked_app_secret": mask_api_key(feishu_app_secret) if feishu_app_secret else "",
            "enabled": settings.get("feishu_enabled", "0") == "1",
            "last_chat_id": owner("feishu"),
            "ready": bool(feishu_app_id and feishu_app_secret),
            "runtime": stream_status["feishu"],
        },
        "dingtalk": {
            "client_id": dingtalk_client_id,
            "has_client_secret": bool(dingtalk_client_secret),
            "masked_client_secret": mask_api_key(dingtalk_client_secret) if dingtalk_client_secret else "",
            "enabled": settings.get("dingtalk_enabled", "0") == "1",
            "last_staff_id": owner("dingtalk"),
            "ready": bool(dingtalk_client_id and dingtalk_client_secret),
            "runtime": stream_status["dingtalk"],
        },
        "wecom": {
            "corp_id": settings.get("wecom_corp_id", ""),
            "agent_id": settings.get("wecom_agent_id", ""),
            "has_corp_secret": bool(settings.get("wecom_corp_secret", "").strip()),
            "masked_corp_secret": mask_api_key(settings.get("wecom_corp_secret", "")),
            "token": settings.get("wecom_token", ""),
            "has_aes_key": bool(settings.get("wecom_encoding_aes_key", "").strip()),
            "masked_aes_key": mask_api_key(settings.get("wecom_encoding_aes_key", "")),
            "api_base": settings.get("wecom_api_base", "https://qyapi.weixin.qq.com"),
            "default_touser": settings.get("wecom_default_touser", "@all"),
            "ready": bool(
                settings.get("wecom_corp_id", "").strip()
                and settings.get("wecom_agent_id", "").strip()
                and settings.get("wecom_corp_secret", "").strip()
            ),
        },
        "wechat_mp": {
            "token": settings.get("wechat_mp_token", ""),
            "app_id": mp_app_id,
            "has_app_secret": bool(mp_app_secret),
            "masked_app_secret": mask_api_key(mp_app_secret) if mp_app_secret else "",
            "template_id": settings.get("wechat_mp_template_id", ""),
            "last_openid": owner("wechat_mp"),
            "async_ready": bool(mp_app_id and mp_app_secret),
        },
        "endpoints": {
            "base_url": base_url,
            "lan_urls": lan_urls,
            "bot_chat_lan_url": f"{primary_lan}/?tab=bot" if lan_urls else "",
            "bot_chat_public_url": f"{tunnel_url}/?tab=bot" if tunnel_url else "",
            "tunnel_active": bool(tunnel_url),
            "wecom_callback_url": f"{base_url}/api/bot/wecom/callback",
            "wechat_mp_callback_url": f"{base_url}/api/bot/wechat-mp/callback",
            "bot_webhook_url": f"{base_url}/api/bot/webhook",
            "ingest_webhook_url": f"{base_url}/api/webhook/ingest",
        },
    }


@router.put("/bot/config")
def update_bot_config(body: BotConfigUpdate):
    """更新机器人人设与全部平台接入配置（空白或掩码密钥字段保留原值）。"""
    with db_session() as conn:
        _ensure_tokens(conn)
        updates: dict[str, str] = {}
        plain_map = {
            "bot_name": body.bot_name,
            "bot_avatar": body.bot_avatar,
            "bot_persona": body.bot_persona,
            "wecom_corp_id": body.wecom_corp_id,
            "wecom_agent_id": body.wecom_agent_id,
            "wecom_token": body.wecom_token,
            "wecom_api_base": body.wecom_api_base,
            "wecom_default_touser": body.wecom_default_touser,
            "wechat_mp_token": body.wechat_mp_token,
            "wechat_mp_app_id": body.wechat_mp_app_id,
            "wechat_mp_template_id": body.wechat_mp_template_id,
            "feishu_app_id": body.feishu_app_id,
            "dingtalk_client_id": body.dingtalk_client_id,
        }
        for k, v in plain_map.items():
            if v is not None:
                updates[k] = v.strip()

        if body.feishu_enabled is not None:
            updates["feishu_enabled"] = "1" if body.feishu_enabled else "0"
        if body.dingtalk_enabled is not None:
            updates["dingtalk_enabled"] = "1" if body.dingtalk_enabled else "0"

        secret_map = {
            "wecom_corp_secret": body.wecom_corp_secret,
            "wecom_encoding_aes_key": body.wecom_encoding_aes_key,
            "wechat_mp_app_secret": body.wechat_mp_app_secret,
            "feishu_app_secret": body.feishu_app_secret,
            "dingtalk_client_secret": body.dingtalk_client_secret,
        }
        for k, v in secret_map.items():
            if v is not None and v.strip() and "••" not in v and "****" not in v:
                updates[k] = v.strip()

        if body.rotate_bot_token:
            updates["bot_webhook_token"] = secrets.token_hex(16)
        if body.rotate_ingest_token:
            updates["ingest_webhook_token"] = secrets.token_hex(16)

        if updates:
            invalidate_changed(conn, get_app_settings_map(conn), updates)
            _save_settings(conn, updates)

        latest = get_app_settings_map(conn)
        bot_label = latest.get("bot_name", "AI 助手") or "AI 助手"

        if body.sync_wecom_push_channel and body.sync_push_channel:
            if (
                latest.get("wecom_corp_id", "").strip()
                and latest.get("wecom_agent_id", "").strip()
                and latest.get("wecom_corp_secret", "").strip()
            ):
                _ensure_auto_push_channel(conn, "wecom_app", f"{bot_label}微信直推（企微应用）")

        if body.sync_push_channel:
            if latest.get("wechat_mp_app_id", "").strip() and latest.get("wechat_mp_app_secret", "").strip():
                _ensure_auto_push_channel(conn, "wechat_mp_app", f"{bot_label}微信测试号推送")
            if latest.get("feishu_app_id", "").strip() and latest.get("feishu_app_secret", "").strip():
                _ensure_auto_push_channel(conn, "feishu_app", f"{bot_label}飞书消息推送")
            if latest.get("dingtalk_client_id", "").strip() and latest.get("dingtalk_client_secret", "").strip():
                _ensure_auto_push_channel(conn, "dingtalk_app", f"{bot_label}钉钉消息推送")
    return get_bot_config()


@router.get("/bot/avatar")
def get_bot_avatar():
    """返回用户上传并保存在 D 盘的机器人头像图片。"""
    avatar_file = _find_local_avatar_file()
    if not avatar_file:
        raise HTTPException(status_code=404, detail="尚未上传机器人头像")
    return FileResponse(avatar_file)


@router.post("/bot/avatar")
async def upload_bot_avatar(file: UploadFile = File(...)):
    """上传机器人自定义头像图片，保存到 D 盘 data 目录并更新访问版本号。"""
    orig_name = (file.filename or "avatar.png").strip()
    ext = Path(orig_name).suffix.lower()
    if ext not in _ALLOWED_AVATAR_EXTS:
        raise HTTPException(status_code=400, detail="仅支持 PNG / JPG / WEBP / GIF 格式的图片头像")

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="上传的图片文件为空")
    if len(raw_bytes) > _MAX_AVATAR_BYTES:
        raise HTTPException(status_code=400, detail="头像图片不能超过 5 MB")

    for old_ext in _ALLOWED_AVATAR_EXTS:
        old_path = DATA_DIR / f"bot_avatar{old_ext}"
        if old_path.exists():
            try:
                old_path.unlink()
            except OSError:
                pass

    target_path = DATA_DIR / f"bot_avatar{ext}"
    target_path.write_bytes(raw_bytes)
    avatar_url = f"/api/bot/avatar?v={int(time.time())}"
    with db_session() as conn:
        _save_settings(conn, {"bot_avatar": avatar_url})
    return {"ok": True, "bot_avatar": avatar_url}


@router.delete("/bot/avatar")
def delete_bot_avatar():
    """删除本地机器人头像并恢复默认图标。"""
    for ext in _ALLOWED_AVATAR_EXTS:
        p = DATA_DIR / f"bot_avatar{ext}"
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass
    with db_session() as conn:
        _save_settings(conn, {"bot_avatar": ""})
    return {"ok": True, "bot_avatar": ""}


@router.get("/bot/messages")
def list_bot_messages(
    session_id: str = Query(default="web_default", max_length=80),
    limit: int = Query(default=60, ge=1, le=200),
):
    """获取指定会话的历史消息（按时间正序返回）。"""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM bot_messages WHERE session_id = ? ORDER BY id DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
    items = []
    for r in reversed(rows):
        d = dict(r)
        try:
            d["actions"] = json.loads(d.pop("actions_json", "[]") or "[]")
        except json.JSONDecodeError:
            d["actions"] = []
        items.append(d)
    return {"messages": items}


@router.post("/bot/chat")
async def chat_with_bot(body: BotChatBody):
    """网页端直接给 AI 助手发消息或发图提问，支持自动操作 ScholarPilot 数据库。"""
    try:
        return await handle_bot_message(
            body.session_id.strip() or "web_default",
            "web",
            body.message,
            image_base64=body.image_base64,
            image_mime=body.image_mime,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/bot/chat/stream")
async def chat_with_bot_stream(body: BotChatBody):
    """网页端 SSE 流式对话接口（打字机实时吐出思考状态、动作卡片与回复文字）。"""
    if not (body.message or "").strip() and not (body.image_base64 or "").strip():
        raise HTTPException(status_code=400, detail="消息内容和图片不能同时为空")

    return StreamingResponse(
        handle_bot_message_stream(
            body.session_id.strip() or "web_default",
            "web",
            body.message,
            image_base64=body.image_base64,
            image_mime=body.image_mime,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("/bot/messages")
def clear_bot_messages(session_id: str = Query(default="web_default", max_length=80)):
    """清空指定会话的聊天记录。"""
    with db_session() as conn:
        conn.execute("DELETE FROM bot_messages WHERE session_id = ?", (session_id,))
    return {"ok": True}
