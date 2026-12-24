"""
ScholarPilot 日程与重大事件 DDL 路由
负责管理竞赛截止、考试时间、学校政策手续和个人重要待办，并自动计算倒计时天数。
"""

from fastapi import APIRouter, HTTPException, Query

from app.database import db_session, now_iso
from app.schemas import EventCreate, EventUpdate
from app.search_engine import delete_search_doc, upsert_search_doc
from app.utils import enrich_event_row, normalize_event_date

router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("")
def list_events(
    status: str = Query(default="all", pattern="^(all|todo|done)$"),
    category: str = Query(default="all"),
):
    """
    获取日程与重大事件列表：
    - 支持按完成状态与分类筛选；
    - 排序规则：未完成优先，按日期从近到远升序排列。
    """
    clauses = []
    params: list = []

    if status in ("todo", "done"):
        clauses.append("status = ?")
        params.append(status)

    if category != "all":
        clauses.append("category = ?")
        params.append(category)

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""

    with db_session() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM events
            {where_sql}
            ORDER BY CASE WHEN status = 'todo' THEN 0 ELSE 1 END ASC, event_date ASC, id DESC
            """,
            params,
        ).fetchall()

    return {"events": [enrich_event_row(r) for r in rows]}


@router.post("")
def create_event(body: EventCreate):
    """新建一条日程或重大事件 DDL。"""
    ts = now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO events (
                title, category, event_date, priority, description,
                status, source_inbox_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'todo', ?, ?, ?)
            """,
            (
                body.title.strip(),
                body.category,
                # 统一规范日期或日期+时分格式，保证后续排序与日程表映射一致
                normalize_event_date(body.event_date),
                body.priority,
                body.description.strip(),
                body.source_inbox_id,
                ts,
                ts,
            ),
        )
        row = conn.execute("SELECT * FROM events WHERE id = ?", (cur.lastrowid,)).fetchone()
        upsert_search_doc(
            conn,
            "events",
            int(row["id"]),
            row["title"],
            f"{row['description'] or ''}\n{row['category']} {row['event_date']}",
            meta=f"{row['event_date']} · 待办",
        )
    return enrich_event_row(row)


@router.put("/{event_id}")
def update_event(event_id: int, body: EventUpdate):
    """修改日程或重大事件内容。"""
    with db_session() as conn:
        existing = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到该日程事件")

        conn.execute(
            """
            UPDATE events SET
                title = ?, category = ?, event_date = ?, priority = ?,
                description = ?, status = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                body.title.strip() if body.title is not None else existing["title"],
                body.category if body.category is not None else existing["category"],
                # 修改时间时同样做格式规范化
                normalize_event_date(body.event_date) if body.event_date is not None else existing["event_date"],
                body.priority if body.priority is not None else existing["priority"],
                body.description.strip() if body.description is not None else existing["description"],
                body.status if body.status is not None else existing["status"],
                now_iso(),
                event_id,
            ),
        )
        updated = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        upsert_search_doc(
            conn,
            "events",
            int(updated["id"]),
            updated["title"],
            f"{updated['description'] or ''}\n{updated['category']} {updated['event_date']}",
            meta=f"{updated['event_date']} · {'已完成' if updated['status'] == 'done' else '待办'}",
        )
    return enrich_event_row(updated)


@router.patch("/{event_id}/toggle")
def toggle_event_status(event_id: int):
    """一键切换事件完成状态（todo <-> done）。"""
    with db_session() as conn:
        existing = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到该日程事件")
        next_status = "done" if existing["status"] == "todo" else "todo"
        conn.execute(
            "UPDATE events SET status = ?, updated_at = ? WHERE id = ?",
            (next_status, now_iso(), event_id),
        )
        updated = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        upsert_search_doc(
            conn,
            "events",
            int(updated["id"]),
            updated["title"],
            f"{updated['description'] or ''}\n{updated['category']} {updated['event_date']}",
            meta=f"{updated['event_date']} · {'已完成' if updated['status'] == 'done' else '待办'}",
        )
    return enrich_event_row(updated)


@router.delete("/{event_id}")
def delete_event(event_id: int):
    """删除日程事件。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该日程事件")
        delete_search_doc(conn, "events", event_id)
    return {"ok": True}
