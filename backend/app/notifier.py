"""
ScholarPilot 阶段 3 全渠道主动推送与早晚报生成引擎
核心能力：
1. 统一支持 10 类推送通道：企业微信自建应用（微信直聊/推送）、企微群机器人、钉钉、飞书、
   PushPlus、Server酱、ntfy、Bark、自定义 Webhook、Windows 桌面弹窗。
2. 勿扰时段检查（正确处理跨午夜如 23:00-07:30）与发送流水防重复幂等（dedup_key）。
3. 每日 AI 副驾驶早报 / 晚报内容聚合（今日课表、临近 DDL、到期闪卡、雷达动态、专注战绩）。
"""

import asyncio
import base64
from datetime import date, datetime, timedelta
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr
import hashlib
import hmac
import json
import smtplib
import sqlite3
import ssl
import time
from typing import Any, Literal
from urllib.parse import quote_plus

import httpx

from app.database import db_session, now_iso
from app.llm_client import call_llm, has_active_profile, select_active_profile
from app.utils import (
    WEEKDAY_CN,
    calc_current_week,
    course_matches_week,
    enrich_event_row,
    get_app_settings_map,
)

# 内存缓存企业微信 access_token：{(corp_id, secret): (token, expire_ts)}
_WECOM_TOKEN_CACHE: dict[tuple[str, str], tuple[str, float]] = {}
# 内存缓存微信公众号测试号 access_token：{(app_id, app_secret): (token, expire_ts)}
_WECHAT_MP_TOKEN_CACHE: dict[tuple[str, str], tuple[str, float]] = {}


async def _get_wechat_mp_access_token(app_id: str, app_secret: str) -> str:
    """获取并缓存微信公众号 / 测试号全局 access_token。"""
    aid = app_id.strip()
    sec = app_secret.strip()
    if not (aid and sec):
        raise RuntimeError("请先填写微信公众号 / 测试号的 AppID 和 AppSecret")

    now_ts = time.time()
    cached = _WECHAT_MP_TOKEN_CACHE.get((aid, sec))
    if cached and cached[1] > now_ts:
        return cached[0]

    async with httpx.AsyncClient(timeout=12.0, trust_env=True) as client:
        resp = await client.get(
            "https://api.weixin.qq.com/cgi-bin/token",
            params={"grant_type": "client_credential", "appid": aid, "secret": sec},
        )
        data = resp.json()
    if "access_token" not in data:
        raise RuntimeError(f"获取微信测试号令牌失败（errcode={data.get('errcode')}）：{data.get('errmsg') or data}")

    token = str(data["access_token"])
    expires_in = int(data.get("expires_in") or 7200)
    _WECHAT_MP_TOKEN_CACHE[(aid, sec)] = (token, now_ts + max(60, expires_in - 200))
    return token


async def send_wechat_mp_custom_message(app_id: str, app_secret: str, openid: str, content: str) -> None:
    """
    通过微信客服消息接口异步向用户回复完整文本（彻底打破 5 秒被动回复超时限制，超长自动分段发送）。
    """
    uid = openid.strip()
    if not uid:
        raise RuntimeError("尚未绑定微信用户！请用手机微信关注测试号后，先给测试号发一句「你好」。")

    token = await _get_wechat_mp_access_token(app_id, app_secret)
    text = (content or "").strip() or "收到！"
    # 微信客服文本单条上限约 2048 字节（中文约 600 字），按 550 字安全切片连续投递
    chunks = [text[i : i + 550] for i in range(0, len(text), 550)]
    async with httpx.AsyncClient(timeout=15.0, trust_env=True) as client:
        for chunk in chunks[:5]:
            resp = await client.post(
                "https://api.weixin.qq.com/cgi-bin/message/custom/send",
                params={"access_token": token},
                json={"touser": uid, "msgtype": "text", "text": {"content": chunk}},
            )
            data = resp.json()
            if data.get("errcode", -1) != 0:
                if data.get("errcode") in (40001, 42001):
                    _WECHAT_MP_TOKEN_CACHE.pop((app_id.strip(), app_secret.strip()), None)
                raise RuntimeError(f"微信客服消息发送失败（errcode={data.get('errcode')}）：{data.get('errmsg')}")


