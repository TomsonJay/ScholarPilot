"""
ScholarPilot 全局路径与模型预设配置模块
负责统一管理 D 盘数据目录、默认应用设置、大模型厂商快捷预设以及局域网 IP 获取。
"""

from datetime import date, timedelta
import os
import socket
from pathlib import Path

# 1. 定位项目根目录（当前文件位于 backend/app/config.py，向上三级即项目根目录 D:\MovedWorkspace\ScholarPilot）
APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
PROJECT_ROOT = BACKEND_DIR.parent

# 2. 定义本地数据与笔记目录（全部存储在 D 盘项目目录下）
DATA_DIR = Path(os.environ.get("SCHOLARPILOT_DATA") or PROJECT_ROOT / "data").expanduser().resolve()
_port_file = PROJECT_ROOT / ".scholarpilot-port"
SERVER_PORT = int(os.getenv("SCHOLARPILOT_PORT") or (
    _port_file.read_text(encoding="utf-8-sig").strip() if _port_file.exists() else "8765"
))
if not 1 <= SERVER_PORT <= 65535:
    raise ValueError("端口号无效")
LAN_ENABLED = os.getenv("SCHOLARPILOT_LAN") == "1"
DB_PATH = DATA_DIR / "scholarpilot.db"
NOTES_DIR = DATA_DIR / "notes"
# 阶段 4：本地自动/手动快照存放目录（全部留在 D 盘，绝不占用 C 盘）
BACKUPS_DIR = DATA_DIR / "backups"
# 万能学习画布导出的可打印 Word 模拟卷与答案存档目录（留在 D 盘）
EXPORTS_DIR = DATA_DIR / "exports"

# 3. 定义前端编译产物目录（单端口托管时 FastAPI 直接读取这里的静态文件）
FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"

# 3.1 阶段 3：本机 D 盘预装的 Scrapling 透视引擎 Python 路径（支持环境变量覆盖）
SCRAPLING_PYTHON_PATH = Path(
    os.environ.get("SCRAPLING_PYTHON_PATH", r"D:\AntigravityTools\scrapling-venv\Scripts\python.exe")
)


def get_scrapling_python_path(settings: dict[str, str] | None = None) -> Path:
    """按优先级解析透视引擎 Python 路径：应用设置 > 环境变量 > 默认 D 盘路径。"""
    custom = ((settings or {}).get("scrapling_python_path") or "").strip()
    if custom:
        return Path(custom)
    env_path = (os.environ.get("SCRAPLING_PYTHON_PATH") or "").strip()
    if env_path:
        return Path(env_path)
    return SCRAPLING_PYTHON_PATH

# 4. 确保数据、笔记、备份快照与试卷导出目录在模块加载时即自动创建
DATA_DIR.mkdir(parents=True, exist_ok=True)
NOTES_DIR.mkdir(parents=True, exist_ok=True)
BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)


def default_semester_start_date() -> str:
    """
    计算默认的开学第一周周一日期。
    为了让新用户打开时直接处于“本学期第 1 周”，取本周一作为初始默认值，后续可在设置页自由修改。
    """
    today = date.today()
    # weekday() 返回 0(周一)~6(周日)，减去对应天数即可得到本周一
    monday = today - timedelta(days=today.weekday())
    return monday.isoformat()


