"""
ScholarPilot 阶段 3：AI 双向机器人 + 全渠道主动推送 + 快捷投喂 + 数据备份路由门面
实际路由已按职责拆分至 app/routers/bot_routes/（chat / channels / notifications），
本文件保留 router 导出以保证 main.py 与既有引用 100% 兼容。
"""

from app.routers.bot_routes import router  # noqa: F401