async def send_wechat_mp_template_message(
    app_id: str,
    app_secret: str,
    openid: str,
    template_id: str,
    title: str,
    content: str,
    link_url: str = "",
) -> None:
    """通过微信公众号测试号模板消息主动推送早晚报、课前与 DDL 提醒（不受 48 小时互动限制）。"""
    uid = openid.strip()
    tpl = template_id.strip()
    if not uid:
        raise RuntimeError("尚未捕获你的微信 OpenID，请先关注测试号并给它发一句任意文字。")
    if not tpl:
        raise RuntimeError("尚未配置测试号模板 ID。")

    token = await _get_wechat_mp_access_token(app_id, app_secret)
    payload: dict[str, Any] = {
        "touser": uid,
        "template_id": tpl,
        "data": {
            "title": {"value": title[:100]},
            "content": {"value": content[:1000]},
            "first": {"value": title[:100]},
            "keyword1": {"value": content[:300]},
            "remark": {"value": "点击查看 ScholarPilot 完整工作台" if link_url else "来自 ScholarPilot 学业副驾驶"},
        },
    }
    if link_url:
        payload["url"] = link_url

    async with httpx.AsyncClient(timeout=15.0, trust_env=True) as client:
        resp = await client.post(
            "https://api.weixin.qq.com/cgi-bin/message/template/send",
            params={"access_token": token},
            json=payload,
        )
        data = resp.json()
    if data.get("errcode", -1) != 0:
        raise RuntimeError(f"微信模板消息推送失败（errcode={data.get('errcode')}）：{data.get('errmsg')}")


def is_in_dnd(settings: dict[str, str], now_dt: datetime | None = None) -> bool:
    """判断当前时刻是否处于用户设定的勿扰时段（支持跨午夜区间，例如 23:00 ~ 07:30）。"""
    if settings.get("dnd_enabled", "1") != "1":
        return False
    start_str = (settings.get("dnd_start") or "23:00").strip()
    end_str = (settings.get("dnd_end") or "07:30").strip()
    now_hhmm = (now_dt or datetime.now()).strftime("%H:%M")

    if start_str == end_str:
        return False
    if start_str < end_str:
        return start_str <= now_hhmm < end_str
    # 跨午夜：大于等于开始时间 或 小于结束时间均算勿扰
    return now_hhmm >= start_str or now_hhmm < end_str


async def _get_wecom_access_token(corp_id: str, corp_secret: str, api_base: str = "https://qyapi.weixin.qq.com") -> str:
    """获取并缓存企业微信应用 access_token（官方有效期 7200 秒，本地提前 200 秒刷新）。"""
    cache_key = (corp_id.strip(), corp_secret.strip(), api_base.strip().rstrip("/"))
    now_ts = time.time()
    cached = _WECOM_TOKEN_CACHE.get((cache_key[0], cache_key[1]))
    if cached and cached[1] > now_ts:
        return cached[0]

    base = cache_key[2] or "https://qyapi.weixin.qq.com"
    url = f"{base}/cgi-bin/gettoken"
    async with httpx.AsyncClient(timeout=12.0, trust_env=True) as client:
        resp = await client.get(url, params={"corpid": cache_key[0], "corpsecret": cache_key[1]})
        data = resp.json()
    if data.get("errcode", -1) != 0:
        raise RuntimeError(f"获取企微 Token 失败：{data.get('errmsg') or data}")

    token = str(data["access_token"])
    expires_in = int(data.get("expires_in") or 7200)
    _WECOM_TOKEN_CACHE[(cache_key[0], cache_key[1])] = (token, now_ts + max(60, expires_in - 200))
    return token


