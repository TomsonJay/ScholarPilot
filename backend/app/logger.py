"""
ScholarPilot 统一日志系统（黑匣子）
职责：
1. 将运行日志按大小自动轮转写入 D 盘 data/app.log（UTF-8，最多保留 3 份 5MB 历史），绝不占用 C 盘；
2. 同时输出精简控制台日志，避免重复添加 Handler 导致刷屏；
3. 为调度器、雷达、LLM 账本、备份与鉴权拦截提供统一可追溯的日志记录器。
"""

import logging
from logging.handlers import RotatingFileHandler
import sys

from app.config import DATA_DIR

# 统一日志格式：时间 | 级别 | 模块名 | 内容
_LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_ROOT_LOGGER_NAME = "scholarpilot"
_CONFIGURED = False


def _ensure_root_logger() -> logging.Logger:
    """初始化并返回 ScholarPilot 根日志记录器（幂等，防止重复挂载 Handler）。"""
    global _CONFIGURED
    root = logging.getLogger(_ROOT_LOGGER_NAME)
    if _CONFIGURED and root.handlers:
        return root

    root.setLevel(logging.INFO)
    root.propagate = False
    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    # 1. 确保 D 盘日志目录存在并挂载按体积轮转的文件日志（5MB × 3 份）
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        log_path = DATA_DIR / "app.log"
        file_handler = RotatingFileHandler(
            str(log_path),
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
    except OSError:
        pass

    # 2. 挂载标准输出流，方便开发或后台 stdout 重定向查看
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(logging.INFO)
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    _CONFIGURED = True
    return root


def get_logger(name: str = "app") -> logging.Logger:
    """获取带有统一配置的模块子日志记录器。"""
    _ensure_root_logger()
    clean = (name or "app").strip()
    if clean.startswith(_ROOT_LOGGER_NAME + ".") or clean == _ROOT_LOGGER_NAME:
        return logging.getLogger(clean)
    return logging.getLogger(f"{_ROOT_LOGGER_NAME}.{clean}")
