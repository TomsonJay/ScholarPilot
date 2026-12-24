"""
ScholarPilot 外部聊天平台双向接入路由（企业微信 / 微信公众号测试号 / 飞书钉钉长连接 / 通用 Webhook / 接入向导）
"""

import asyncio
import json
import secrets
import time
from typing import Literal
from xml.sax.saxutils import escape as xml_escape

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, Response

from app.pairing import receive, owner
from app.bot_brain import handle_bot_message
from app.database import db_session, now_iso
from app.notifier import (
    send_to_channel,
    send_wecom_app_message,
    send_wechat_mp_custom_message,
    send_wechat_mp_template_message,
)
from app.routers.bot_routes.common import (
    EmailWizardBody,
    NtfyWizardBody,
    PushplusWizardBody,
    WechatMpTestBody,
    _ensure_auto_push_channel,
    _ensure_tokens,
    _save_settings,
    _serialize_channel,
)
from app.stream_bots import stream_bot_manager
from app.utils import get_app_settings_map
from app.wecom_crypto import WeComCrypto, WeComCryptoError, parse_xml_to_dict, sha1_sign

router = APIRouter()


def _load_wecom_crypto() -> tuple[WeComCrypto, dict[str, str]]:
    """从数据库读取企业微信回调配置并构造加解密器。"""
    with db_session() as conn:
        settings = get_app_settings_map(conn)
    token = settings.get("wecom_token", "").strip()
    aes_key = settings.get("wecom_encoding_aes_key", "").strip()
    corp_id = settings.get("wecom_corp_id", "").strip()
    if not (token and aes_key and corp_id):
        raise HTTPException(status_code=400, detail="企业微信 Token / EncodingAESKey / CorpID 尚未配置完整")
    try:
        crypto = WeComCrypto(token=token, encoding_aes_key=aes_key, corp_id=corp_id)
    except WeComCryptoError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return crypto, settings


@router.get("/bot/wecom/callback")
def wecom_verify_url(
    msg_signature: str = Query(...),
    timestamp: str = Query(...),
    nonce: str = Query(...),
    echostr: str = Query(...),
):
    """企业微信后台保存回调 URL 时的官方握手验证接口。"""
    crypto, _ = _load_wecom_crypto()
    try:
        plain_echo = crypto.verify_url(msg_signature, timestamp, nonce, echostr)
    except WeComCryptoError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return PlainTextResponse(plain_echo)


