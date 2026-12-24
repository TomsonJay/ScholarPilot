"""
ScholarPilot 外网随行与个人访问密码锁路由
提供：
1. /api/auth/*：登录解锁、退出锁定与当前鉴权状态查询
2. /api/remote/*：个人访问口令管理、Cloudflare Tunnel 一键启停、固定域名配置与二维码生成
"""

import threading
from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from app.auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    create_session_token,
    ensure_session_secret,
    get_auth_state,
    get_client_ip,
    hash_password,
    is_https_request,
    is_local_direct,
    login_rate_limiter,
    rotate_session_secret,
    verify_password,
)
from app.config import LAN_ENABLED, SERVER_PORT, get_local_lan_ips
from app.database import db_session, now_iso
from app.qr_svg import generate_qr_svg
from app.tunnel import tunnel_manager
from app.utils import get_app_settings_map, mask_api_key, upsert_app_settings

router = APIRouter(prefix="/api", tags=["remote"])


class AuthLoginBody(BaseModel):
    """外网访问口令登录请求体。"""

    password: str = Field(..., min_length=1, max_length=128)


class RemoteAuthUpdateBody(BaseModel):
    """开启/关闭/修改个人访问口令请求体。"""

    enabled: bool
    password: str | None = Field(default=None, max_length=128)
    current_password: str | None = Field(default=None, max_length=128)


class RemoteConfigUpdateBody(BaseModel):
    """更新外网隧道模式与自启动配置请求体。"""

    tunnel_mode: str | None = Field(default=None, pattern="^(quick|named)$")
    tunnel_token: str | None = Field(default=None, max_length=2048)
    custom_url: str | None = Field(default=None, max_length=300)
    auto_start: bool | None = None
    clear_token: bool = False


class RemoteStartBody(BaseModel):
    """一键开启外网随行时的可选参数覆盖。"""

    tunnel_mode: str | None = Field(default=None, pattern="^(quick|named)$")
    tunnel_token: str | None = Field(default=None, max_length=2048)
    custom_url: str | None = Field(default=None, max_length=300)


def _save_settings(conn, updates: dict[str, str]) -> None:
    """原子写入多条 app_settings 配置键值（敏感密钥自动加密）。"""
    upsert_app_settings(conn, updates, ts=now_iso())


def _build_remote_status_payload(request: Request) -> dict:
    """组装返回给前端设置页的完整外网随行与密码锁状态。"""
    with db_session() as conn:
        settings = get_app_settings_map(conn)

    auth_enabled = (
        settings.get("remote_auth_enabled", "0") == "1"
        and bool(settings.get("remote_password_hash", "").strip())
    )
    has_password = bool(settings.get("remote_password_hash", "").strip())
    tunnel_mode = "named" if settings.get("remote_tunnel_mode") == "named" else "quick"
    raw_token = settings.get("remote_tunnel_token", "").strip()
    custom_url = settings.get("remote_custom_url", "").strip()
    auto_start = settings.get("remote_auto_start", "0") == "1"

    tunnel_state = tunnel_manager.get_status()
    public_url = tunnel_state.get("public_url", "")
    qr_svg = ""
    if tunnel_state.get("status") == "running" and public_url:
        try:
            qr_svg = generate_qr_svg(public_url)
        except ValueError:
            qr_svg = ""

    lan_urls = [f"http://{ip}:{SERVER_PORT}" for ip in get_local_lan_ips()]
    return {
        "auth_enabled": auth_enabled,
        "has_password": has_password,
        "is_local": is_local_direct(request),
        "tunnel_mode": tunnel_mode,
        "has_tunnel_token": bool(raw_token),
        "masked_tunnel_token": mask_api_key(raw_token) if raw_token else "",
        "custom_url": custom_url,
        "auto_start": auto_start,
        "tunnel": tunnel_state,
        "qr_svg": qr_svg,
        "lan_urls": lan_urls,
    }


