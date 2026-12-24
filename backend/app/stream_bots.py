"""
ScholarPilot 阶段 3 升级：纯 Python 飞书 & 钉钉长连接双向机器人引擎（方案 2 核心）
特点：
1. 零额外第三方依赖：仅使用已安装的 httpx 与 websockets 实现完整协议；
2. 零公网隧道 / 零固定 IP：由本地 ScholarPilot 主动向外建立 WSS 长连接，穿透校园网与家庭宽带；
3. 自动记忆最近对话的 chat_id / open_id / staff_id，顺手打通早晚报与 DDL 主动推送；
4. 自动把底层英文协议报错翻译成 ELI12 人话提示，方便小白自助排查。
"""

import asyncio
from collections import deque
from dataclasses import dataclass, field
import json
import re
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import websockets

from app.bot_brain import handle_bot_message
from app.database import db_session, now_iso
from app.logger import get_logger
from app.utils import get_app_settings_map, upsert_app_settings

logger = get_logger("stream_bots")

# 飞书 / 钉钉 OpenAPI 地址常量
FEISHU_API_BASE = "https://open.feishu.cn/open-apis"
DINGTALK_API_BASE = "https://api.dingtalk.com"

# 内存缓存应用访问令牌：{(platform, app_id, secret): (token, expire_ts)}
_APP_TOKEN_CACHE: dict[tuple[str, str, str], tuple[str, float]] = {}


def _save_bot_runtime_settings(updates: dict[str, str]) -> None:
    """将长连接捕获到的最近会话目标 ID 持久化写入 app_settings，供主动推送复用。"""
    if not updates:
        return
    with db_session() as conn:
        upsert_app_settings(conn, updates, ts=now_iso())


# =============================================================================
# 一、纯 Python PBBP2 Protobuf 帧编解码器（严格对应飞书长连接二进制帧格式）
# =============================================================================


@dataclass
class FeishuFrame:
    """飞书长连接协议（PBBP2）帧数据结构。"""

    seq_id: int = 0
    log_id: int = 0
    service: int = 0
    method: int = 0  # 0=Control（控制帧：ping/pong），1=Data（业务事件帧）
    headers: list[tuple[str, str]] = field(default_factory=list)
    payload_encoding: str = ""
    payload_type: str = ""
    payload: bytes = b""
    log_id_new: str = ""

    def get_header(self, key: str, default: str = "") -> str:
        """按键名读取请求头值（忽略大小写）。"""
        lk = key.lower()
        for k, v in self.headers:
            if k.lower() == lk:
                return v
        return default


def _encode_varint(value: int) -> bytes:
    """将无符号整数编码为 Protobuf Varint 字节流。"""
    val = int(value) & 0xFFFFFFFFFFFFFFFF
    out = bytearray()
    while True:
        byte = val & 0x7F
        val >>= 7
        if val:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            break
    return bytes(out)


def _decode_varint(buf: bytes, pos: int) -> tuple[int, int]:
    """从缓冲区指定偏移解码 Protobuf Varint，返回 (数值, 新偏移)。"""
    result = 0
    shift = 0
    length = len(buf)
    while pos < length:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, pos
        shift += 7
        if shift > 70:
            raise ValueError("Protobuf varint 超出 64 位长度")
    raise ValueError("Protobuf varint 数据被截断")


def _encode_bytes_field(field_no: int, data: bytes) -> bytes:
    """编码 Protobuf length-delimited 字段（wire_type = 2）。"""
    tag = (field_no << 3) | 2
    return _encode_varint(tag) + _encode_varint(len(data)) + data


def _encode_varint_field(field_no: int, value: int) -> bytes:
    """编码 Protobuf varint 字段（wire_type = 0）。"""
    tag = (field_no << 3) | 0
    return _encode_varint(tag) + _encode_varint(value)