async def _process_wecom_and_reply(from_user: str, content: str, settings: dict[str, str]) -> None:
    """后台异步处理企业微信消息并调用应用发送接口回复到微信端（避免 5 秒超时重试）。"""
    try:
        res = await handle_bot_message(f"wecom:{from_user}", "wecom", content)
        reply_text = res.get("reply") or "收到！"
        actions = res.get("actions") or []
        if actions:
            action_lines = [f"• {a['summary']}" for a in actions if a.get("status") == "ok"]
            if action_lines:
                reply_text += "\n\n【已同步到工作台】\n" + "\n".join(action_lines)

        await send_wecom_app_message(
            corp_id=settings.get("wecom_corp_id", ""),
            agent_id=settings.get("wecom_agent_id", ""),
            corp_secret=settings.get("wecom_corp_secret", ""),
            touser=from_user,
            content=reply_text,
            api_base=settings.get("wecom_api_base", "https://qyapi.weixin.qq.com"),
        )
    except Exception as exc:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO notification_logs (dedup_key, scene, channel_id, channel_name, title, content, status, error_msg, created_at)
                VALUES ('', 'bot', NULL, '企微机器人回复', ?, ?, 'failed', ?, ?)
                """,
                (f"回复 {from_user}", content[:200], str(exc)[:300], now_iso()),
            )


@router.post("/bot/wecom/callback")
async def wecom_receive_message(
    request: Request,
    background_tasks: BackgroundTasks,
    msg_signature: str = Query(...),
    timestamp: str = Query(...),
    nonce: str = Query(...),
):
    """接收企业微信加密消息：立刻回执 success，异步调用大模型思考后主动推送回微信。"""
    crypto, settings = _load_wecom_crypto()
    xml_body = (await request.body()).decode("utf-8", errors="replace")
    try:
        msg = crypto.decrypt_xml_envelope(xml_body, msg_signature, timestamp, nonce)
    except Exception as exc:
        raise HTTPException(status_code=403, detail=f"消息解密失败：{exc}") from exc

    msg_type = msg.get("MsgType", "")
    from_user = msg.get("FromUserName", "").strip()
    if msg_type == "text" and from_user:
        content = msg.get("Content", "").strip()
        receipt = receive("wecom", from_user, not msg.get("ChatId"), content, msg.get("MsgId"))
        if receipt:
            background_tasks.add_task(send_wecom_app_message, settings["wecom_corp_id"], settings["wecom_agent_id"],
                                      settings["wecom_corp_secret"], from_user, receipt,
                                      settings.get("wecom_api_base", "https://qyapi.weixin.qq.com"))
        elif receipt == "" and content:
            background_tasks.add_task(_process_wecom_and_reply, from_user, content, settings)
    return PlainTextResponse("success")


@router.get("/bot/wechat-mp/callback")
def wechat_mp_verify(
    signature: str = Query(...),
    timestamp: str = Query(...),
    nonce: str = Query(...),
    echostr: str = Query(...),
):
    """微信公众号 / 微信测试号 SHA-1 回调签名验证。"""
    with db_session() as conn:
        token = get_app_settings_map(conn).get("wechat_mp_token", "").strip()
    if not token:
        raise HTTPException(status_code=400, detail="尚未配置微信公众号 Token")
    if sha1_sign(token, timestamp, nonce) != signature:
        raise HTTPException(status_code=403, detail="微信公众号签名校验失败")
    return PlainTextResponse(echostr)


async def _process_wechat_mp_and_reply(
    from_user: str,
    content: str,
    app_id: str,
    app_secret: str,
) -> None:
    """后台异步处理微信公众号测试号消息，完成后通过客服消息接口把完整长回复推回微信。"""
    try:
        res = await handle_bot_message(f"mp:{from_user}", "wechat_mp", content)
        reply_text = res.get("reply") or "收到！"
        actions = [a["summary"] for a in (res.get("actions") or []) if a.get("status") == "ok"]
        if actions:
            reply_text += "\n\n【已同步工作台】\n" + "\n".join(f"• {s}" for s in actions)
        await send_wechat_mp_custom_message(app_id, app_secret, from_user, reply_text)
    except Exception as exc:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO notification_logs (dedup_key, scene, channel_id, channel_name, title, content, status, error_msg, created_at)
                VALUES ('', 'bot', NULL, '微信测试号异步回复', ?, ?, 'failed', ?, ?)
                """,
                (f"回复 {from_user}", content[:200], str(exc)[:300], now_iso()),
            )


