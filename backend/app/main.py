"""
ScholarPilot FastAPI 主应用入口
采用单端口托管架构：
- 所有 /api/* 路由提供后端业务接口
- 其余路径直接返回前端编译产物 frontend/dist，方便 PC 浏览器与局域网安卓手机 PWA 直接访问
"""

import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import pairing
from app.preparation import run_worker
from app.auth import get_auth_state
from app.config import DATA_DIR, FRONTEND_DIST_DIR
from app.database import init_db
from app.logger import get_logger
from app.routers import (
    bot,
    dashboard,
    events,
    flashcards,
    focus,
    inbox,
    notes,
    phase4,
    preparation,
    radar,
    remote,
    schedule,
    scores,
    settings,
    spaces,
    studio,
)
from app.routers.remote import start_auto_tunnel_if_enabled
from app.scheduler import background_scheduler
from app.stream_bots import stream_bot_manager
from app.tunnel import tunnel_manager

logger = get_logger("main")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """应用启动生命周期钩子：初始化数据库、按需拉起外网随行与长连接、启动阶段 3 后台调度并在退出时清理。"""
    logger.info("ScholarPilot 后端正在启动，数据目录：%s", DATA_DIR)
    init_db()
    # 若用户设置了开机自启外网随行且已配置密码锁，则在后台异步拉起隧道
    start_auto_tunnel_if_enabled()
    # 自动恢复此前已开启的飞书 / 钉钉长连接机器人
    await stream_bot_manager.start_enabled_from_settings()
    # 启动阶段 3 后台定时巡检引擎（课前提醒、DDL 预警、早晚报、情报雷达）
    background_scheduler.start()
    stop = asyncio.Event()
    worker = asyncio.create_task(run_worker(stop))
    try:
        yield
    finally:
        logger.info("ScholarPilot 后端正在安全停止后台任务与隧道...")
        stop.set()
        await worker
        await stream_bot_manager.stop_all()
        await background_scheduler.stop()
        # 服务关闭时顺手清理托管的 cloudflared 子进程，避免孤儿进程残留
        tunnel_manager.stop()


app = FastAPI(
    title="ScholarPilot 学业副驾驶",
    version="0.1.0",
    description="个人日常信息整理、知识沉淀、课表日程提醒与 AI 辅助学习工作台",
    lifespan=lifespan,
)

# 允许可信来源跨域请求（覆盖本机开发端口、局域网 RFC1918 网段与 Cloudflare/hostc 外网隧道，拦截恶意第三方跨站）
_TRUSTED_ORIGIN_REGEX = (
    r"^https?://("
    r"localhost|127\.0\.0\.1|\[::1\]|"
    r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
    r"192\.168\.\d{1,3}\.\d{1,3}|"
    r"172\.(?:1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}|"
    r"[a-zA-Z0-9-]+\.trycloudflare\.com|"
    r"[a-zA-Z0-9-]+\.hostc\.app"
    r")(:\d+)?$"
)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=_TRUSTED_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# 全局外网访问密码锁拦截中间件：对非本机直连的 /api/* 请求强制校验会话 Cookie
@app.middleware("http")
async def remote_auth_middleware(request: Request, call_next):
    path = request.url.path
    # 仅拦截业务 API；前端静态页、白名单鉴权接口以及自带签名/Token 校验的微信/Webhook 回调放行
    auth_allowlist = {
        "/api/health",
        "/api/auth/status",
        "/api/auth/login",
        "/api/auth/logout",
        "/api/bot/wecom/callback",
        "/api/bot/wechat-mp/callback",
        "/api/bot/webhook",
        "/api/webhook/ingest",
    }
    if request.method != "OPTIONS" and path.startswith("/api/") and path not in auth_allowlist:
        state = get_auth_state(request)
        if state["auth_required"] and not state["authenticated"]:
            return JSONResponse(
                status_code=401,
                content={"detail": "请先输入个人访问口令解锁工作台", "code": "AUTH_REQUIRED"},
            )
    return await call_next(request)


# 注册阶段 1、阶段 2 与阶段 3 全部 API 路由
app.include_router(remote.router)
app.include_router(dashboard.router)
app.include_router(settings.router)
app.include_router(schedule.router)
app.include_router(events.router)
app.include_router(inbox.router)
app.include_router(notes.router)
app.include_router(spaces.router)
app.include_router(flashcards.router)
app.include_router(focus.router)
app.include_router(scores.router)
app.include_router(radar.router)
app.include_router(bot.router)
app.include_router(pairing.router)
app.include_router(preparation.router)
app.include_router(phase4.router)
app.include_router(studio.router)


@app.get("/api/health")
def health_check(request: Request):
    """健康检查接口，供启动脚本与运维脚本确认服务正常（未解锁的外网请求隐藏本地磁盘路径）。"""
    state = get_auth_state(request)
    payload = {
        "status": "ok",
        "service": "ScholarPilot",
        "frontend_built": (FRONTEND_DIST_DIR / "index.html").exists(),
    }
    if state["authenticated"]:
        payload["data_dir"] = str(DATA_DIR)
    return payload


# 当前端已编译生成 dist 目录时，启用静态资源托管与 SPA 路由兜底
assets_dir = FRONTEND_DIST_DIR / "assets"
if assets_dir.exists():
    app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")


@app.get("/{full_path:path}")
def serve_frontend(full_path: str):
    """
    托管前端单页应用（SPA）以及 PWA 所需的 manifest.json / icon.svg。
    注意：任何以 api/ 开头的未匹配路径必须返回 404，不能误返回 index.html。
    """
    if full_path.startswith("api/") or full_path == "api":
        raise HTTPException(status_code=404, detail="API 接口不存在")

    if not FRONTEND_DIST_DIR.exists():
        return {
            "message": "ScholarPilot 后端已就绪，但前端尚未构建。请在 frontend 目录运行 npm run build。",
            "health": "/api/health",
        }

    # 如果请求命中 frontend/dist 下的真实静态文件（如 manifest.json、icon.svg），直接返回该文件
    if full_path:
        candidate = (FRONTEND_DIST_DIR / full_path).resolve()
        # 防止目录穿越攻击，确保文件位于 FRONTEND_DIST_DIR 内部
        if candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIST_DIR.resolve())):
            return FileResponse(candidate)

    index_file = FRONTEND_DIST_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    raise HTTPException(status_code=404, detail="前端入口文件 index.html 不存在")