def _decode_header_msg(raw: bytes) -> tuple[str, str]:
    """解码嵌套的 Header 消息（1: key, 2: value）。"""
    key = ""
    val = ""
    pos = 0
    length = len(raw)
    while pos < length:
        tag, pos = _decode_varint(raw, pos)
        fno = tag >> 3
        wtype = tag & 0x07
        if wtype == 2:
            size, pos = _decode_varint(raw, pos)
            chunk = raw[pos : pos + size]
            pos += size
            if fno == 1:
                key = chunk.decode("utf-8", errors="replace")
            elif fno == 2:
                val = chunk.decode("utf-8", errors="replace")
        elif wtype == 0:
            _, pos = _decode_varint(raw, pos)
        else:
            break
    return key, val


def encode_feishu_frame(frame: FeishuFrame) -> bytes:
    """将 FeishuFrame 序列化为 PBBP2 Protobuf 二进制字节。"""
    parts: list[bytes] = []
    if frame.seq_id:
        parts.append(_encode_varint_field(1, frame.seq_id))
    if frame.log_id:
        parts.append(_encode_varint_field(2, frame.log_id))
    if frame.service:
        parts.append(_encode_varint_field(3, frame.service))
    if frame.method:
        parts.append(_encode_varint_field(4, frame.method))
    for k, v in frame.headers:
        h_bytes = _encode_bytes_field(1, k.encode("utf-8")) + _encode_bytes_field(2, v.encode("utf-8"))
        parts.append(_encode_bytes_field(5, h_bytes))
    if frame.payload_encoding:
        parts.append(_encode_bytes_field(6, frame.payload_encoding.encode("utf-8")))
    if frame.payload_type:
        parts.append(_encode_bytes_field(7, frame.payload_type.encode("utf-8")))
    if frame.payload:
        parts.append(_encode_bytes_field(8, frame.payload))
    if frame.log_id_new:
        parts.append(_encode_bytes_field(9, frame.log_id_new.encode("utf-8")))
    return b"".join(parts)


def decode_feishu_frame(raw: bytes) -> FeishuFrame:
    """将收到的飞书 WebSocket 二进制帧反序列化为 FeishuFrame 对象。"""
    frame = FeishuFrame()
    pos = 0
    length = len(raw)
    while pos < length:
        tag, pos = _decode_varint(raw, pos)
        fno = tag >> 3
        wtype = tag & 0x07
        if wtype == 0:
            val, pos = _decode_varint(raw, pos)
            if fno == 1:
                frame.seq_id = val
            elif fno == 2:
                frame.log_id = val
            elif fno == 3:
                frame.service = val
            elif fno == 4:
                frame.method = val
        elif wtype == 2:
            size, pos = _decode_varint(raw, pos)
            chunk = raw[pos : pos + size]
            pos += size
            if fno == 5:
                frame.headers.append(_decode_header_msg(chunk))
            elif fno == 6:
                frame.payload_encoding = chunk.decode("utf-8", errors="replace")
            elif fno == 7:
                frame.payload_type = chunk.decode("utf-8", errors="replace")
            elif fno == 8:
                frame.payload = chunk
            elif fno == 9:
                frame.log_id_new = chunk.decode("utf-8", errors="replace")
        elif wtype == 1:
            pos += 8
        elif wtype == 5:
            pos += 4
        else:
            raise ValueError(f"未知 Protobuf wire_type={wtype}")
    return frame


# =============================================================================
# 二、飞书 & 钉钉访问凭证获取与主动发送消息封装（供双向回复和早晚报共用）
# =============================================================================


async def _get_feishu_tenant_token(app_id: str, app_secret: str) -> str:
    """获取并缓存飞书自建应用 tenant_access_token。"""
    aid = app_id.strip()
    sec = app_secret.strip()
    if not (aid and sec):
        raise RuntimeError("请先填写飞书 App ID 和 App Secret")

    now_ts = time.time()
    cached = _APP_TOKEN_CACHE.get(("feishu", aid, sec))
    if cached and cached[1] > now_ts:
        return cached[0]

    async with httpx.AsyncClient(timeout=12.0, trust_env=True) as client:
        resp = await client.post(
            f"{FEISHU_API_BASE}/auth/v3/tenant_access_token/internal",
            json={"app_id": aid, "app_secret": sec},
        )
        data = resp.json()

    if data.get("code", -1) != 0:
        raise RuntimeError(f"获取飞书令牌失败（code={data.get('code')}）：{data.get('msg')}")

    token = str(data["tenant_access_token"])
    expire = int(data.get("expire") or 7200)
    _APP_TOKEN_CACHE[("feishu", aid, sec)] = (token, now_ts + max(60, expire - 200))
    return token


