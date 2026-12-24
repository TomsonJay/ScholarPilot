"""
ScholarPilot 纯 Python hostc v6 零配置外网隧道客户端
基于开源协议 hostc-protocol v6（https://hostc.dev），仅使用已安装的 httpx 与 websockets 库实现：
1. 无需下载外部二进制或注册账号，一键申请 https://<id>.hostc.app 公网 HTTPS 网址
2. 完整支持 256 KiB 双向滑动窗口流控（UPLOAD/DOWNLOAD）、多 Set-Cookie 原样透传与断线自动重连
3. 强制注入 x-forwarded-for / x-forwarded-proto / x-forwarded-host，确保外网请求严格走密码锁鉴权
"""

import asyncio
from collections.abc import Callable
import json
import struct
import threading
import time
from urllib.parse import urlparse

import httpx
import websockets
from websockets.exceptions import ConnectionClosed

# hostc 服务端地址与协议版本常量
HOSTC_SERVER = "https://hostc.dev"
PROTOCOL_HEADER = "hostc-protocol"
PROTOCOL_VERSION = "6"

# 二进制帧类型定义（格式：1 字节 type + 4 字节大端 stream_id + payload）
FRAME_OPEN = 1
FRAME_HEAD = 2
FRAME_DATA = 3
FRAME_TEXT = 4
FRAME_END = 5
FRAME_RESET = 6
FRAME_WINDOW = 7

# 流控窗口与分块大小：每条流初始授信 256 KiB，单帧最大负载 64 KiB
STREAM_WINDOW_BYTES = 256 * 1024
MAX_CHUNK_BYTES = 64 * 1024

# 心跳保活参数：每 15 秒发送文本 "hostc:ping"，服务端自动回复 "hostc:pong"
HEARTBEAT_INTERVAL = 15.0
HEARTBEAT_TIMEOUT = 25.0

# 约定的 WebSocket 关闭码
CLOSE_SHUTDOWN = 4000
CLOSE_REPLACED = 4001
CLOSE_LIMIT_REACHED = 4002

# RFC 9110 逐跳传输头：转发代理两侧必须剥离，不能透传给对端
HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}


def encode_frame(frame_type: int, stream_id: int, payload: bytes = b"") -> bytes:
    """将帧类型、流 ID 和负载打包为 hostc v6 二进制帧。"""
    return struct.pack("!BI", frame_type, stream_id) + payload


def decode_frame(data: bytes) -> tuple[int, int, bytes]:
    """解包 hostc v6 二进制帧，返回 (frame_type, stream_id, payload)。"""
    if len(data) < 5:
        raise ValueError("hostc 二进制帧长度不足 5 字节")
    frame_type, stream_id = struct.unpack("!BI", data[:5])
    return frame_type, stream_id, data[5:]


def strip_hop_by_hop(headers: list[list[str]]) -> list[list[str]]:
    """剥离逐跳传输头（含 Connection 头部点名的扩展头）。"""
    extra_drop: set[str] = set()
    for name, value in headers:
        if name.lower() == "connection":
            for token in value.split(","):
                cleaned = token.strip().lower()
                if cleaned:
                    extra_drop.add(cleaned)

    result: list[list[str]] = []
    for name, value in headers:
        lower = name.lower()
        if lower in HOP_BY_HOP or lower in extra_drop:
            continue
        result.append([name, value])
    return result


def response_has_body(method: str, status: int) -> bool:
    """依据 RFC 9110 判断当前 HTTP 响应是否应当携带响应体。"""
    return method.upper() != "HEAD" and status >= 200 and status not in (204, 205, 304)


def _prepare_local_headers(
    raw_headers: list[list[str]],
    public_url: str,
) -> list[tuple[str, str]]:
    """
    清洗公网访客发来的请求头并注入可信反代标记：
    保留公网 Host 并强制附加 x-forwarded-for/proto/host，
    确保 ScholarPilot 鉴权中间件 100% 把隧道流量识别为外网访问，触发个人口令锁！
    """
    cleaned = strip_hop_by_hop(raw_headers)
    public_host = urlparse(public_url).netloc

    out: list[tuple[str, str]] = []
    has_xff = False
    for name, value in cleaned:
        lower = name.lower()
        # 跳过客户端伪造的 host/forwarded 头，由隧道端统一改写
        if lower in ("host", "x-forwarded-proto", "x-forwarded-host", "content-length"):
            continue
        if lower == "x-forwarded-for":
            has_xff = True
        out.append((name, value))

    out.append(("host", public_host))
    out.append(("x-forwarded-proto", "https"))
    out.append(("x-forwarded-host", public_host))
    if not has_xff:
        out.append(("x-forwarded-for", "hostc-tunnel"))
    return out