def start_auto_tunnel_if_enabled() -> None:
    """应用启动时若用户勾选了自动开启且已启用密码锁，则在后台自动拉起外网隧道。"""
    with db_session() as conn:
        settings = get_app_settings_map(conn)

    if settings.get("remote_auto_start") != "1":
        return
    if settings.get("remote_auth_enabled") != "1" or not settings.get("remote_password_hash", "").strip():
        return

    mode = "named" if settings.get("remote_tunnel_mode") == "named" else "quick"
    token = settings.get("remote_tunnel_token", "").strip()
    custom_url = settings.get("remote_custom_url", "").strip()
    if mode == "named" and (not token or not custom_url):
        return

    # 放到守护线程执行，避免 Cloudflare 网络握手拖慢 FastAPI 启动
    threading.Thread(
        target=tunnel_manager.start,
        kwargs={"mode": mode, "token": token, "custom_url": custom_url},
        daemon=True,
        name="sp-auto-tunnel",
    ).start()


# ========================
# 一、登录解锁与状态查询
# ========================


@router.get("/auth/status")
def auth_status(request: Request):
    """查询当前访问是否处于锁定状态（前端首屏拦截依据）。"""
    return get_auth_state(request)


@router.post("/auth/login")
def auth_login(body: AuthLoginBody, request: Request, response: Response):
    """验证个人访问口令并下发 HttpOnly 签名 Cookie（30 天免重复输入）。"""
    client_ip = get_client_ip(request)
    blocked, wait_seconds = login_rate_limiter.is_blocked(client_ip)
    if blocked:
        raise HTTPException(
            status_code=429,
            detail=f"尝试次数过多，请 {wait_seconds} 秒后再试",
        )

    with db_session() as conn:
        settings = get_app_settings_map(conn)
        stored_hash = settings.get("remote_password_hash", "").strip()
        if not verify_password(body.password.strip(), stored_hash):
            login_rate_limiter.record_failure(client_ip)
            raise HTTPException(status_code=401, detail="访问口令不正确，请重新输入")

        login_rate_limiter.reset(client_ip)
        secret = ensure_session_secret(conn)

    token = create_session_token(secret, SESSION_TTL_SECONDS)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_https_request(request),
        path="/",
    )
    return {"ok": True}


@router.post("/auth/logout")
def auth_logout(response: Response):
    """清除当前浏览器会话 Cookie，重新锁定页面。"""
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True}


# ========================
# 二、外网随行与密码锁管理
# ========================


@router.get("/remote/status")
def get_remote_status(request: Request):
    """获取外网随行通道、访问密码锁、二维码和局域网地址状态。"""
    return _build_remote_status_payload(request)


@router.put("/remote/auth")
def update_remote_auth(body: RemoteAuthUpdateBody, request: Request, response: Response):
    """开启、关闭或修改个人访问口令。"""
    tunnel_state = tunnel_manager.get_status()

    with db_session() as conn:
        settings = get_app_settings_map(conn)
        existing_hash = settings.get("remote_password_hash", "").strip()
        is_local = is_local_direct(request)

        # 关闭密码锁前，必须先停掉外网通道，杜绝未鉴权暴露到公网
        if not body.enabled:
            if LAN_ENABLED:
                raise HTTPException(status_code=400, detail="切回仅本机模式后才能关闭访问口令")
            if tunnel_state.get("status") in ("running", "starting"):
                raise HTTPException(status_code=400, detail="请先关闭外网随行通道，再关闭访问密码锁！")
            _save_settings(conn, {"remote_auth_enabled": "0"})
            return _build_remote_status_payload(request)

        new_password = (body.password or "").strip()
        # 如果是在外网环境修改已有口令，需先校验旧口令
        if not is_local and existing_hash and new_password:
            if not verify_password((body.current_password or "").strip(), existing_hash):
                raise HTTPException(status_code=400, detail="修改口令时请先输入正确的当前口令")

        updates: dict[str, str] = {"remote_auth_enabled": "1"}
        rotated_secret = ""
        if new_password:
            if len(new_password) < 4:
                raise HTTPException(status_code=400, detail="访问口令至少需要 4 位字符")
            updates["remote_password_hash"] = hash_password(new_password)
            _save_settings(conn, updates)
            # 修改密码后立即轮换会话密钥，踢出旧设备会话
            rotated_secret = rotate_session_secret(conn)
        else:
            if not existing_hash:
                raise HTTPException(status_code=400, detail="首次开启请先设置至少 4 位访问口令")
            _save_settings(conn, updates)
            ensure_session_secret(conn)

    # 若用户是在外网已登录状态下改密码，顺手给自己续签新 Cookie，避免当场把自己踢锁
    if rotated_secret and not is_local_direct(request):
        new_token = create_session_token(rotated_secret, SESSION_TTL_SECONDS)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=new_token,
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=is_https_request(request),
            path="/",
        )

    return _build_remote_status_payload(request)