async def send_feishu_reply_message(app_id: str, app_secret: str, message_id: str, content: str) -> None:
    """在飞书里直接回复指定消息（适合单聊与群聊 @ 问答）。"""
    token = await _get_feishu_tenant_token(app_id, app_secret)
    async with httpx.AsyncClient(timeout=15.0, trust_env=True) as client:
        resp = await client.post(
            f"{FEISHU_API_BASE}/im/v1/messages/{message_id}/reply",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "msg_type": "text",
                "content": json.dumps({"text": content[:4000]}, ensure_ascii=False),
            },
        )
        data = resp.json()
    if data.get("code", -1) != 0:
        raise RuntimeError(f"飞书回复失败（code={data.get('code')}）：{data.get('msg')}")


async def send_feishu_app_message(
    app_id: str,
    app_secret: str,
    receive_id: str,
    content: str,
    receive_id_type: str = "chat_id",
) -> None:
    """通过飞书自建应用主动向用户或会话推送消息（用于早晚报与 DDL 提醒）。"""
    if not receive_id.strip():
        raise RuntimeError("还没有捕获到你的飞书会话 ID！请先在手机飞书里给机器人发一句「你好」，系统会自动记住你。")
    token = await _get_feishu_tenant_token(app_id, app_secret)
    async with httpx.AsyncClient(timeout=15.0, trust_env=True) as client:
        resp = await client.post(
            f"{FEISHU_API_BASE}/im/v1/messages",
            params={"receive_id_type": receive_id_type},
            headers={"Authorization": f"Bearer {token}"},
            json={
                "receive_id": receive_id.strip(),
                "msg_type": "text",
                "content": json.dumps({"text": content[:4000]}, ensure_ascii=False),
            },
        )
        data = resp.json()
    if data.get("code", -1) != 0:
        raise RuntimeError(f"飞书主动推送失败（code={data.get('code')}）：{data.get('msg')}")


async def _get_dingtalk_access_token(client_id: str, client_secret: str) -> str:
    """获取并缓存钉钉新版企业内部应用 accessToken。"""
    cid = client_id.strip()
    sec = client_secret.strip()
    if not (cid and sec):
        raise RuntimeError("请先填写钉钉 Client ID 和 Client Secret")

    now_ts = time.time()
    cached = _APP_TOKEN_CACHE.get(("dingtalk", cid, sec))
    if cached and cached[1] > now_ts:
        return cached[0]

    async with httpx.AsyncClient(timeout=12.0, trust_env=True) as client:
        resp = await client.post(
            f"{DINGTALK_API_BASE}/v1.0/oauth2/accessToken",
            json={"appKey": cid, "appSecret": sec},
        )
        data = resp.json()

    token = str(data.get("accessToken") or "").strip()
    if not token:
        raise RuntimeError(f"获取钉钉令牌失败：{data.get('message') or data}")

    expire = int(data.get("expireIn") or 7200)
    _APP_TOKEN_CACHE[("dingtalk", cid, sec)] = (token, now_ts + max(60, expire - 200))
    return token


async def send_dingtalk_app_message(
    client_id: str,
    client_secret: str,
    staff_id: str,
    robot_code: str,
    content: str,
) -> None:
    """通过钉钉机器人单聊接口主动向用户推送早晚报或课程提醒。"""
    if not staff_id.strip():
        raise RuntimeError("还没有捕获到你的钉钉账号 ID！请先在手机钉钉里给机器人发一句「你好」，系统会自动记住你。")
    token = await _get_dingtalk_access_token(client_id, client_secret)
    code = (robot_code or client_id).strip()
    async with httpx.AsyncClient(timeout=15.0, trust_env=True) as client:
        resp = await client.post(
            f"{DINGTALK_API_BASE}/v1.0/robot/oToMessages/batchSend",
            headers={"x-acs-dingtalk-access-token": token},
            json={
                "robotCode": code,
                "userIds": [staff_id.strip()],
                "msgKey": "sampleText",
                "msgParam": json.dumps({"content": content[:3500]}, ensure_ascii=False),
            },
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"钉钉主动推送失败（HTTP {resp.status_code}）：{resp.text[:200]}")