def _prepare_public_headers(
    raw_headers: list[tuple[bytes, bytes]],
    public_url: str,
    local_port: int,
) -> list[list[str]]:
    """
    整理本地 FastAPI 返回的响应头发回公网（保留多条 Set-Cookie，并重写本地重定向地址）。
    """
    raw_pairs: list[list[str]] = []
    for k, v in raw_headers:
        raw_pairs.append([k.decode("latin-1"), v.decode("latin-1")])

    cleaned = strip_hop_by_hop(raw_pairs)
    local_prefixes = (
        f"http://127.0.0.1:{local_port}",
        f"http://localhost:{local_port}",
        f"http://[::1]:{local_port}",
    )

    result: list[list[str]] = []
    for name, value in cleaned:
        if name.lower() == "location":
            for prefix in local_prefixes:
                if value.startswith(prefix):
                    value = public_url + value[len(prefix) :]
                    break
        result.append([name, value])
    return result


class _HttpStream:
    """管理单条通过 hostc 隧道转发到本地 FastAPI 的 HTTP 请求流。"""

    def __init__(
        self,
        stream_id: int,
        open_msg: dict,
        public_url: str,
        local_port: int,
        local_client: httpx.AsyncClient,
        send_frame_cb,
        on_done_cb,
    ) -> None:
        self.stream_id = stream_id
        self.open_msg = open_msg
        self.public_url = public_url
        self.local_port = local_port
        self.local_client = local_client
        self.send_frame = send_frame_cb
        self.on_done = on_done_cb

        # 请求体分块队列：None 代表收到 END 帧，请求体结束
        self.req_queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        # 响应体发往公网的剩余滑动窗口额度（初始 256 KiB）
        self.send_credit = STREAM_WINDOW_BYTES
        self.credit_event = asyncio.Event()
        self.finished = False
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        """在当前事件循环中启动异步转发协程。"""
        self.task = asyncio.create_task(self._run())

    def receive(self, frame_type: int, payload: bytes) -> None:
        """处理隧道服务端下发到本条流的控制帧或数据帧。"""
        if self.finished:
            return
        if frame_type == FRAME_DATA:
            self.req_queue.put_nowait(payload)
        elif frame_type == FRAME_END:
            self.req_queue.put_nowait(None)
        elif frame_type == FRAME_WINDOW:
            if len(payload) == 4:
                granted = struct.unpack("!I", payload)[0]
                self.send_credit += granted
                self.credit_event.set()
        elif frame_type == FRAME_RESET:
            self.abort()

    def abort(self) -> None:
        """中止本条流并唤醒可能阻塞的流控等待。"""
        self.finished = True
        self.credit_event.set()
        try:
            self.req_queue.put_nowait(None)
        except Exception:
            pass
        if self.task and not self.task.done():
            self.task.cancel()

    async def _iter_request_body(self):
        """异步生成请求体字节流，并在消费完每一块后及时归还 WINDOW 授信额度。"""
        while not self.finished:
            chunk = await self.req_queue.get()
            if chunk is None:
                break
            yield chunk
            # 告诉服务端本块上传数据已收到，可以继续发后续分块（防止大文件上传卡死）
            if len(chunk) > 0 and not self.finished:
                await self.send_frame(FRAME_WINDOW, self.stream_id, struct.pack("!I", len(chunk)))

    async def _run(self) -> None:
        """执行本地 HTTP 请求并将响应头与响应体分片回传给 hostc。"""
        try:
            # 本项目全为 HTTP REST API，遇到 WebSocket 升级请求直接礼貌拒绝
            if self.open_msg.get("websocket"):
                head_payload = json.dumps(
                    {"status": 501, "headers": [], "body": False},
                    ensure_ascii=False,
                ).encode("utf-8")
                await self.send_frame(FRAME_HEAD, self.stream_id, head_payload)
                return

            method = str(self.open_msg.get("method") or "GET").upper()
            path = str(self.open_msg.get("path") or "/")
            has_req_body = bool(self.open_msg.get("body"))
            headers = _prepare_local_headers(self.open_msg.get("headers") or [], self.public_url)
            content = self._iter_request_body() if has_req_body else None

            async with self.local_client.stream(method, path, headers=headers, content=content) as resp:
                status = resp.status_code
                has_resp_body = response_has_body(method, status)
                resp_headers = _prepare_public_headers(resp.headers.raw, self.public_url, self.local_port)

                head_payload = json.dumps(
                    {"status": status, "headers": resp_headers, "body": has_resp_body},
                    ensure_ascii=False,
                ).encode("utf-8")
                await self.send_frame(FRAME_HEAD, self.stream_id, head_payload)

                if not has_resp_body:
                    return

                # 必须使用 aiter_raw() 原样透传未经解压的字节，确保与响应头中的 Content-Length/Encoding 一致
                async for raw_chunk in resp.aiter_raw(chunk_size=MAX_CHUNK_BYTES):
                    if self.finished:
                        return
                    for offset in range(0, len(raw_chunk), MAX_CHUNK_BYTES):
                        part = raw_chunk[offset : offset + MAX_CHUNK_BYTES]
                        # 若发往公网的 256 KiB 窗口额度耗尽，等待服务端返回 WINDOW 帧后再继续发
                        while not self.finished and self.send_credit < len(part):
                            self.credit_event.clear()
                            await self.credit_event.wait()
                        if self.finished:
                            return
                        self.send_credit -= len(part)
                        await self.send_frame(FRAME_DATA, self.stream_id, part)

                if not self.finished:
                    await self.send_frame(FRAME_END, self.stream_id, b"")
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            if not self.finished:
                try:
                    await self.send_frame(
                        FRAME_RESET,
                        self.stream_id,
                        f"local server: {exc}".encode("utf-8", errors="replace"),
                    )
                except Exception:
                    pass
        finally:
            self.finished = True
            self.on_done(self.stream_id)


