"""
ScholarPilot 课表管理与 AI 识课表路由
支持单条增删改、按教学周筛选、以及用 AI 从文字或截图中识别并批量导入课程。
"""

from fastapi import APIRouter, HTTPException, Query

from app.ai_analyzer import parse_courses_from_text_or_image
from app.database import db_session, now_iso
from app.llm_client import LLMError
from app.search_engine import delete_search_doc, upsert_search_doc
from app.schemas import (
    CourseBatchCreate,
    CourseCreate,
    CourseImportImageRequest,
    CourseImportTextRequest,
    CourseUpdate,
)
from app.utils import (
    calc_current_week,
    course_matches_week,
    enrich_event_row,
    get_app_settings_map,
    get_week_dates,
)

router = APIRouter(prefix="/api/schedule", tags=["schedule"])


@router.get("")
def list_courses(week: int | None = Query(default=None, ge=1, le=52)):
    """
    获取日程表聚合数据：
    - 返回全部课程（含在指定周是否上课 active_in_week）；
    - 同时计算指定周周一到周日的真实日期 week_dates，并聚合该周内的所有大事日程 events。
    """
    with db_session() as conn:
        app_settings = get_app_settings_map(conn)
        semester_start = app_settings.get("semester_start_date", "")
        current_week = calc_current_week(semester_start)
        view_week = week or current_week
        # 计算当前查看周次周一~周日的 7 天日期字符串
        week_dates = get_week_dates(semester_start, view_week)

        rows = conn.execute(
            "SELECT * FROM courses ORDER BY day_of_week ASC, start_time ASC, id ASC"
        ).fetchall()

        courses = []
        for row in rows:
            item = dict(row)
            item["active_in_week"] = course_matches_week(item, view_week)
            courses.append(item)

        # 查询落在当前查看周次日期范围内的所有日程事件（含带时分与全天事件）
        event_rows = conn.execute(
            """
            SELECT * FROM events
            WHERE substr(event_date, 1, 10) >= ? AND substr(event_date, 1, 10) <= ?
            ORDER BY event_date ASC, id ASC
            """,
            (week_dates[0], week_dates[-1]),
        ).fetchall()
        week_events = [enrich_event_row(r) for r in event_rows]

        return {
            "current_week": current_week,
            "view_week": view_week,
            "semester_start_date": semester_start,
            "reminder_minutes_before": int(app_settings.get("reminder_minutes_before", "15")),
            "week_dates": week_dates,
            "courses": courses,
            "events": week_events,
        }


@router.post("")
def create_course(body: CourseCreate):
    """手动新增一门课程。"""
    if body.end_week < body.start_week:
        raise HTTPException(status_code=400, detail="结束周不能小于起始周")
    if body.end_time <= body.start_time:
        raise HTTPException(status_code=400, detail="下课时间必须晚于上课时间")

    ts = now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO courses (
                name, teacher, location, day_of_week, start_time, end_time,
                period_label, start_week, end_week, week_type, color, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                body.name.strip(),
                body.teacher.strip(),
                body.location.strip(),
                body.day_of_week,
                body.start_time,
                body.end_time,
                body.period_label.strip(),
                body.start_week,
                body.end_week,
                body.week_type,
                body.color.strip() or "#4F46E5",
                body.note.strip(),
                ts,
            ),
        )
        row = conn.execute("SELECT * FROM courses WHERE id = ?", (cur.lastrowid,)).fetchone()
        upsert_search_doc(
            conn,
            "schedule",
            int(row["id"]),
            row["name"],
            f"周{row['day_of_week']} {row['start_time']}-{row['end_time']} · {row['location'] or '教室待定'} · {row['teacher'] or ''} {row['note'] or ''}",
            meta=f"第 {row['start_week']}-{row['end_week']} 周",
        )
    return dict(row)