async def send_wecom_app_message(
    corp_id: str,
    agent_id: str,
    corp_secret: str,
    touser: str,
    content: str,
    api_base: str = "https://qyapi.weixin.qq.com",
) -> None:
    """通过企业微信应用消息 API 主动向微信用户发送文本消息（微信插件内直接可见）。"""
    if not (corp_id.strip() and agent_id.strip() and corp_secret.strip()):
        raise RuntimeError("企业微信 CorpID / AgentID / Secret 未配置完整。")

    token = await _get_wecom_access_token(corp_id, corp_secret, api_base)
    base = (api_base or "https://qyapi.weixin.qq.com").strip().rstrip("/")
    url = f"{base}/cgi-bin/message/send"
    payload = {
        "touser": (touser or "@all").strip(),
        "msgtype": "text",
        "agentid": int(agent_id.strip()),
        "text": {"content": content[:2048]},
        "safe": 0,
    }
    async with httpx.AsyncClient(timeout=12.0, trust_env=True) as client:
        resp = await client.post(url, params={"access_token": token}, json=payload)
        data = resp.json()

    # 若 token 意外失效，清缓存后报错让外层或下次自动刷新
    if data.get("errcode", -1) != 0:
        _WECOM_TOKEN_CACHE.pop((corp_id.strip(), corp_secret.strip()), None)
        errcode = data.get("errcode")
        if errcode == 60020:
            raise RuntimeError(
                "企微发送被官方 IP 白名单拦截（errcode=60020）：你家电脑动态 IP 不在可信列表。"
                "不想折腾反代服务器的话，建议切去【方案 1 PushPlus】或【方案 2 飞书/钉钉长连接】！"
            )
        raise RuntimeError(f"企微发送消息失败（errcode={errcode}）：{data.get('errmsg')}")


def _resolve_smtp_host_port(email_addr: str, custom_host: str = "") -> tuple[str, int]:
    """根据邮箱后缀自动推导免费邮箱 SMTP 服务器与 SSL 端口（支持自定义覆盖）。"""
    host = custom_host.strip()
    if host:
        if ":" in host:
            h, p = host.rsplit(":", 1)
            return h.strip(), int(p.strip() or 465)
        return host, 465

    domain = email_addr.strip().split("@")[-1].lower() if "@" in email_addr else ""
    mapping = {
        "qq.com": ("smtp.qq.com", 465),
        "foxmail.com": ("smtp.qq.com", 465),
        "163.com": ("smtp.163.com", 465),
        "126.com": ("smtp.126.com", 465),
        "yeah.net": ("smtp.yeah.net", 465),
        "gmail.com": ("smtp.gmail.com", 465),
    }
    return mapping.get(domain, (f"smtp.{domain}" if domain else "smtp.qq.com", 465))


def _send_email_smtp_sync(
    email_addr: str,
    auth_code: str,
    title: str,
    content: str,
    link_url: str = "",
    smtp_host: str = "",
) -> tuple[bool, str]:
    """使用 Python 标准库 smtplib 通过 SSL 加密通道给自己发一封纯文本提醒邮件（触发微信 QQ 邮箱提醒）。"""
    addr = email_addr.strip()
    pwd = auth_code.strip()
    if not addr or "@" not in addr:
        return False, "请填写正确的邮箱地址（例如 123456@qq.com）"
    if not pwd:
        return False, "请填写邮箱 16 位 SMTP 授权码（注意：不是 QQ 登录密码！）"

    host, port = _resolve_smtp_host_port(addr, smtp_host)
    body_text = content.strip()
    if link_url:
        body_text += f"\n\n直达工作台链接：{link_url}"

    msg = MIMEText(body_text, "plain", "utf-8")
    msg["From"] = formataddr(("ScholarPilot 学业助手", addr))
    msg["To"] = addr
    msg["Subject"] = str(Header(title[:100], "utf-8"))

    try:
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(host, port, timeout=15, context=ctx) as server:
            server.login(addr, pwd)
            server.sendmail(addr, [addr], msg.as_string())
        return True, ""
    except smtplib.SMTPAuthenticationError as exc:
        return (
            False,
            "邮箱认证失败（535）！九成是因为填成了 QQ 登录密码，或还没在 QQ 邮箱「设置 → 账号」开启 POP3/SMTP 服务。请重新生成 16 位授权码填进来！"
            + f"（原始信息：{exc.smtp_code}）",
        )
    except Exception as exc:
        return False, f"邮箱发送失败（{host}:{port}）：{str(exc)[:180]}"