# =============================================================================
# 三、人话报错翻译器（把英文协议错转成小白一看就懂的排错提示）
# =============================================================================


def _friendly_feishu_error(raw: str) -> str:
    """将飞书长连接或开放平台接口常见英文错误翻译成人话。"""
    s = (raw or "").strip()
    low = s.lower()
    if "10003" in low or "app_id" in low or "appsecret" in low or "invalid param" in low:
        return "App ID 或 App Secret 填错了！请回到飞书开放平台「凭证与基础信息」重新核对复制。"
    if "1000040343" in low or "ws" in low and "enable" in low or "subscription" in low:
        return "飞书后台还没开启长连接！请在飞书「事件与回调」里把订阅方式改成【使用长连接接收事件】，并记得点「创建版本并发布」。"
    if "99991672" in low or "permission" in low:
        return "缺少机器人发消息权限！请在飞书后台「权限管理」勾选并开通 im:message（接收与发送消息）权限后发布版本。"
    if "timeout" in low or "connect" in low:
        return f"连接飞书服务器网络波动或超时，后台会自动重连（详情：{s[:120]}）"
    return s[:240]


def _friendly_dingtalk_error(raw: str) -> str:
    """将钉钉 Stream 连接常见报错翻译成人话。"""
    s = (raw or "").strip()
    low = s.lower()
    if "invalid" in low or "appkey" in low or "secret" in low or "400" in low:
        return "Client ID 或 Client Secret 不对！请检查钉钉开放平台「凭证与基础信息」并确认应用已发布上线。"
    if "stream" in low or "permission" in low or "403" in low:
        return "钉钉机器人尚未切换成【Stream 模式】或还没有发布版本，请去钉钉「消息接收模式」勾选 Stream 模式并发布。"
    return s[:240]


# =============================================================================
# 四、飞书长连接运行器
# =============================================================================