@router.post("/bot/wechat-mp/callback")
async def wechat_mp_receive_message(
    request: Request,
    background_tasks: BackgroundTasks,
    signature: str = Query(...),
    timestamp: str = Query(...),
    nonce: str = Query(...),
):
    """
    接收微信公众号 / 测试号消息（方案 3 满血版）：
    1. 自动记录关注者 OpenID，免去手动查 ID 烦恼；
    2. 若已配置 AppID + AppSecret，立刻回执 success 并异步调用客服消息推送完整答案（永不 5 秒超时）；
    3. 若尚未配置 AppSecret，保留 4.2 秒内被动回复兼容兜底。
    """
    with db_session() as conn:
        settings = get_app_settings_map(conn)
    token = settings.get("wechat_mp_token", "").strip()
    if not token or sha1_sign(token, timestamp, nonce) != signature:
        raise HTTPException(status_code=403, detail="微信公众号签名校验失败")

    xml_body = (await request.body()).decode("utf-8", errors="replace")
    msg = parse_xml_to_dict(xml_body)
    from_user = msg.get("FromUserName", "").strip()
    to_user = msg.get("ToUserName", "").strip()
    msg_type = msg.get("MsgType", "").strip()
    event_name = msg.get("Event", "").strip()
    bot_name = settings.get("bot_name", "AI 助手") or "AI 助手"

    content = msg.get("Content", "").strip()
    receipt = receive("wechat_mp", from_user, msg_type == "text", content, msg.get("MsgId"))
    if receipt is None:
        return PlainTextResponse("success")
    if receipt:
        reply_text = receipt
    else:
        app_id = settings.get("wechat_mp_app_id", "").strip()
        app_secret = settings.get("wechat_mp_app_secret", "").strip()

        if app_id and app_secret and from_user and content:
            background_tasks.add_task(_process_wechat_mp_and_reply, from_user, content, app_id, app_secret)
            return PlainTextResponse("success")

        task = asyncio.create_task(handle_bot_message(f"mp:{from_user}", "wechat_mp", content))
        try:
            res = await asyncio.wait_for(asyncio.shield(task), timeout=4.2)
            reply_text = res.get("reply") or "收到！"
            actions = [a["summary"] for a in (res.get("actions") or []) if a.get("status") == "ok"]
            if actions:
                reply_text += "\n\n【已同步工作台】\n" + "\n".join(f"• {s}" for s in actions)
        except asyncio.TimeoutError:
            reply_text = f"{bot_name}正在认真思考并帮你整理记录中～ 提示：在向导第 2 步填上 AppID 和 AppSecret 后就能彻底打破 5 秒超时限制哦！"

    resp_xml = (
        "<xml>"
        f"<ToUserName><![CDATA[{xml_escape(from_user)}]]></ToUserName>"
        f"<FromUserName><![CDATA[{xml_escape(to_user)}]]></FromUserName>"
        f"<CreateTime>{int(time.time())}</CreateTime>"
        "<MsgType><![CDATA[text]]></MsgType>"
        f"<Content><![CDATA[{xml_escape(reply_text[:2000])}]]></Content>"
        "</xml>"
    )
    return Response(content=resp_xml, media_type="application/xml")