@router.put("/remote/config")
def update_remote_config(body: RemoteConfigUpdateBody, request: Request):
    """保存外网隧道模式（临时免费 / 固定域名）、Token 和开机自启偏好。"""
    updates: dict[str, str] = {}
    if body.tunnel_mode is not None:
        updates["remote_tunnel_mode"] = body.tunnel_mode
    if body.clear_token:
        updates["remote_tunnel_token"] = ""
    elif body.tunnel_token is not None and body.tunnel_token.strip():
        updates["remote_tunnel_token"] = body.tunnel_token.strip()
    if body.custom_url is not None:
        updates["remote_custom_url"] = body.custom_url.strip().rstrip("/")
    if body.auto_start is not None:
        updates["remote_auto_start"] = "1" if body.auto_start else "0"

    if updates:
        with db_session() as conn:
            _save_settings(conn, updates)

    return _build_remote_status_payload(request)


@router.post("/remote/start")
def start_remote_tunnel(request: Request, body: RemoteStartBody | None = None):
    """一键开启 Cloudflare 外网随行通道（强制要求已启用个人访问密码锁）。"""
    with db_session() as conn:
        settings = get_app_settings_map(conn)

        # 安全底线：必须先设置并启用个人密码锁，绝不允许裸奔暴露数据库与大模型 Key
        auth_enabled = (
            settings.get("remote_auth_enabled", "0") == "1"
            and bool(settings.get("remote_password_hash", "").strip())
        )
        if not auth_enabled:
            raise HTTPException(
                status_code=400,
                detail="为了保护你的笔记和 API Key，开启外网随行前请先设置访问口令！",
            )

        # 若请求顺带提交了新的模式或固定域名配置，一并保存后再启动
        if body is not None:
            updates: dict[str, str] = {}
            if body.tunnel_mode is not None:
                updates["remote_tunnel_mode"] = body.tunnel_mode
            if body.tunnel_token is not None and body.tunnel_token.strip():
                updates["remote_tunnel_token"] = body.tunnel_token.strip()
            if body.custom_url is not None:
                updates["remote_custom_url"] = body.custom_url.strip().rstrip("/")
            if updates:
                _save_settings(conn, updates)
                settings = get_app_settings_map(conn)

    mode = "named" if settings.get("remote_tunnel_mode") == "named" else "quick"
    token = settings.get("remote_tunnel_token", "").strip()
    custom_url = settings.get("remote_custom_url", "").strip()
    if mode == "named" and (not token or not custom_url):
        raise HTTPException(
            status_code=400,
            detail="固定域名模式需要填写 Cloudflare Tunnel Token 和固定访问网址",
        )

    tunnel_manager.start(mode=mode, token=token, custom_url=custom_url)
    return _build_remote_status_payload(request)


@router.post("/remote/stop")
def stop_remote_tunnel(request: Request):
    """关闭外网随行通道。"""
    tunnel_manager.stop()
    return _build_remote_status_payload(request)


@router.get("/remote/qr")
def get_remote_qr(url: str = Query(..., min_length=5, max_length=300)):
    """为当前有效的局域网地址或外网随行地址（含直达聊天入口 /?tab=bot）生成离线 SVG 二维码。"""
    target = url.strip().rstrip("/")
    allowed_urls: set[str] = set()
    for ip in get_local_lan_ips():
        base = f"http://{ip}:{SERVER_PORT}"
        allowed_urls.add(base)
        allowed_urls.add(f"{base}/?tab=bot")

    public_url = (tunnel_manager.get_status().get("public_url") or "").strip().rstrip("/")
    if public_url:
        allowed_urls.add(public_url)
        allowed_urls.add(f"{public_url}/?tab=bot")

    # 只允许为当前服务自己的有效地址生码，避免接口被滥用成任意二维码生成器
    if target not in allowed_urls:
        raise HTTPException(status_code=400, detail="仅允许为当前有效访问地址生成二维码")

    try:
        qr_svg = generate_qr_svg(target)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "url": target, "qr_svg": qr_svg}