class FeishuStreamRunner:
    """管理单个飞书长连接 WebSocket 协程任务，支持断线自动重连、分片拼接与去重。"""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stop_requested = False
        self._status = "stopped"  # stopped | connecting | running | error
        self._last_error = ""
        self._connected_at = ""
        self._last_message_at = ""
        self._app_id = ""
        self._app_secret = ""
        self._seen_ids: deque[str] = deque(maxlen=200)
        self._frag_cache: dict[str, dict[int, bytes]] = {}

    def get_status(self) -> dict[str, Any]:
        """返回飞书长连接实时运行快照。"""
        return {
            "platform": "feishu",
            "status": self._status,
            "last_error": self._last_error,
            "connected_at": self._connected_at,
            "last_message_at": self._last_message_at,
        }

    async def start(self, app_id: str, app_secret: str) -> dict[str, Any]:
        """启动飞书长连接；若已在运行则先平滑重启。"""
        await self.stop()
        self._app_id = app_id.strip()
        self._app_secret = app_secret.strip()
        if not (self._app_id and self._app_secret):
            self._status = "error"
            self._last_error = "请先填写飞书 App ID 和 App Secret"
            return self.get_status()

        self._stop_requested = False
        self._status = "connecting"
        self._last_error = ""
        ready_event = asyncio.Event()
        self._task = asyncio.create_task(self._run_loop(ready_event), name="sp-feishu-stream")

        # 最多等待 8 秒确认握手是否成功，方便前端第一时间看到绿灯或报错
        try:
            await asyncio.wait_for(ready_event.wait(), timeout=8.0)
        except asyncio.TimeoutError:
            pass
        return self.get_status()

    async def stop(self) -> dict[str, Any]:
        """停止飞书长连接后台任务。"""
        self._stop_requested = True
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._status = "stopped"
        self._connected_at = ""
        return self.get_status()

    async def _fetch_ws_endpoint(self) -> tuple[str, int, int]:
        """向飞书开放平台申请 WebSocket 长连接入口地址与心跳间隔。"""
        async with httpx.AsyncClient(timeout=12.0, trust_env=True) as client:
            resp = await client.post(
                f"{FEISHU_API_BASE}/callback/ws/endpoint",
                json={"AppID": self._app_id, "AppSecret": self._app_secret},
                headers={"locale": "zh"},
            )
            data = resp.json()

        if data.get("code", -1) != 0:
            raise RuntimeError(f"code={data.get('code')} {data.get('msg') or ''}")

        ws_info = data.get("data") or {}
        ws_url = str(ws_info.get("URL") or "").strip()
        if not ws_url:
            raise RuntimeError("飞书未返回有效的长连接 URL")

        client_cfg = ws_info.get("ClientConfig") or {}
        ping_interval = int(client_cfg.get("PingInterval") or 90)
        qs = parse_qs(urlparse(ws_url).query)
        service_id = int((qs.get("service_id") or ["0"])[0] or 0)
        return ws_url, max(15, ping_interval), service_id

    async def _handle_event_payload(self, payload_bytes: bytes) -> None:
        """解析飞书事件 JSON 并转发给通用 AI 对话大脑，完成后主动回复到飞书。"""
        try:
            evt = json.loads(payload_bytes.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            return

        header = evt.get("header") or {}
        if header.get("event_type") != "im.message.receive_v1":
            return

        event_body = evt.get("event") or {}
        message = event_body.get("message") or {}
        sender = event_body.get("sender") or {}
        if sender.get("sender_type") == "app":
            return

        msg_id = str(message.get("message_id") or "").strip()
        chat_id = str(message.get("chat_id") or "").strip()
        open_id = str((sender.get("sender_id") or {}).get("open_id") or "").strip()
        msg_type = str(message.get("message_type") or "").strip()

        if not msg_id or msg_id in self._seen_ids:
            return
        self._seen_ids.append(msg_id)
        self._last_message_at = now_iso()

        # 记住最近交互的用户/会话 ID，让每日早晚报不需要手动查 chat_id 就能直接推
        updates: dict[str, str] = {}
        if chat_id:
            updates["feishu_last_chat_id"] = chat_id
        if open_id:
            updates["feishu_last_open_id"] = open_id
        _save_bot_runtime_settings(updates)

        if msg_type != "text":
            await send_feishu_reply_message(
                self._app_id,
                self._app_secret,
                msg_id,
                "我目前先支持阅读文字消息哦～ 直接发文字给我就能记日程、查课表或写笔记！",
            )
            return

        try:
            content_obj = json.loads(message.get("content") or "{}")
        except json.JSONDecodeError:
            content_obj = {}
        raw_text = str(content_obj.get("text") or "").strip()
        # 清理群聊里常见的 @_user_1 占位符
        clean_text = re.sub(r"@_user_\d+\s*", "", raw_text).strip()
        if not clean_text:
            return

        try:
            res = await handle_bot_message(f"feishu:{open_id or chat_id}", "feishu", clean_text)
            reply_text = res.get("reply") or "收到！"
            actions = res.get("actions") or []
            ok_lines = [f"• {a['summary']}" for a in actions if a.get("status") == "ok"]
            if ok_lines:
                reply_text += "\n\n【已同步工作台】\n" + "\n".join(ok_lines)
        except Exception as exc:
            reply_text = f"抱歉，刚才思考时出了点小状况：{str(exc)[:160]}"

        try:
            await send_feishu_reply_message(self._app_id, self._app_secret, msg_id, reply_text)
        except Exception as exc:
            self._last_error = _friendly_feishu_error(str(exc))

    async def _run_loop(self, ready_event: asyncio.Event) -> None:
        """持续维持飞书 WSS 长连接，断线后自动指数退避重连。"""
        backoff = 3
        while not self._stop_requested:
            try:
                self._status = "connecting"
                ws_url, ping_interval, service_id = await self._fetch_ws_endpoint()

                async with websockets.connect(ws_url, ping_interval=None, max_size=4 * 1024 * 1024) as ws:
                    self._status = "running"
                    self._last_error = ""
                    self._connected_at = now_iso()
                    backoff = 3
                    ready_event.set()

                    async def _ping_loop() -> None:
                        while not self._stop_requested:
                            await asyncio.sleep(ping_interval)
                            ping_frame = FeishuFrame(
                                seq_id=int(time.time() * 1000) & 0xFFFFFFFF,
                                log_id=0,
                                service=service_id,
                                method=0,
                                headers=[("type", "ping")],
                            )
                            await ws.send(encode_feishu_frame(ping_frame))

                    ping_task = asyncio.create_task(_ping_loop())
                    try:
                        async for raw_msg in ws:
                            if not isinstance(raw_msg, (bytes, bytearray)):
                                continue
                            frame = decode_feishu_frame(bytes(raw_msg))
                            if frame.method == 0:
                                # 控制帧（pong 等），忽略即可
                                continue

                            start_ts = time.perf_counter()
                            sum_parts = int(frame.get_header("sum", "1") or 1)
                            seq_idx = int(frame.get_header("seq", "0") or 0)
                            frag_id = frame.get_header("message_id") or str(frame.seq_id)

                            full_payload = frame.payload
                            if sum_parts > 1:
                                bucket = self._frag_cache.setdefault(frag_id, {})
                                bucket[seq_idx] = frame.payload
                                if len(bucket) < sum_parts:
                                    # 分片未齐，先回 ACK 并等后续分片
                                    ack_headers = list(frame.headers) + [("biz_rt", "1")]
                                    ack = FeishuFrame(
                                        seq_id=frame.seq_id,
                                        log_id=frame.log_id,
                                        service=frame.service,
                                        method=1,
                                        headers=ack_headers,
                                        payload=b'{"code":200}',
                                    )
                                    await ws.send(encode_feishu_frame(ack))
                                    continue
                                full_payload = b"".join(bucket[i] for i in range(sum_parts) if i in bucket)
                                self._frag_cache.pop(frag_id, None)

                            # 立即回发 ACK，防止飞书判定投递超时并重发同一条消息
                            cost_ms = max(1, int((time.perf_counter() - start_ts) * 1000))
                            ack_headers = list(frame.headers) + [("biz_rt", str(cost_ms))]
                            ack = FeishuFrame(
                                seq_id=frame.seq_id,
                                log_id=frame.log_id,
                                service=frame.service,
                                method=1,
                                headers=ack_headers,
                                payload=b'{"code":200}',
                            )
                            await ws.send(encode_feishu_frame(ack))

                            # 异步丢到后台思考与回复，不阻塞长连接接收队列
                            if frame.get_header("type") == "event" and full_payload:
                                asyncio.create_task(self._handle_event_payload(full_payload))
                    finally:
                        ping_task.cancel()
                        try:
                            await ping_task
                        except asyncio.CancelledError:
                            pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._status = "error"
                self._last_error = _friendly_feishu_error(str(exc))
                ready_event.set()
                if self._stop_requested:
                    break
                await asyncio.sleep(backoff)
                backoff = min(30, backoff * 2)


# =============================================================================
# 五、钉钉 Stream 模式长连接运行器
# =============================================================================


class DingTalkStreamRunner:
    """管理单个钉钉 Stream WebSocket 协程任务，自动处理 SYSTEM ping ACK 与消息回复。"""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stop_requested = False
        self._status = "stopped"  # stopped | connecting | running | error
        self._last_error = ""
        self._connected_at = ""
        self._last_message_at = ""
        self._client_id = ""
        self._client_secret = ""
        self._seen_ids: deque[str] = deque(maxlen=200)

    def get_status(self) -> dict[str, Any]:
        """返回钉钉长连接实时运行快照。"""
        return {
            "platform": "dingtalk",
            "status": self._status,
            "last_error": self._last_error,
            "connected_at": self._connected_at,
            "last_message_at": self._last_message_at,
        }

    async def start(self, client_id: str, client_secret: str) -> dict[str, Any]:
        """启动钉钉 Stream 长连接。"""
        await self.stop()
        self._client_id = client_id.strip()
        self._client_secret = client_secret.strip()
        if not (self._client_id and self._client_secret):
            self._status = "error"
            self._last_error = "请先填写钉钉 Client ID 和 Client Secret"
            return self.get_status()

        self._stop_requested = False
        self._status = "connecting"
        self._last_error = ""
        ready_event = asyncio.Event()
        self._task = asyncio.create_task(self._run_loop(ready_event), name="sp-dingtalk-stream")
        try:
            await asyncio.wait_for(ready_event.wait(), timeout=8.0)
        except asyncio.TimeoutError:
            pass
        return self.get_status()

    async def stop(self) -> dict[str, Any]:
        """停止钉钉 Stream 长连接。"""
        self._stop_requested = True
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._status = "stopped"
        self._connected_at = ""
        return self.get_status()

    async def _open_gateway(self) -> str:
        """向钉钉开放平台换取一次性的 WebSocket endpoint 和 ticket。"""
        async with httpx.AsyncClient(timeout=12.0, trust_env=True) as client:
            resp = await client.post(
                f"{DINGTALK_API_BASE}/v1.0/gateway/connections/open",
                json={
                    "clientId": self._client_id,
                    "clientSecret": self._client_secret,
                    "subscriptions": [
                        {"type": "EVENT", "topic": "*"},
                        {"type": "CALLBACK", "topic": "/v1.0/im/bot/messages/get"},
                    ],
                    "ua": "scholarpilot-stream/1.0",
                },
            )
            data = resp.json()
        endpoint = str(data.get("endpoint") or "").strip()
        ticket = str(data.get("ticket") or "").strip()
        if not (endpoint and ticket):
            raise RuntimeError(data.get("message") or str(data))
        if endpoint.startswith("wss://") or endpoint.startswith("ws://"):
            return f"{endpoint.rstrip('/')}/connect?ticket={ticket}"
        return f"wss://{endpoint}/connect?ticket={ticket}"

    async def _handle_bot_callback(self, data: dict[str, Any]) -> None:
        """处理钉钉机器人消息回调并通过 sessionWebhook 立即回复。"""
        msg_id = str(data.get("msgId") or "").strip()
        if msg_id and msg_id in self._seen_ids:
            return
        if msg_id:
            self._seen_ids.append(msg_id)
        self._last_message_at = now_iso()

        staff_id = str(data.get("senderStaffId") or data.get("senderId") or "").strip()
        robot_code = str(data.get("robotCode") or self._client_id).strip()
        session_webhook = str(data.get("sessionWebhook") or "").strip()

        # 自动记住最近交互的钉钉用户与机器人编号，供主动早晚报零配置推送
        updates: dict[str, str] = {}
        if staff_id:
            updates["dingtalk_last_staff_id"] = staff_id
        if robot_code:
            updates["dingtalk_last_robot_code"] = robot_code
        _save_bot_runtime_settings(updates)

        text_content = str((data.get("text") or {}).get("content") or "").strip()
        if not text_content:
            reply_text = "我目前先支持阅读文字消息哦～ 直接发文字给我就能记日程、查课表或写笔记！"
        else:
            try:
                res = await handle_bot_message(f"dingtalk:{staff_id or 'user'}", "dingtalk", text_content)
                reply_text = res.get("reply") or "收到！"
                actions = res.get("actions") or []
                ok_lines = [f"• {a['summary']}" for a in actions if a.get("status") == "ok"]
                if ok_lines:
                    reply_text += "\n\n【已同步工作台】\n" + "\n".join(ok_lines)
            except Exception as exc:
                reply_text = f"抱歉，刚才思考时出了点小状况：{str(exc)[:160]}"

        if session_webhook:
            try:
                async with httpx.AsyncClient(timeout=15.0, trust_env=True) as client:
                    await client.post(
                        session_webhook,
                        json={"msgtype": "text", "text": {"content": reply_text[:3500]}},
                    )
            except Exception as exc:
                self._last_error = _friendly_dingtalk_error(str(exc))

    async def _run_loop(self, ready_event: asyncio.Event) -> None:
        """持续维持钉钉 Stream WebSocket 连接，断线后自动指数退避重连。"""
        backoff = 3
        while not self._stop_requested:
            try:
                self._status = "connecting"
                ws_url = await self._open_gateway()
                async with websockets.connect(ws_url, ping_interval=None, max_size=4 * 1024 * 1024) as ws:
                    self._status = "running"
                    self._last_error = ""
                    self._connected_at = now_iso()
                    backoff = 3
                    ready_event.set()

                    async for raw_msg in ws:
                        try:
                            frame = json.loads(raw_msg)
                        except json.JSONDecodeError:
                            continue

                        msg_type = frame.get("type")
                        headers = frame.get("headers") or {}
                        topic = headers.get("topic")
                        message_id = headers.get("messageId")
                        data_str = frame.get("data") or "{}"

                        if msg_type == "SYSTEM" and topic == "ping":
                            ack = {
                                "code": 200,
                                "headers": {"messageId": message_id, "contentType": "application/json"},
                                "message": "OK",
                                "data": data_str,
                            }
                            await ws.send(json.dumps(ack))
                            continue

                        if msg_type == "SYSTEM" and topic == "disconnect":
                            break

                        # 其余回调/事件统一先回 ACK，再异步处理业务
                        if message_id:
                            ack = {
                                "code": 200,
                                "headers": {"messageId": message_id, "contentType": "application/json"},
                                "message": "OK",
                                "data": json.dumps({"status": "SUCCESS"}),
                            }
                            await ws.send(json.dumps(ack))

                        if msg_type == "CALLBACK" and topic == "/v1.0/im/bot/messages/get":
                            try:
                                payload_data = json.loads(data_str) if isinstance(data_str, str) else data_str
                            except json.JSONDecodeError:
                                payload_data = {}
                            if isinstance(payload_data, dict):
                                asyncio.create_task(self._handle_bot_callback(payload_data))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._status = "error"
                self._last_error = _friendly_dingtalk_error(str(exc))
                ready_event.set()
                if self._stop_requested:
                    break
                await asyncio.sleep(backoff)
                backoff = min(30, backoff * 2)


# =============================================================================
# 六、统一全局长连接管理器单例
# =============================================================================


class StreamBotManager:
    """统一管理飞书与钉钉两个长连接机器人的启停、自启动与状态汇总。"""

    def __init__(self) -> None:
        self.feishu = FeishuStreamRunner()
        self.dingtalk = DingTalkStreamRunner()

    def get_status(self) -> dict[str, Any]:
        """返回两个平台的实时运行状态。"""
        return {
            "feishu": self.feishu.get_status(),
            "dingtalk": self.dingtalk.get_status(),
        }

    async def start_feishu(self, app_id: str, app_secret: str) -> dict[str, Any]:
        return await self.feishu.start(app_id, app_secret)

    async def stop_feishu(self) -> dict[str, Any]:
        return await self.feishu.stop()

    async def start_dingtalk(self, client_id: str, client_secret: str) -> dict[str, Any]:
        return await self.dingtalk.start(client_id, client_secret)

    async def stop_dingtalk(self) -> dict[str, Any]:
        return await self.dingtalk.stop()

    async def start_enabled_from_settings(self) -> None:
        """应用启动时读取数据库设置，自动拉起之前已开启的飞书或钉钉长连接。"""
        with db_session() as conn:
            settings = get_app_settings_map(conn)

        if settings.get("feishu_enabled") == "1":
            aid = settings.get("feishu_app_id", "").strip()
            sec = settings.get("feishu_app_secret", "").strip()
            if aid and sec:
                await self.feishu.start(aid, sec)

        if settings.get("dingtalk_enabled") == "1":
            cid = settings.get("dingtalk_client_id", "").strip()
            sec = settings.get("dingtalk_client_secret", "").strip()
            if cid and sec:
                await self.dingtalk.start(cid, sec)

    async def stop_all(self) -> None:
        """应用退出时优雅停止全部长连接任务。"""
        await asyncio.gather(self.feishu.stop(), self.dingtalk.stop(), return_exceptions=True)


# 全局单例长连接管理器
stream_bot_manager = StreamBotManager()