@router.post("/bot/wizard/pushplus")
async def wizard_setup_pushplus(body: PushplusWizardBody):
    """方案 1 一键绑定 PushPlus Token，并可选立刻发一条微信测试提醒。"""
    tok = body.token.strip()
    ts = now_iso()
    with db_session() as conn:
        if body.bot_name and body.bot_name.strip():
            _save_settings(conn, {"bot_name": body.bot_name.strip()})
        bot_name = get_app_settings_map(conn).get("bot_name", "AI 助手") or "AI 助手"
        existing = conn.execute(
            "SELECT id FROM push_channels WHERE channel_type = 'pushplus' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        cfg_json = json.dumps({"token": tok}, ensure_ascii=False)
        scenes_json = json.dumps(["course", "ddl", "radar", "digest"], ensure_ascii=False)
        if existing:
            channel_id = int(existing["id"])
            conn.execute(
                "UPDATE push_channels SET config_json = ?, is_enabled = 0, confirmed_at='', last_test_ok=0, last_tested_at='', updated_at = ? WHERE id = ?",
                (cfg_json, ts, channel_id),
            )
        else:
            cur = conn.execute(
                """
                INSERT INTO push_channels (name, channel_type, config_json, scenes_json, is_enabled, created_at, updated_at)
                VALUES (?, 'pushplus', ?, ?, 0, ?, ?)
                """,
                (f"{bot_name}微信提醒（PushPlus）", cfg_json, scenes_json, ts, ts),
            )
            channel_id = int(cur.lastrowid)

    test_ok = None
    test_error = ""
    if body.test_now:
        title = "ScholarPilot 通道测试"
        content = "本次测试编号 " + secrets.token_hex(4)
        ok, err_msg = await send_to_channel("pushplus", {"token": tok}, title, content)
        test_ok = ok
        test_error = err_msg
        with db_session() as conn:
            conn.execute(
                "UPDATE push_channels SET last_tested_at = ?, last_test_ok = ?, last_error = ?, updated_at = ? WHERE id = ? AND config_json = ?",
                (now_iso(), int(ok), err_msg[:300], now_iso(), channel_id, cfg_json),
            )
            conn.execute(
                """
                INSERT INTO notification_logs (dedup_key, scene, channel_id, channel_name, title, content, status, error_msg, created_at)
                VALUES ('', 'test', ?, 'PushPlus 向导测试', ?, ?, ?, ?, ?)
                """,
                (channel_id, title, content, "sent" if ok else "failed", err_msg[:300], now_iso()),
            )

    with db_session() as conn:
        row = conn.execute("SELECT * FROM push_channels WHERE id = ?", (channel_id,)).fetchone()
    return {
        "ok": True,
        "channel": _serialize_channel(row),
        "test_ok": test_ok,
        "error": test_error or None,
    }


@router.post("/bot/wizard/email")
async def wizard_setup_email(body: EmailWizardBody):
    """方案 1（永久免费主力）：绑定 QQ/163 邮箱 SMTP，并可选立刻发送一条免费微信邮箱提醒测试。"""
    email_addr = body.email.strip()
    raw_code = body.auth_code.strip()
    smtp_host = body.smtp_host.strip()
    ts = now_iso()

    with db_session() as conn:
        if body.bot_name and body.bot_name.strip():
            _save_settings(conn, {"bot_name": body.bot_name.strip()})
        bot_name = get_app_settings_map(conn).get("bot_name", "AI 助手") or "AI 助手"

        existing = conn.execute(
            "SELECT id, config_json FROM push_channels WHERE channel_type = 'email_smtp' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        old_cfg = {}
        if existing:
            try:
                old_cfg = json.loads(existing["config_json"] or "{}")
            except json.JSONDecodeError:
                old_cfg = {}

        final_code = (
            raw_code
            if (raw_code and "••" not in raw_code and "****" not in raw_code)
            else str(old_cfg.get("auth_code") or "").strip()
        )
        if not final_code:
            raise HTTPException(status_code=400, detail="首次绑定请填写 16 位邮箱 SMTP 授权码（在邮箱设置里生成）")

        new_cfg = {"email": email_addr, "auth_code": final_code, "smtp_host": smtp_host}
        cfg_json = json.dumps(new_cfg, ensure_ascii=False)
        scenes_json = json.dumps(["course", "ddl", "radar", "digest"], ensure_ascii=False)

        if existing:
            channel_id = int(existing["id"])
            conn.execute(
                "UPDATE push_channels SET config_json = ?, is_enabled = 0, confirmed_at='', last_test_ok=0, last_tested_at='', updated_at = ? WHERE id = ?",
                (cfg_json, ts, channel_id),
            )
        else:
            cur = conn.execute(
                """
                INSERT INTO push_channels (name, channel_type, config_json, scenes_json, is_enabled, created_at, updated_at)
                VALUES (?, 'email_smtp', ?, ?, 0, ?, ?)
                """,
                (f"{bot_name}微信邮箱提醒（永久免费）", cfg_json, scenes_json, ts, ts),
            )
            channel_id = int(cur.lastrowid)

    test_ok = None
    test_error = ""
    if body.test_now:
        title = "ScholarPilot 通道测试"
        content = "本次测试编号 " + secrets.token_hex(4)
        ok, err_msg = await send_to_channel("email_smtp", new_cfg, title, content)
        test_ok = ok
        test_error = err_msg
        with db_session() as conn:
            conn.execute(
                "UPDATE push_channels SET last_tested_at = ?, last_test_ok = ?, last_error = ?, updated_at = ? WHERE id = ? AND config_json = ?",
                (now_iso(), int(ok), err_msg[:300], now_iso(), channel_id, cfg_json),
            )
            conn.execute(
                """
                INSERT INTO notification_logs (dedup_key, scene, channel_id, channel_name, title, content, status, error_msg, created_at)
                VALUES ('', 'test', ?, '免费邮箱向导测试', ?, ?, ?, ?, ?)
                """,
                (channel_id, title, content, "sent" if ok else "failed", err_msg[:300], now_iso()),
            )

    with db_session() as conn:
        row = conn.execute("SELECT * FROM push_channels WHERE id = ?", (channel_id,)).fetchone()
    return {
        "ok": True,
        "channel": _serialize_channel(row),
        "test_ok": test_ok,
        "error": test_error or None,
    }


@router.post("/bot/wizard/ntfy")
async def wizard_setup_ntfy(body: NtfyWizardBody):
    """方案 1（免注册免实名备选）：绑定 ntfy 手机推送频道，并可选立刻发一条测试弹窗。"""
    topic = body.topic.strip()
    server_url = (body.server_url or "https://ntfy.sh").strip().rstrip("/")
    ts = now_iso()

    with db_session() as conn:
        bot_name = get_app_settings_map(conn).get("bot_name", "AI 助手") or "AI 助手"
        existing = conn.execute(
            "SELECT id FROM push_channels WHERE channel_type = 'ntfy' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        new_cfg = {"topic": topic, "server_url": server_url}
        cfg_json = json.dumps(new_cfg, ensure_ascii=False)
        scenes_json = json.dumps(["course", "ddl", "radar", "digest"], ensure_ascii=False)
        if existing:
            channel_id = int(existing["id"])
            conn.execute(
                "UPDATE push_channels SET config_json = ?, is_enabled = 0, confirmed_at='', last_test_ok=0, last_tested_at='', updated_at = ? WHERE id = ?",
                (cfg_json, ts, channel_id),
            )
        else:
            cur = conn.execute(
                """
                INSERT INTO push_channels (name, channel_type, config_json, scenes_json, is_enabled, created_at, updated_at)
                VALUES (?, 'ntfy', ?, ?, 0, ?, ?)
                """,
                (f"{bot_name}手机弹窗（ntfy 免费）", cfg_json, scenes_json, ts, ts),
            )
            channel_id = int(cur.lastrowid)

    test_ok = None
    test_error = ""
    if body.test_now:
        title = "ScholarPilot 通道测试"
        content = "本次测试编号 " + secrets.token_hex(4)
        ok, err_msg = await send_to_channel("ntfy", new_cfg, title, content)
        test_ok = ok
        test_error = err_msg
        with db_session() as conn:
            conn.execute(
                "UPDATE push_channels SET last_tested_at = ?, last_test_ok = ?, last_error = ?, updated_at = ? WHERE id = ? AND config_json = ?",
                (now_iso(), int(ok), err_msg[:300], now_iso(), channel_id, cfg_json),
            )
            conn.execute(
                """
                INSERT INTO notification_logs (dedup_key, scene, channel_id, channel_name, title, content, status, error_msg, created_at)
                VALUES ('', 'test', ?, 'ntfy 向导测试', ?, ?, ?, ?, ?)
                """,
                (channel_id, title, content, "sent" if ok else "failed", err_msg[:300], now_iso()),
            )

    with db_session() as conn:
        row = conn.execute("SELECT * FROM push_channels WHERE id = ?", (channel_id,)).fetchone()
    return {
        "ok": True,
        "channel": _serialize_channel(row),
        "test_ok": test_ok,
        "error": test_error or None,
    }


@router.get("/bot/stream/status")
def get_stream_bot_status():
    """查询飞书与钉钉长连接实时运行状态。"""
    return stream_bot_manager.get_status()


@router.post("/bot/stream/{platform}/start")
async def start_stream_bot(platform: Literal["feishu", "dingtalk"]):
    """一键拨通飞书或钉钉长连接，并记住开机自启偏好。"""
    with db_session() as conn:
        settings = get_app_settings_map(conn)

    if platform == "feishu":
        aid = settings.get("feishu_app_id", "").strip()
        sec = settings.get("feishu_app_secret", "").strip()
        if not (aid and sec):
            raise HTTPException(status_code=400, detail="请先在向导第 2 步填写并保存飞书 App ID 和 App Secret")
        with db_session() as conn:
            _save_settings(conn, {"feishu_enabled": "1"})
            _ensure_auto_push_channel(conn, "feishu_app", f"{settings.get('bot_name', 'AI 助手') or 'AI 助手'}飞书消息推送")
        status = await stream_bot_manager.start_feishu(aid, sec)
        return {"ok": status["status"] == "running", "runtime": status}

    cid = settings.get("dingtalk_client_id", "").strip()
    sec = settings.get("dingtalk_client_secret", "").strip()
    if not (cid and sec):
        raise HTTPException(status_code=400, detail="请先在向导第 2 步填写并保存钉钉 Client ID 和 Client Secret")
    with db_session() as conn:
        _save_settings(conn, {"dingtalk_enabled": "1"})
        _ensure_auto_push_channel(conn, "dingtalk_app", f"{settings.get('bot_name', 'AI 助手') or 'AI 助手'}钉钉消息推送")
    status = await stream_bot_manager.start_dingtalk(cid, sec)
    return {"ok": status["status"] == "running", "runtime": status}


@router.post("/bot/stream/{platform}/stop")
async def stop_stream_bot(platform: Literal["feishu", "dingtalk"]):
    """断开飞书或钉钉长连接并关闭开机自启。"""
    with db_session() as conn:
        _save_settings(conn, {f"{platform}_enabled": "0"})
    if platform == "feishu":
        status = await stream_bot_manager.stop_feishu()
    else:
        status = await stream_bot_manager.stop_dingtalk()
    return {"ok": True, "runtime": status}


@router.post("/bot/wizard/wechat-mp/test")
async def wizard_test_wechat_mp(body: WechatMpTestBody):
    """方案 3 一键测试微信测试号异步客服消息或模板消息推送。"""
    with db_session() as conn:
        settings = get_app_settings_map(conn)
    app_id = settings.get("wechat_mp_app_id", "").strip()
    app_secret = settings.get("wechat_mp_app_secret", "").strip()
    openid = owner("wechat_mp")
    template_id = settings.get("wechat_mp_template_id", "").strip()
    bot_name = settings.get("bot_name", "AI 助手") or "AI 助手"

    if not (app_id and app_secret):
        raise HTTPException(status_code=400, detail="请先填好测试号 AppID 和 AppSecret 并点保存")
    if not openid:
        raise HTTPException(status_code=400, detail="还没捕获到你的微信号！请先用微信关注测试号并给它发一句「你好」。")

    title = "ScholarPilot 通道测试"
    content = "本次测试编号 " + secrets.token_hex(4)
    try:
        if body.prefer_template and template_id:
            await send_wechat_mp_template_message(app_id, app_secret, openid, template_id, title, content)
        else:
            await send_wechat_mp_custom_message(app_id, app_secret, openid, f"{title}\n\n{content}")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "openid": openid}


@router.post("/bot/webhook")
async def generic_bot_webhook(
    request: Request,
    token: str = Query(default=""),
    x_bot_token: str | None = Header(default=None),
):
    """通用双向机器人 JSON 接口（可供个人微信第三方桥接或手机快捷指令调用）。"""
    with db_session() as conn:
        bot_tok, _ = _ensure_tokens(conn)

    supplied = (x_bot_token or token or "").strip()
    if not supplied or not secrets.compare_digest(supplied, bot_tok):
        raise HTTPException(status_code=401, detail="机器人 Webhook Token 无效")

    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="请发送合法 JSON 请求体") from exc

    msg_text = str(body.get("message") or body.get("text") or "").strip()
    user_id = str(body.get("user_id") or "default").strip()[:60]
    if not msg_text:
        raise HTTPException(status_code=400, detail="message 不能为空")

    receipt = receive("webhook", user_id, body.get("private") is True, msg_text, str(body.get("event_id") or ""))
    if receipt is None:
        raise HTTPException(403, "要求已配对私聊和唯一事件编号")
    if receipt:
        return {"reply": receipt}
    return await handle_bot_message(f"webhook:{user_id}", "webhook", msg_text)
