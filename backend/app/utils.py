"""
ScholarPilot 通用日期、周次与日程倒计时计算工具
统一提供给课表、日程、今日驾驶舱三个模块复用，避免计算口径不一致。
"""

from datetime import date, datetime, timedelta
import re
import sqlite3
from typing import Any

from app.security import decrypt_setting_value, encrypt_setting_value

WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def get_app_settings_map(conn: sqlite3.Connection) -> dict[str, str]:
    """读取 app_settings 表的所有配置并转成普通字典（对本地加密存储的敏感字段自动透明解密）。"""
    rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
    return {row["key"]: decrypt_setting_value(row["key"], row["value"]) for row in rows}


def upsert_app_settings(conn: sqlite3.Connection, updates: dict[str, str], ts: str | None = None) -> None:
    """批量写入或更新 app_settings 配置（敏感凭据自动走本地加密再落库）。"""
    if not updates:
        return
    stamp = ts or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for k, v in updates.items():
        stored_val = encrypt_setting_value(k, str(v))
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (k, stored_val, stamp),
        )


def get_semester_start_monday(semester_start_date: str, fallback_date: date | None = None) -> date:
    """
    获取学期第 1 周周一对应的日期：
    - 若配置的开学日期有效，则自动对齐到所在周的周一；
    - 若未配置或格式非法，则回退到目标日期（默认今天）所在周的周一。
    """
    ref_day = fallback_date or date.today()
    try:
        # 只取前 10 位 YYYY-MM-DD 解析开学基准日
        parsed_day = date.fromisoformat(semester_start_date.strip()[:10])
    except ValueError:
        parsed_day = ref_day
    # weekday() 返回 0=周一 .. 6=周日，减去偏移量对齐到周一
    return parsed_day - timedelta(days=parsed_day.weekday())


def calc_current_week(semester_start_date: str, target_date: date | None = None) -> int:
    """
    根据开学第一周周一日期，计算目标日期处于第几教学周（最小返回 1）。
    """
    ref_day = target_date or date.today()
    try:
        # 解析配置的开学日期并对齐到所在周周一
        start_day = date.fromisoformat(semester_start_date.strip()[:10])
    except ValueError:
        return 1
    start_monday = start_day - timedelta(days=start_day.weekday())
    diff_days = (ref_day - start_monday).days
    if diff_days < 0:
        return 1
    return (diff_days // 7) + 1


def get_week_dates(semester_start_date: str, week_num: int) -> list[str]:
    """
    计算指定教学周（第 week_num 周，最小按 1 处理）周一到周日的 7 天日期字符串列表（YYYY-MM-DD）。
    """
    safe_week = max(1, int(week_num))
    # 先拿到第 1 周周一基准日，再按周次向后推算
    first_monday = get_semester_start_monday(semester_start_date)
    week_monday = first_monday + timedelta(days=(safe_week - 1) * 7)
    return [(week_monday + timedelta(days=i)).isoformat() for i in range(7)]


def parse_event_datetime(raw_date: str) -> tuple[date | None, str]:
    """
    解析日程日期时间字符串（兼容 YYYY-MM-DD、YYYY-MM-DD HH:MM、YYYY-MM-DDTHH:MM 等格式）：
    - 返回 (日期对象或 None, 规范化的 "HH:MM" 或空字符串)。
    """
    text = (raw_date or "").strip()
    if len(text) < 10:
        return None, ""
    try:
        # 解析前 10 位作为日期部分
        target_day = date.fromisoformat(text[:10])
    except ValueError:
        return None, ""

    time_part = ""
    # 从日期后方匹配空格或 T 分隔的时、分
    match = re.search(r"[ T](\d{1,2}):(\d{2})", text[10:])
    if match:
        hh = int(match.group(1))
        mm = int(match.group(2))
        # 校验小时与分钟在合法 24 小时制范围内
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            time_part = f"{hh:02d}:{mm:02d}"
    return target_day, time_part


def normalize_event_date(raw_date: str) -> str:
    """
    将用户提交的日程日期时间统一规范化：
    - 带有效时分时输出 "YYYY-MM-DD HH:MM"；
    - 仅含日期时输出 "YYYY-MM-DD"；
    - 无法解析时保留去除首尾空白后的原串。
    """
    target_day, time_part = parse_event_datetime(raw_date)
    if target_day is None:
        return (raw_date or "").strip()
    if time_part:
        return f"{target_day.isoformat()} {time_part}"
    return target_day.isoformat()


def course_matches_week(course: dict[str, Any], week_num: int) -> bool:
    """判断某门课程在指定教学周是否需要上课（同时校验起止周与单双周）。"""
    if week_num < int(course["start_week"]) or week_num > int(course["end_week"]):
        return False
    week_type = course.get("week_type") or "all"
    if week_type == "odd" and week_num % 2 == 0:
        return False
    if week_type == "even" and week_num % 2 == 1:
        return False
    return True


def enrich_event_row(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    """
    为事件记录补充倒计时天数（days_left）、紧急程度标签（urgency）以及拆分后的日期/时间/星期字段：
    - overdue：已逾期（days_left < 0）
    - urgent：3 天内到期（0 <= days_left <= 3）
    - soon：7 天内到期（4 <= days_left <= 7）
    - normal：7 天以上
    """
    item = dict(row)
    today = date.today()
    days_left = 9999
    # 拆解日期与时分，供日程表按周/星期几及时间轴排序展示
    target_day, event_time = parse_event_datetime(str(item.get("event_date") or ""))
    if target_day is not None:
        days_left = (target_day - today).days

    item["event_day"] = target_day.isoformat() if target_day else ""
    item["event_time"] = event_time
    item["day_of_week"] = (target_day.weekday() + 1) if target_day else None
    item["days_left"] = days_left
    if item.get("status") == "done":
        item["urgency"] = "done"
    elif days_left < 0:
        item["urgency"] = "overdue"
    elif days_left <= 3:
        item["urgency"] = "urgent"
    elif days_left <= 7:
        item["urgency"] = "soon"
    else:
        item["urgency"] = "normal"
    return item


def mask_api_key(raw_key: str) -> str:
    """将 API Key 脱敏显示（仅保留前 4 位与后 4 位），防止前端界面直接暴露完整密钥。"""
    key = (raw_key or "").strip()
    if not key:
        return ""
    if len(key) <= 10:
        return key[:2] + "****" + key[-2:]
    return key[:5] + "••••••••" + key[-4:]


def calc_course_time_status(start_time: str, end_time: str, now_dt: datetime | None = None) -> str:
    """判断今日某节课的实时状态：upcoming（未开始）/ ongoing（上课中）/ finished（已下课）。"""
    now_str = (now_dt or datetime.now()).strftime("%H:%M")
    if now_str < start_time:
        return "upcoming"
    if start_time <= now_str <= end_time:
        return "ongoing"
    return "finished"