async def _send_email_smtp(
    email_addr: str,
    auth_code: str,
    title: str,
    content: str,
    link_url: str = "",
    smtp_host: str = "",
) -> tuple[bool, str]:
    """异步包装阻塞的 SMTP 发信调用，避免阻塞 FastAPI 主事件循环。"""
    return await asyncio.to_thread(_send_email_smtp_sync, email_addr, auth_code, title, content, link_url, smtp_host)


async def _send_windows_toast(title: str, content: str) -> tuple[bool, str]:
    """在本地 Windows 桌面弹出右下角系统通知（无需浏览器开着也能看到）。"""
    safe_title = title.replace("'", "''").replace("\n", " ")[:100]
    safe_body = content.replace("'", "''").replace("\n", " ")[:220]
    ps_script = f"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml('<toast><visual><binding template="ToastText02"><text id="1">{safe_title}</text><text id="2">{safe_body}</text></binding></visual></toast>')
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('ScholarPilot').Show($toast)
"""
    try:
        proc = await asyncio.create_subprocess_exec(
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-WindowStyle",
            "Hidden",
            "-Command",
            ps_script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=6)
        if proc.returncode != 0:
            err = stderr_b.decode("utf-8", errors="replace").strip()[:200]
            return False, f"桌面弹窗触发失败：{err or 'PowerShell 返回非零状态'}"
        return True, ""
    except Exception as exc:
        return False, f"桌面弹窗异常：{exc}"


async def send_to_channel(
    channel_type: str,
    config: dict[str, Any],
    title: str,
    content: str,
    link_url: str = "",
) -> tuple[bool, str]:
    """按通道类型把通知投递到对应平台，返回 (是否成功, 错误说明)。"""
    full_text = f"{title}\n\n{content}".strip()
    if link_url:
        full_text += f"\n\n相关链接：{link_url}"

    try:
        if channel_type == "windows_toast":
            return await _send_windows_toast(title, content)

        if channel_type == "email_smtp":
            return await _send_email_smtp(
                email_addr=str(config.get("email") or ""),
                auth_code=str(config.get("auth_code") or ""),
                title=title,
                content=content,
                link_url=link_url,
                smtp_host=str(config.get("smtp_host") or ""),
            )

        if channel_type == "wecom_app":
            # 若通道自身未单独填，自动回退读取设置里的全局企业微信应用参数
            with db_session() as conn:
                settings = get_app_settings_map(conn)
            corp_id = config.get("corp_id") or settings.get("wecom_corp_id", "")
            agent_id = config.get("agent_id") or settings.get("wecom_agent_id", "")
            secret = config.get("corp_secret") or settings.get("wecom_corp_secret", "")
            touser = config.get("touser") or settings.get("wecom_default_touser", "@all")
            api_base = config.get("api_base") or settings.get("wecom_api_base", "https://qyapi.weixin.qq.com")
            await send_wecom_app_message(corp_id, agent_id, secret, touser, full_text, api_base)
            return True, ""

        if channel_type == "wechat_mp_app":
            # 方案 3：微信测试号主动推送（填了模板 ID 走模板消息，否则走客服消息接口）
            with db_session() as conn:
                settings = get_app_settings_map(conn)
            app_id = (config.get("app_id") or settings.get("wechat_mp_app_id", "")).strip()
            app_secret = (config.get("app_secret") or settings.get("wechat_mp_app_secret", "")).strip()
            openid = (config.get("openid") or settings.get("wechat_mp_last_openid", "")).strip()
            template_id = (config.get("template_id") or settings.get("wechat_mp_template_id", "")).strip()
            if template_id:
                await send_wechat_mp_template_message(app_id, app_secret, openid, template_id, title, content, link_url)
            else:
                await send_wechat_mp_custom_message(app_id, app_secret, openid, full_text)
            return True, ""

        if channel_type == "feishu_app":
            # 方案 2：飞书自建应用主动推送到最近对话的会话
            from app.stream_bots import send_feishu_app_message

            with db_session() as conn:
                settings = get_app_settings_map(conn)
            app_id = (config.get("app_id") or settings.get("feishu_app_id", "")).strip()
            app_secret = (config.get("app_secret") or settings.get("feishu_app_secret", "")).strip()
            chat_id = (config.get("receive_id") or settings.get("feishu_last_chat_id", "")).strip()
            open_id = settings.get("feishu_last_open_id", "").strip()
            target_id = chat_id or open_id
            id_type = "chat_id" if chat_id else "open_id"
            await send_feishu_app_message(app_id, app_secret, target_id, full_text, receive_id_type=id_type)
            return True, ""

        if channel_type == "dingtalk_app":
            # 方案 2：钉钉自建应用主动推送到最近对话的个人单聊
            from app.stream_bots import send_dingtalk_app_message

            with db_session() as conn:
                settings = get_app_settings_map(conn)
            client_id = (config.get("client_id") or settings.get("dingtalk_client_id", "")).strip()
            client_secret = (config.get("client_secret") or settings.get("dingtalk_client_secret", "")).strip()
            staff_id = (config.get("staff_id") or settings.get("dingtalk_last_staff_id", "")).strip()
            robot_code = (config.get("robot_code") or settings.get("dingtalk_last_robot_code", "") or client_id).strip()
            await send_dingtalk_app_message(client_id, client_secret, staff_id, robot_code, full_text)
            return True, ""

        async with httpx.AsyncClient(timeout=15.0, trust_env=True) as client:
            if channel_type == "wecom_webhook":
                webhook = (config.get("webhook_url") or "").strip()
                if not webhook:
                    return False, "缺少企业微信群机器人 Webhook 地址"
                md = f"### {title}\n{content}" + (f"\n[点击查看详情]({link_url})" if link_url else "")
                resp = await client.post(webhook, json={"msgtype": "markdown", "markdown": {"content": md[:4096]}})
                data = resp.json()
                if data.get("errcode", -1) != 0:
                    return False, str(data.get("errmsg") or data)
                return True, ""

            if channel_type == "dingtalk":
                webhook = (config.get("webhook_url") or "").strip()
                if not webhook:
                    return False, "缺少钉钉群机器人 Webhook 地址"
                secret = (config.get("secret") or "").strip()
                target_url = webhook
                if secret:
                    ts_ms = str(round(time.time() * 1000))
                    sign_str = f"{ts_ms}\n{secret}".encode("utf-8")
                    hmac_code = hmac.new(secret.encode("utf-8"), sign_str, digestmod=hashlib.sha256).digest()
                    sign = quote_plus(base64.b64encode(hmac_code))
                    sep = "&" if "?" in webhook else "?"
                    target_url = f"{webhook}{sep}timestamp={ts_ms}&sign={sign}"
                md = f"### {title}\n\n{content}" + (f"\n\n[打开链接]({link_url})" if link_url else "")
                resp = await client.post(
                    target_url,
                    json={"msgtype": "markdown", "markdown": {"title": title[:60], "text": md[:4000]}},
                )
                data = resp.json()
                if data.get("errcode", -1) != 0:
                    return False, str(data.get("errmsg") or data)
                return True, ""

            if channel_type == "feishu":
                webhook = (config.get("webhook_url") or "").strip()
                if not webhook:
                    return False, "缺少飞书群机器人 Webhook 地址"
                payload: dict[str, Any] = {
                    "msg_type": "text",
                    "content": {"text": full_text[:4000]},
                }
                secret = (config.get("secret") or "").strip()
                if secret:
                    ts_sec = str(int(time.time()))
                    string_to_sign = f"{ts_sec}\n{secret}".encode("utf-8")
                    hmac_code = hmac.new(string_to_sign, b"", digestmod=hashlib.sha256).digest()
                    payload["timestamp"] = ts_sec
                    payload["sign"] = base64.b64encode(hmac_code).decode("utf-8")
                resp = await client.post(webhook, json=payload)
                data = resp.json()
                if data.get("code", data.get("StatusCode", -1)) != 0:
                    return False, str(data.get("msg") or data)
                return True, ""

            if channel_type == "pushplus":
                token = (config.get("token") or "").strip()
                if not token:
                    return False, "缺少 PushPlus Token"
                resp = await client.post(
                    "https://www.pushplus.plus/send",
                    json={"token": token, "title": title[:80], "content": full_text.replace("\n", "<br/>"), "template": "html"},
                )
                data = resp.json()
                if data.get("code") != 200:
                    return False, str(data.get("msg") or data)
                return True, ""

            if channel_type == "serverchan":
                sendkey = (config.get("sendkey") or "").strip()
                if not sendkey:
                    return False, "缺少 Server酱 SendKey"
                resp = await client.post(
                    f"https://sctapi.ftqq.com/{sendkey}.send",
                    data={"title": title[:60], "desp": content + (f"\n\n[查看详情]({link_url})" if link_url else "")},
                )
                data = resp.json()
                if data.get("code") != 0:
                    return False, str(data.get("message") or data)
                return True, ""

            if channel_type == "ntfy":
                topic = (config.get("topic") or "").strip()
                server_url = (config.get("server_url") or "https://ntfy.sh").strip().rstrip("/")
                if not topic:
                    return False, "缺少 ntfy Topic 频道名"
                headers = {"Title": title.encode("utf-8"), "Priority": "default"}
                if link_url:
                    headers["Click"] = link_url
                resp = await client.post(f"{server_url}/{topic}", content=content.encode("utf-8"), headers=headers)
                if resp.status_code >= 400:
                    return False, f"ntfy HTTP {resp.status_code}: {resp.text[:150]}"
                return True, ""

            if channel_type == "bark":
                device_key = (config.get("device_key") or "").strip()
                server_url = (config.get("server_url") or "https://api.day.app").strip().rstrip("/")
                if not device_key:
                    return False, "缺少 Bark Device Key"
                payload_bark: dict[str, Any] = {"title": title[:80], "body": content[:1500]}
                if link_url:
                    payload_bark["url"] = link_url
                resp = await client.post(f"{server_url}/{device_key}", json=payload_bark)
                if resp.status_code >= 400:
                    return False, f"Bark HTTP {resp.status_code}: {resp.text[:150]}"
                return True, ""

            if channel_type == "custom_webhook":
                webhook = (config.get("webhook_url") or "").strip()
                if not webhook:
                    return False, "缺少自定义 Webhook URL"
                headers = {"Content-Type": "application/json"}
                auth_header = (config.get("auth_header") or "").strip()
                if auth_header:
                    headers["Authorization"] = auth_header
                resp = await client.post(
                    webhook,
                    headers=headers,
                    json={
                        "source": "ScholarPilot",
                        "title": title,
                        "content": content,
                        "link_url": link_url,
                        "timestamp": now_iso(),
                    },
                )
                if resp.status_code >= 400:
                    return False, f"HTTP {resp.status_code}: {resp.text[:150]}"
                return True, ""

        return False, f"暂不支持的推送通道类型：{channel_type}"
    except Exception as exc:
        return False, str(exc)[:240]


async def dispatch_notification(
    scene: str,
    title: str,
    content: str,
    dedup_key: str = "",
    link_url: str = "",
    bypass_dnd: bool = False,
) -> dict[str, Any]:
    """
    统一主动推送入口：
    1. 校验 dedup_key 是否已经成功发过（防止同一节课/同一条公告反复打扰）；
    2. 校验勿扰时段（手动测试或紧急触发可传 bypass_dnd=True）；
    3. 并发投递所有订阅了该场景的启用通道，并写 notification_logs 流水表。
    """
    ts = now_iso()
    with db_session() as conn:
        if dedup_key:
            exists = conn.execute(
                "SELECT 1 FROM notification_logs WHERE dedup_key = ? AND status = 'sent' LIMIT 1",
                (dedup_key,),
            ).fetchone()
            if exists:
                return {"skipped": True, "reason": "duplicate", "sent_count": 0}

        settings = get_app_settings_map(conn)
        if not bypass_dnd and is_in_dnd(settings):
            conn.execute(
                """
                INSERT INTO notification_logs (dedup_key, scene, channel_id, channel_name, title, content, status, error_msg, created_at)
                VALUES (?, ?, NULL, '勿扰模式', ?, ?, 'skipped_dnd', '当前处于夜间勿扰时段，已静默跳过', ?)
                """,
                (dedup_key, scene, title[:140], content[:1000], ts),
            )
            return {"skipped": True, "reason": "dnd", "sent_count": 0}

        rows = conn.execute("SELECT * FROM push_channels WHERE is_enabled = 1 ORDER BY id ASC").fetchall()

    targets: list[dict[str, Any]] = []
    for r in rows:
        ch = dict(r)
        try:
            scenes = json.loads(ch.get("scenes_json") or "[]")
        except json.JSONDecodeError:
            scenes = []
        if scene == "test" or scene in scenes:
            try:
                cfg = json.loads(ch.get("config_json") or "{}")
            except json.JSONDecodeError:
                cfg = {}
            targets.append({"id": ch["id"], "name": ch["name"], "channel_type": ch["channel_type"], "config": cfg})

    if not targets:
        return {"skipped": False, "sent_count": 0, "failed_count": 0, "reason": "no_channels"}

    sent_count = 0
    failed_count = 0
    for ch in targets:
        ok, err_msg = await send_to_channel(ch["channel_type"], ch["config"], title, content, link_url=link_url)
        if ok:
            sent_count += 1
        else:
            failed_count += 1

        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO notification_logs (dedup_key, scene, channel_id, channel_name, title, content, status, error_msg, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dedup_key,
                    scene,
                    ch["id"],
                    ch["name"],
                    title[:140],
                    content[:1000],
                    "sent" if ok else "failed",
                    err_msg[:300],
                    now_iso(),
                ),
            )

    return {"skipped": False, "sent_count": sent_count, "failed_count": failed_count}


async def build_daily_digest(conn: sqlite3.Connection, mode: Literal["morning", "evening"]) -> tuple[str, str]:
    """生成每日学业早报或晚报的正文内容，若已配大模型则顺手附上一句机器人暖心短评。"""
    settings = get_app_settings_map(conn)
    bot_name = settings.get("bot_name", "AI 助手") or "AI 助手"
    semester_start = settings.get("semester_start_date", "")

    today = date.today()
    target_day = today if mode == "morning" else today + timedelta(days=1)
    target_weekday = target_day.weekday() + 1
    target_weekday_cn = WEEKDAY_CN[target_day.weekday()]
    target_week = calc_current_week(semester_start, target_day)

    # 1. 查询今日（早报）或明日（晚报）课程
    c_rows = conn.execute(
        "SELECT * FROM courses WHERE day_of_week = ? ORDER BY start_time ASC, id ASC",
        (target_weekday,),
    ).fetchall()
    courses = [dict(r) for r in c_rows if course_matches_week(dict(r), target_week)]

    # 2. 查询未完成重大事件 DDL（7 天内）
    ev_rows = conn.execute(
        "SELECT * FROM events WHERE status = 'todo' ORDER BY event_date ASC, id DESC"
    ).fetchall()
    urgent_events = [enrich_event_row(r) for r in ev_rows if enrich_event_row(r)["days_left"] <= 7]

    # 3. 查询闪卡与今日打卡数据
    due_cards = conn.execute(
        "SELECT COUNT(*) FROM flashcards WHERE due_date <= ?", (today.isoformat(),)
    ).fetchone()[0]
    today_act = conn.execute(
        "SELECT * FROM daily_activity WHERE activity_date = ?", (today.isoformat(),)
    ).fetchone()

    if mode == "morning":
        title = f"☀️ {bot_name}早报 · {today.isoformat()} {target_weekday_cn}（第 {target_week} 周）"
        sections: list[str] = []
        if courses:
            c_lines = [f"• {c['start_time']}-{c['end_time']} 《{c['name']}》@{c['location'] or '待定'}" for c in courses]
            sections.append("📚 今日课程：\n" + "\n".join(c_lines))
        else:
            sections.append("📚 今日课程：今天没排课，适合自主推进项目或复习！")

        if urgent_events:
            e_lines = [
                f"• [{('今天到期' if e['days_left']==0 else ('已逾期' if e['days_left']<0 else f'剩{e['days_left']}天'))}] {e['title']}"
                for e in urgent_events[:5]
            ]
            sections.append("⏰ 7 天内截止提醒：\n" + "\n".join(e_lines))

        sections.append(f"🃏 今日待复习记忆闪卡：{due_cards} 张")

        # 附带昨晚到今早新捕获的雷达情报
        since_str = (datetime.now() - timedelta(hours=18)).strftime("%Y-%m-%d %H:%M:%S")
        r_rows = conn.execute(
            """
            SELECT ri.title, rs.name AS source_name
            FROM radar_items ri
            JOIN radar_sources rs ON ri.source_id = rs.id
            WHERE ri.created_at >= ?
            ORDER BY ri.id DESC LIMIT 4
            """,
            (since_str,),
        ).fetchall()
        if r_rows:
            r_lines = [f"• [{r['source_name']}] {r['title']}" for r in r_rows]
            sections.append("🛰️ 雷达新动态：\n" + "\n".join(r_lines))
    else:
        title = f"🌙 {bot_name}晚报 · {today.isoformat()} 学习复盘"
        focus_min = int(today_act["focus_minutes"]) if today_act else 0
        cards_done = int(today_act["cards_reviewed"]) if today_act else 0
        quizzes_done = int(today_act["quizzes_done"]) if today_act else 0
        sections = [
            f"📊 今日战绩：专注学习 {focus_min} 分钟 · 复习闪卡 {cards_done} 张 · 完成自测 {quizzes_done} 题",
        ]
        if courses:
            c_lines = [f"• {c['start_time']} 《{c['name']}》@{c['location'] or '待定'}" for c in courses[:5]]
            sections.append(f"📅 明日（{target_weekday_cn}）课表预告：\n" + "\n".join(c_lines))
        else:
            sections.append(f"📅 明日（{target_weekday_cn}）暂无课程安排，可以睡个好觉～")

        if urgent_events:
            e_lines = [f"• 剩 {e['days_left']} 天：{e['title']}" for e in urgent_events[:3] if e["days_left"] >= 0]
            if e_lines:
                sections.append("⚠️ 近期紧要日程：\n" + "\n".join(e_lines))

    body = "\n\n".join(sections)

    # 若配了大模型 Key，请解零顺手写一句 25 字内的人话寄语（失败时静默略过）
    if has_active_profile(conn):
        try:
            profile = select_active_profile(conn, preferred_role="fast", require_vision=False)
            tip = await call_llm(
                profile,
                system_prompt=f"你是用户的学业小助手「{bot_name}」，说话活泼温暖说人话。",
                user_prompt=f"根据下面的简报写一句 25 字以内的收尾鼓励语（只输出那一句话）：\n{body}",
                temperature=0.6,
            )
            clean_tip = tip.strip().splitlines()[0][:60]
            if clean_tip:
                body += f"\n\n💬 {bot_name}叮嘱：{clean_tip}"
        except Exception:
            pass

    return title, body