@router.post("/batch")
def batch_create_courses(body: CourseBatchCreate):
    """批量导入课程（供 AI 识别课表后用户核对无误一键入库）。"""
    ts = now_iso()
    created = []
    with db_session() as conn:
        for item in body.courses:
            end_week = max(item.start_week, item.end_week)
            cur = conn.execute(
                """
                INSERT INTO courses (
                    name, teacher, location, day_of_week, start_time, end_time,
                    period_label, start_week, end_week, week_type, color, note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.name.strip(),
                    item.teacher.strip(),
                    item.location.strip(),
                    item.day_of_week,
                    item.start_time,
                    item.end_time,
                    item.period_label.strip(),
                    item.start_week,
                    end_week,
                    item.week_type,
                    item.color.strip() or "#4F46E5",
                    item.note.strip(),
                    ts,
                ),
            )
            row = conn.execute("SELECT * FROM courses WHERE id = ?", (cur.lastrowid,)).fetchone()
            upsert_search_doc(
                conn,
                "schedule",
                int(row["id"]),
                row["name"],
                f"周{row['day_of_week']} {row['start_time']}-{row['end_time']} · {row['location'] or '教室待定'} · {row['teacher'] or ''} {row['note'] or ''}",
                meta=f"第 {row['start_week']}-{row['end_week']} 周",
            )
            created.append(dict(row))
    return {"ok": True, "count": len(created), "courses": created}


@router.put("/{course_id}")
def update_course(course_id: int, body: CourseUpdate):
    """修改单门课程的信息。"""
    with db_session() as conn:
        existing = conn.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到该课程")

        new_start_week = body.start_week if body.start_week is not None else existing["start_week"]
        new_end_week = body.end_week if body.end_week is not None else existing["end_week"]
        if new_end_week < new_start_week:
            raise HTTPException(status_code=400, detail="结束周不能小于起始周")

        new_start_time = body.start_time if body.start_time is not None else existing["start_time"]
        new_end_time = body.end_time if body.end_time is not None else existing["end_time"]
        if new_end_time <= new_start_time:
            raise HTTPException(status_code=400, detail="下课时间必须晚于上课时间")

        conn.execute(
            """
            UPDATE courses SET
                name = ?, teacher = ?, location = ?, day_of_week = ?,
                start_time = ?, end_time = ?, period_label = ?,
                start_week = ?, end_week = ?, week_type = ?, color = ?, note = ?
            WHERE id = ?
            """,
            (
                body.name.strip() if body.name is not None else existing["name"],
                body.teacher.strip() if body.teacher is not None else existing["teacher"],
                body.location.strip() if body.location is not None else existing["location"],
                body.day_of_week if body.day_of_week is not None else existing["day_of_week"],
                new_start_time,
                new_end_time,
                body.period_label.strip() if body.period_label is not None else existing["period_label"],
                new_start_week,
                new_end_week,
                body.week_type if body.week_type is not None else existing["week_type"],
                body.color.strip() if body.color is not None else existing["color"],
                body.note.strip() if body.note is not None else existing["note"],
                course_id,
            ),
        )
        updated = conn.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
        upsert_search_doc(
            conn,
            "schedule",
            int(updated["id"]),
            updated["name"],
            f"周{updated['day_of_week']} {updated['start_time']}-{updated['end_time']} · {updated['location'] or '教室待定'} · {updated['teacher'] or ''} {updated['note'] or ''}",
            meta=f"第 {updated['start_week']}-{updated['end_week']} 周",
        )
    return dict(updated)


@router.delete("/{course_id}")
def delete_course(course_id: int):
    """删除单门课程。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM courses WHERE id = ?", (course_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该课程")
        delete_search_doc(conn, "schedule", course_id)
    return {"ok": True}


@router.post("/import/text")
async def ai_import_courses_text(body: CourseImportTextRequest):
    """用 AI 从复制粘贴的教务课表文本中解析候选课程列表（暂不入库，供前端预览核对）。"""
    with db_session() as conn:
        try:
            parsed = await parse_courses_from_text_or_image(conn, text=body.text)
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "courses": parsed}


@router.post("/import/image")
async def ai_import_courses_image(body: CourseImportImageRequest):
    """用支持识图的多模态 AI（如 Gemini）从课表截图中解析候选课程列表。"""
    with db_session() as conn:
        try:
            parsed = await parse_courses_from_text_or_image(
                conn, image_base64=body.image_base64, image_mime=body.image_mime
            )
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "courses": parsed}