class HostcTunnelRunner:
    """独立线程运行 hostc v6 WebSocket 长连接与断线自动重连循环。"""

    def __init__(self, local_port: int = 8765, on_state_change: Callable[[str, str, str], None] | None = None) -> None:
        self.local_port = local_port
        self.on_state_change = on_state_change

        self.public_url = ""
        self._connect_url = ""
        self._token = ""

        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_async: asyncio.Event | None = None
        self._active_ws = None
        self._ready_event = threading.Event()
        self._start_ok = False
        self._start_error = ""
        self._intentional_stop = False

    def start(self, timeout: float = 15.0) -> tuple[bool, str, str]:
        """同步发起一次 hostc 隧道申请并等待首条 WebSocket 心跳握手通过。"""
        self._intentional_stop = False
        self._ready_event.clear()
        self._start_ok = False
        self._start_error = ""

        self._thread = threading.Thread(
            target=self._thread_entry,
            daemon=True,
            name="sp-hostc-tunnel",
        )
        self._thread.start()

        if not self._ready_event.wait(timeout=timeout):
            self._start_error = "连接内置外网节点超时，请检查网络后重试"
            self.stop()
            return False, "", self._start_error

        return self._start_ok, self.public_url, self._start_error

    def stop(self) -> None:
        """优雅关闭 WebSocket 连接（发送 4000 关闭码立刻释放公网 URL）并结束后台线程。"""
        self._intentional_stop = True
        loop = self._loop
        stop_ev = self._stop_async
        if loop and loop.is_running() and stop_ev:
            try:
                loop.call_soon_threadsafe(stop_ev.set)
            except RuntimeError:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)
        self._thread = None

    def _notify(self, status: str, url: str, error: str) -> None:
        """状态变更时回调通知外层 TunnelManager 同步更新状态。"""
        if self.on_state_change:
            self.on_state_change(status, url, error)

    def _thread_entry(self) -> None:
        """后台线程入口：创建独立的 asyncio 事件循环运行隧道协程。"""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._main_loop())
        finally:
            try:
                loop.close()
            except Exception:
                pass
            self._loop = None

    async def _main_loop(self) -> None:
        """申请隧道、维持心跳与自动重连主循环（换 Wi-Fi 在 10 分钟内保持原网址不变）。"""
        self._stop_async = asyncio.Event()

        # 1. 向 hostc.dev 申请一条全新公网 HTTPS 隧道
        try:
            async with httpx.AsyncClient(timeout=12.0) as api_client:
                resp = await api_client.post(
                    f"{HOSTC_SERVER}/api/tunnels",
                    headers={PROTOCOL_HEADER: PROTOCOL_VERSION},
                )
            if resp.status_code != 201:
                self._start_error = f"内置外网节点暂不可用（HTTP {resp.status_code}）"
                self._ready_event.set()
                return
            info = resp.json()
            self.public_url = str(info["url"]).rstrip("/")
            self._connect_url = str(info["connectUrl"])
            self._token = str(info["token"])
        except Exception as exc:
            self._start_error = f"无法连接内置外网节点：{exc}"
            self._ready_event.set()
            return

        # 2. 创建复用的本地回环 HTTP 客户端（trust_env=False 确保 127.0.0.1 绝对不走系统代理）
        local_client = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{self.local_port}",
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(connect=10.0, read=120.0, write=120.0, pool=10.0),
        )

        backoff = 1.0
        first_connect = True
        try:
            while not self._intentional_stop and not self._stop_async.is_set():
                streams: dict[int, _HttpStream] = {}
                ws_send_lock = asyncio.Lock()

                try:
                    async with websockets.connect(
                        self._connect_url,
                        additional_headers={
                            PROTOCOL_HEADER: PROTOCOL_VERSION,
                            "Authorization": f"Bearer {self._token}",
                        },
                        open_timeout=12.0,
                        max_size=2 * 1024 * 1024,
                        ping_interval=None,
                    ) as ws:
                        self._active_ws = ws
                        backoff = 1.0

                        async def send_frame(ftype: int, sid: int, payload: bytes = b"") -> None:
                            frame_bytes = encode_frame(ftype, sid, payload)
                            async with ws_send_lock:
                                await ws.send(frame_bytes)

                        # 发送首次心跳验证隧道端到端就绪
                        await ws.send("hostc:ping")
                        last_rx_at = time.monotonic()

                        if first_connect:
                            first_connect = False
                            self._start_ok = True
                            self._ready_event.set()
                        else:
                            self._notify("running", self.public_url, "")

                        async def heartbeat_task() -> None:
                            while not self._intentional_stop and not self._stop_async.is_set():
                                await asyncio.sleep(HEARTBEAT_INTERVAL)
                                if time.monotonic() - last_rx_at > HEARTBEAT_TIMEOUT:
                                    # 心跳超时（如电脑刚切换 Wi-Fi），主动断开以触发重连
                                    await ws.close(code=1001, reason="heartbeat timeout")
                                    return
                                async with ws_send_lock:
                                    await ws.send("hostc:ping")

                        async def stop_watcher() -> None:
                            await self._stop_async.wait()
                            # 用 4000 主动关闭码通知 hostc 立刻释放隧道资源
                            await ws.close(code=CLOSE_SHUTDOWN, reason="user stopped")

                        hb = asyncio.create_task(heartbeat_task())
                        sw = asyncio.create_task(stop_watcher())
                        try:
                            async for msg in ws:
                                last_rx_at = time.monotonic()
                                if isinstance(msg, str):
                                    # 文本帧仅用于 "hostc:pong" 心跳应答，直接忽略即可
                                    continue
                                ftype, sid, payload = decode_frame(msg)
                                if ftype == FRAME_OPEN:
                                    open_msg = json.loads(payload.decode("utf-8"))
                                    stream = _HttpStream(
                                        stream_id=sid,
                                        open_msg=open_msg,
                                        public_url=self.public_url,
                                        local_port=self.local_port,
                                        local_client=local_client,
                                        send_frame_cb=send_frame,
                                        on_done_cb=lambda done_id: streams.pop(done_id, None),
                                    )
                                    streams[sid] = stream
                                    stream.start()
                                else:
                                    stream = streams.get(sid)
                                    if stream is not None:
                                        stream.receive(ftype, payload)
                        finally:
                            hb.cancel()
                            sw.cancel()
                            for s in list(streams.values()):
                                s.abort()
                            streams.clear()
                            self._active_ws = None

                except ConnectionClosed as exc:
                    if self._intentional_stop or self._stop_async.is_set():
                        break
                    close_code = exc.rcvd.code if exc.rcvd else 0
                    if close_code == CLOSE_LIMIT_REACHED:
                        err = "内置临时外网通道已达到单次时长或流量上限，请重新点击开启。"
                        if first_connect:
                            self._start_error = err
                            self._ready_event.set()
                        else:
                            self._notify("error", "", err)
                        return
                    if close_code == CLOSE_REPLACED:
                        err = "当前外网通道已被新连接接管。"
                        self._notify("error", "", err)
                        return
                except Exception as exc:
                    if first_connect:
                        self._start_error = f"连接内置外网隧道失败：{exc}"
                        self._ready_event.set()
                        return

                if self._intentional_stop or self._stop_async.is_set():
                    break

                # 若首次连接都没成功，直接退出不再后台空转
                if first_connect:
                    if not self._start_error:
                        self._start_error = "内置外网通道未能建立连接"
                    self._ready_event.set()
                    return

                # 短暂断网（如笔记本切换 Wi-Fi）：指数退避等待重连（1s -> 2s -> 4s -> 10s）
                self._notify("starting", self.public_url, "")
                try:
                    await asyncio.wait_for(self._stop_async.wait(), timeout=backoff)
                    break
                except asyncio.TimeoutError:
                    backoff = min(backoff * 2, 10.0)
        finally:
            await local_client.aclose()
