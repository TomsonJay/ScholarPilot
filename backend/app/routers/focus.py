"""
ScholarPilot 阶段 2（方案 C）：智能学习排期、专注冲刺计时与 84 天打卡热力图路由
"""

from datetime import date, timedelta
from typing import Literal
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.ai_study import generate_study_plan
from app.database import db_session, now_iso, record_daily_activity
from app.routers.flashcards import calc_streak_days
from app.utils import calc_current_week, course_matches_week, enrich_event_row, get_app_settings_map

router = APIRouter(prefix="/api/focus", tags=["focus"])


class PlanRequestBody(BaseModel):
    """智能排期模式：chill=轻松保底(1.5h)，rush=冲刺模式(3h)。"""

    mode: Literal["chill", "rush"] = "chill"


class FocusSessionCreateBody(BaseModel):
    """记录一轮专注计时完成。"""

    task_title: str = Field(..., min_length=1, max_length=150)
    subject: str = Field(default="专注学习", max_length=40)
    duration_minutes: int = Field(..., ge=1, le=240)


@router.post("/plan")
async def create_smart_plan(body: PlanRequestBody):
    """
    综合今日课表、7 天内 DDL、到期闪卡与红点知识点，一键排出今晚可执行计划。
    """
    today = date.today()
    weekday_num = today.weekday() + 1

    with db_session() as conn:
        app_settings = get_app_settings_map(conn)
        cur_week = calc_current_week(app_settings.get("semester_start_date", ""), today)

        course_rows = conn.execute(
            "SELECT name, start_time, end_time, start_week, end_week, week_type FROM courses WHERE day_of_week = ? ORDER BY start_time ASC",
            (weekday_num,),
        ).fetchall()
        today_courses = [dict(r) for r in course_rows if course_matches_week(dict(r), cur_week)]

        ev_rows = conn.execute(
            "SELECT title, event_date, category, status FROM events WHERE status = 'todo' ORDER BY event_date ASC LIMIT 5"
        ).fetchall()
        urgent_events = [enrich_event_row(r) for r in ev_rows]

        due_cards_count = conn.execute(
            "SELECT COUNT(*) FROM flashcards WHERE due_date <= ?", (today.isoformat(),)
        ).fetchone()[0]

        weak_rows = conn.execute(
            "SELECT name, subject, mastery FROM knowledge_nodes WHERE mastery < 60 ORDER BY mastery ASC LIMIT 3"
        ).fetchall()
        weak_nodes = [dict(r) for r in weak_rows]

    # 先释放数据库连接，再异步生成计划（绝不占用 SQLite 连接等网络响应）
    with db_session() as conn:
        plan = await generate_study_plan(
            conn,
            mode=body.mode,
            context_data={
                "today_courses": today_courses,
                "urgent_events": urgent_events,
                "due_cards_count": due_cards_count,
                "weak_nodes": weak_nodes,
            },
        )
    return {"ok": True, **plan}


@router.post("/sessions")
def log_focus_session(body: FocusSessionCreateBody):
    """记录一次番茄专注完成，并同步累加今日学习活跃度。"""
    today_str = date.today().isoformat()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO focus_sessions (task_title, subject, duration_minutes, session_date, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (body.task_title.strip(), body.subject.strip() or "专注学习", body.duration_minutes, today_str, now_iso()),
        )
        record_daily_activity(conn, focus_minutes=body.duration_minutes)
        row = conn.execute("SELECT * FROM focus_sessions WHERE id = ?", (cur.lastrowid,)).fetchone()
    return {"ok": True, "session": dict(row)}


@router.get("/stats")
def get_focus_stats():
    """返回近 12 周（84 天）打卡热力图、本周专注总分钟、连续打卡天数与各科投入分布。"""
    today = date.today()
    start_day = today - timedelta(days=83)
    week_start = today - timedelta(days=today.weekday())

    with db_session() as conn:
        act_rows = conn.execute(
            "SELECT * FROM daily_activity WHERE activity_date >= ? ORDER BY activity_date ASC",
            (start_day.isoformat(),),
        ).fetchall()
        act_map = {r["activity_date"]: dict(r) for r in act_rows}

        week_focus_minutes = conn.execute(
            "SELECT COALESCE(SUM(focus_minutes), 0) FROM daily_activity WHERE activity_date >= ?",
            (week_start.isoformat(),),
        ).fetchone()[0]

        subj_rows = conn.execute(
            """
            SELECT subject, SUM(duration_minutes) AS minutes
            FROM focus_sessions
            GROUP BY subject
            ORDER BY minutes DESC
            """
        ).fetchall()

        recent_sessions = conn.execute(
            "SELECT * FROM focus_sessions ORDER BY id DESC LIMIT 8"
        ).fetchall()

        streak_days = calc_streak_days(conn)
        strong_nodes_count = conn.execute(
            "SELECT COUNT(*) FROM knowledge_nodes WHERE mastery >= 80"
        ).fetchone()[0]

    # 拼装连续 84 天的热力图数据（0=休息, 1/2/3=不同强度）
    heatmap = []
    for i in range(84):
        d = start_day + timedelta(days=i)
        ds = d.isoformat()
        rec = act_map.get(ds) or {"focus_minutes": 0, "cards_reviewed": 0, "quizzes_done": 0}
        score = rec["focus_minutes"] + rec["cards_reviewed"] * 2 + rec["quizzes_done"] * 10
        level = 0 if score == 0 else (1 if score < 30 else (2 if score < 60 else 3))
        heatmap.append(
            {
                "date": ds,
                "level": level,
                "focus_minutes": rec["focus_minutes"],
                "cards_reviewed": rec["cards_reviewed"],
                "quizzes_done": rec["quizzes_done"],
            }
        )

    total_subj_min = sum(r["minutes"] for r in subj_rows) or 1
    subject_distribution = [
        {
            "subject": r["subject"],
            "minutes": r["minutes"],
            "percent": round((r["minutes"] / total_subj_min) * 100),
        }
        for r in subj_rows
    ]

    return {
        "heatmap": heatmap,
        "week_focus_minutes": int(week_focus_minutes or 0),
        "streak_days": streak_days,
        "strong_nodes_count": strong_nodes_count,
        "subject_distribution": subject_distribution,
        "recent_sessions": [dict(r) for r in recent_sessions],
    }