# 5. 默认应用设置项（首次初始化数据库时写入）
DEFAULT_APP_SETTINGS: dict[str, str] = {
    "semester_start_date": default_semester_start_date(),
    "reminder_minutes_before": "15",
    "app_title": "ScholarPilot 学业副驾驶",
    "score_goal": "85",
    # 外网随行与个人访问密码锁默认配置（默认关闭，保护首次使用体验）
    "remote_auth_enabled": "0",
    "remote_password_hash": "",
    "remote_session_secret": "",
    "remote_tunnel_mode": "quick",
    "remote_tunnel_token": "",
    "remote_custom_url": "",
    "remote_auto_start": "0",
    # 阶段 3：AI 机器人与微信官方接入默认配置（名称、头像与性格完全由用户自定义）
    "bot_name": "AI 助手",
    "bot_avatar": "",
    "bot_persona": "你是用户的专属 AI 学业副驾驶。说话自然亲切、简明有条理，会主动帮用户记录日程/消息/笔记、查课表、盯网站和看实时行情。",
    "bot_webhook_token": "",
    "ingest_webhook_token": "",
    "wecom_corp_id": "",
    "wecom_agent_id": "",
    "wecom_corp_secret": "",
    "wecom_token": "",
    "wecom_encoding_aes_key": "",
    "wecom_api_base": "https://qyapi.weixin.qq.com",
    "wecom_default_touser": "@all",
    "wechat_mp_token": "",
    "wechat_mp_app_id": "",
    "wechat_mp_app_secret": "",
    # 阶段 3：主动推送与早晚报规则默认值
    "dnd_enabled": "1",
    "dnd_start": "23:00",
    "dnd_end": "07:30",
    "course_push_enabled": "1",
    "ddl_alert_days": "3,1,0",
    "digest_morning_enabled": "1",
    "digest_morning_time": "07:50",
    "digest_evening_enabled": "1",
    "digest_evening_time": "21:30",
    # 阶段 4：每周 AI 学业体检报告与自动本地快照默认值（无开机自启）
    "weekly_report_enabled": "1",
    "weekly_report_time": "20:30",
    "auto_backup_enabled": "1",
    "last_auto_backup_date": "",
    # 工程化升级：可自定义透视引擎路径 & 错过早晚报/周报窗口后当天开机自动补发
    "scrapling_python_path": "",
    "digest_catchup_enabled": "1",
}

# 6. 常用大模型厂商快捷预设（前端设置页点击快捷按钮时自动填充 Base URL 与推荐模型）
PROVIDER_PRESETS: dict[str, dict] = {
    "deepseek": {
        "provider": "deepseek",
        "name": "DeepSeek 官方",
        "base_url": "https://api.deepseek.com/v1",
        "models": ["deepseek-flash", "deepseek-v4-pro", "deepseek-chat"],
        "default_model": "deepseek-flash",
        "supports_vision": True,
        "description": "DeepSeek-V4.1-Flash（API 名 deepseek-flash）原生支持识图与超长上下文，日常整理、拍课表截图导入首选",
        "key_help_url": "https://platform.deepseek.com/api_keys",
    },
    "gemini": {
        "provider": "gemini",
        "name": "Google Gemini 官方",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "models": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
        "default_model": "gemini-2.5-flash",
        "supports_vision": True,
        "description": "原生支持图片识别（可直接拍课表截图导入），可在 Google AI Studio 免费申请 Key",
        "key_help_url": "https://aistudio.google.com/apikey",
    },
    "openai_compatible": {
        "provider": "openai_compatible",
        "name": "OpenAI 兼容 / 中转站（Kimi / 智谱 / 硅基流动等）",
        "base_url": "https://api.openai.com/v1",
        "models": ["gpt-4o-mini", "gpt-4o", "moonshot-v1-8k", "glm-4-flash"],
        "default_model": "gpt-4o-mini",
        "supports_vision": True,
        "description": "兼容所有标准 OpenAI /v1/chat/completions 接口的官方或中转服务",
        "key_help_url": "",
    },
}


def get_local_lan_ips() -> list[str]:
    """
    获取当前电脑在局域网中的 IPv4 地址列表（用于手机同 Wi-Fi 访问）。
    通过 UDP 虚拟连接（不会真正发出网络包）与主机名解析两种方式结合提取，并过滤回环地址。
    """
    if not LAN_ENABLED:
        return []
    ips: list[str] = []

    # 方法一：通过创建 UDP socket 探测默认出网网卡的局域网 IP
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.5)
        sock.connect(("8.8.8.8", 80))
        primary_ip = sock.getsockname()[0]
        sock.close()
        if primary_ip and not primary_ip.startswith("127.") and primary_ip not in ips:
            ips.append(primary_ip)
    except OSError:
        pass

    # 方法二：遍历本机所有解析出来的 IPv4 地址，补充多网卡或虚拟局域网 IP
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            # 过滤 127.x.x.x 回环地址和 169.254.x.x 链路本地无效地址
            if ip and not ip.startswith("127.") and not ip.startswith("169.254.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass

    return ips


def note_path(value: str) -> Path:
    """Resolve old absolute names and portable references only inside this profile."""
    leaf = Path(value.replace("\\", "/")).name
    target = (NOTES_DIR / leaf).resolve()
    if not leaf or target.parent != NOTES_DIR.resolve() or target.suffix.lower() != ".md":
        raise ValueError("无效笔记路径")
    return target
