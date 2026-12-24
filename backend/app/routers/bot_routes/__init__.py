"""
ScholarPilot 机器人与推送模块化路由包
将原 1,400+ 行的 bot.py 拆分为：
- common.py：共享校验模型、密钥加密配置读写与脱敏辅助
- chat.py：机器人配置、头像与网页端同步/SSE 流式聊天
- channels.py：企微、微信测试号、飞书/钉钉长连接、快捷向导与通用 Webhook
- notifications.py：主动推送通道、早晚报规则、快捷投喂与备份导出
"""

from fastapi import APIRouter

from app.routers.bot_routes.channels import router as channels_router
from app.routers.bot_routes.chat import router as chat_router
from app.routers.bot_routes.notifications import router as notifications_router

router = APIRouter(prefix="/api", tags=["bot-and-notifications"])
router.include_router(chat_router)
router.include_router(channels_router)
router.include_router(notifications_router)
