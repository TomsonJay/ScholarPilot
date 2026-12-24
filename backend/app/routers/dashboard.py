"""
ScholarPilot 今日驾驶舱聚合接口
一次请求返回首页所需的今日课表、重大事件倒计时、最近收集箱动态、全局统计与模型就绪状态。
"""

from datetime import date, datetime
from fastapi import APIRouter

from app.database import db_session
from app.routers.flashcards import calc_streak_days
from app.routers.inbox import serialize_inbox_row
from app.utils import (
    WEEKDAY_CN,
    calc_course_time_status,
    calc_current_week,
    course_matches_week,
    enrich_event_row,
    get_app_settings_map,
)

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def get_dashboard():
    """聚合返回今日驾驶舱全部状态，减少前端并发请求开销。"""
    today = date.today()
    now_dt = datetime.now()
    weekday_num = today.weekday() + 1  # 1=周一 ... 7=周日
    weekday_cn = WEEKDAY_CN[today.weekday()]

    with db_session() as conn:
        app_settings = get_app_settings_map(conn)
        semester_start = app_settings.get("semester_start_date", "")
        reminder_minutes = int(app_settings.get("reminder_minutes_before", "15"))
        current_week = calc_current_week(semester_start, today)

        # 1. 查询今日课程，按当前周次和单双周过滤，并标注实时状态
        course_rows = conn.execute(
            "SELECT * FROM courses WHERE day_of_week = ? ORDER BY start_time ASC, id ASC",
            (weekday_num,),
        ).fetchall()
        today_courses = []
        for r in course_rows:
            c = dict(r)
            if course_matches_week(c, current_week):
                c["time_status"] = calc_course_time_status(c["start_time"], c["end_time"], now_dt)
                today_courses.append(c)

        # 2. 查询所有未完成重大事件（首页展示前 8 条，同时统计 7 天内紧急数量）
        todo_event_rows = conn.execute(
            "SELECT * FROM events WHERE status = 'todo' ORDER BY event_date ASC, id DESC"
        ).fetchall()
        all_todo_events = [enrich_event_row(r) for r in todo_event_rows]
        urgent_events_count = sum(1 for e in all_todo_events if e["days_left"] <= 7)

        # 2.5 查询今日的全部日程事件（用于首页“今日日程”与课程合并展示）
        today_event_rows = conn.execute(
            "SELECT * FROM events WHERE substr(event_date, 1, 10) = ? ORDER BY event_date ASC, id ASC",
            (today.isoformat(),),
        ).fetchall()
        today_events = [enrich_event_row(r) for r in today_event_rows]

        # 3. 查询最近 5 条未归档收集箱条目
        inbox_rows = conn.execute(
            "SELECT * FROM inbox_items WHERE is_archived = 0 ORDER BY id DESC LIMIT 5"
        ).fetchall()
        recent_inbox = [serialize_inbox_row(r) for r in inbox_rows]

        # 4. 统计全局数量
        total_inbox_active = conn.execute(
            "SELECT COUNT(*) FROM inbox_items WHERE is_archived = 0"
        ).fetchone()[0]
        total_notes = conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
        total_courses = conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0]
        due_cards_count = conn.execute(
            "SELECT COUNT(*) FROM flashcards WHERE due_date <= ?", (today.isoformat(),)
        ).fetchone()[0]
        total_spaces = conn.execute("SELECT COUNT(*) FROM learning_spaces").fetchone()[0]
        total_scores = conn.execute("SELECT COUNT(*) FROM exam_scores").fetchone()[0]
        radar_sources_count = conn.execute("SELECT COUNT(*) FROM radar_sources WHERE is_enabled = 1").fetchone()[0]
        unread_radar_count = conn.execute("SELECT COUNT(*) FROM radar_items WHERE is_read = 0").fetchone()[0]
        push_channels_count = conn.execute("SELECT COUNT(*) FROM push_channels WHERE is_enabled = 1").fetchone()[0]
        streak_days = calc_streak_days(conn)

        # 5. 检查是否已配置可用大模型 API Key
        active_llm_rows = conn.execute(
            "SELECT name, provider, model_name, supports_vision FROM llm_profiles WHERE is_active = 1 AND TRIM(api_key) != ''"
        ).fetchall()
        active_models = [dict(r) for r in active_llm_rows]

    return {
        "today_date": today.isoformat(),
        "weekday_num": weekday_num,
        "weekday_cn": weekday_cn,
        "current_week": current_week,
        "semester_start_date": semester_start,
        "reminder_minutes_before": reminder_minutes,
        "app_title": app_settings.get("app_title", "ScholarPilot 学业副驾驶"),
        "today_courses": today_courses,
        "today_events": today_events,
        "upcoming_events": all_todo_events[:8],
        "recent_inbox": recent_inbox,
        "stats": {
            "today_courses_count": len(today_courses),
            "today_events_count": len(today_events),
            "total_courses_count": total_courses,
            "todo_events_count": len(all_todo_events),
            "urgent_events_count": urgent_events_count,
            "active_inbox_count": total_inbox_active,
            "notes_count": total_notes,
            "due_cards_count": due_cards_count,
            "streak_days": streak_days,
            "spaces_count": total_spaces,
            "scores_count": total_scores,
            "radar_sources_count": radar_sources_count,
            "unread_radar_count": unread_radar_count,
            "push_channels_count": push_channels_count,
        },
        "llm_ready": len(active_models) > 0,
        "active_models": active_models,
    }
