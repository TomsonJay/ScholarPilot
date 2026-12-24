"""
ScholarPilot 阶段 2：记忆闪卡（防遗忘调度）与错题复盘本路由
"""

from datetime import date, timedelta
import json
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.database import db_session, now_iso, record_daily_activity
from app.fsrs_lite import schedule_next_review
from app.search_engine import delete_search_doc, upsert_search_doc
from app.study_coach import sync_weakness_to_knowledge_nodes

router = APIRouter(prefix="/api/flashcards", tags=["flashcards"])


class FlashcardCreateBody(BaseModel):
    """手动新建一张记忆闪卡。"""

    subject: str = Field(default="综合", min_length=1, max_length=40)
    front: str = Field(..., min_length=1, max_length=300)
    back: str = Field(..., min_length=1, max_length=1000)
    tip: str = Field(default="", max_length=200)
    note_id: int | None = None


class FlashcardReviewBody(BaseModel):
    """提交闪卡复习评分（1=没记住, 2=有点卡壳, 3=记牢了, 4=很熟练）。"""

    rating: int = Field(..., ge=1, le=4)


class WrongQuestionCreateBody(BaseModel):
    """记录一道自测做错的题到错题复盘本。"""

    subject: str = Field(default="综合", max_length=40)
    question: str = Field(..., min_length=1)
    options: list[str] = Field(default_factory=list)
    correct_answer: str = Field(..., min_length=1, max_length=10)
    user_answer: str = Field(default="", max_length=10)
    explanation: str = Field(default="")


def calc_streak_days(conn) -> int:
    """根据 daily_activity 表计算截至今天的连续学习打卡天数。"""
    rows = conn.execute(
        """
        SELECT activity_date FROM daily_activity
        WHERE focus_minutes > 0 OR cards_reviewed > 0 OR quizzes_done > 0
        ORDER BY activity_date DESC
        """
    ).fetchall()
    active_dates = {r["activity_date"] for r in rows}
    today = date.today()

    # 若今天还没打卡，则从昨天开始往回算连续天数，避免白天一打开软件就显示 0 天打击积极性
    cursor = today if today.isoformat() in active_dates else (today - timedelta(days=1))
    streak = 0
    while cursor.isoformat() in active_dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


@router.get("")
def list_flashcards(
    due_only: bool = Query(default=False),
    subject: str = Query(default=""),
):
    """获取闪卡列表（支持仅看今日到期卡片 & 按科目过滤），附带打卡统计。"""
    today_str = date.today().isoformat()
    clauses = []
    params: list = []

    if due_only:
        clauses.append("due_date <= ?")
        params.append(today_str)
    if subject.strip():
        clauses.append("subject = ?")
        params.append(subject.strip())

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    with db_session() as conn:
        rows = conn.execute(
            f"SELECT * FROM flashcards {where_sql} ORDER BY due_date ASC, id ASC",
            params,
        ).fetchall()
        due_count = conn.execute(
            "SELECT COUNT(*) FROM flashcards WHERE due_date <= ?", (today_str,)
        ).fetchone()[0]
        total_count = conn.execute("SELECT COUNT(*) FROM flashcards").fetchone()[0]
        act_row = conn.execute(
            "SELECT cards_reviewed FROM daily_activity WHERE activity_date = ?", (today_str,)
        ).fetchone()
        today_reviewed = act_row["cards_reviewed"] if act_row else 0
        streak_days = calc_streak_days(conn)
        subj_rows = conn.execute(
            "SELECT DISTINCT subject FROM flashcards WHERE TRIM(subject) != '' ORDER BY subject ASC"
        ).fetchall()

    return {
        "flashcards": [dict(r) for r in rows],
        "due_count": due_count,
        "total_count": total_count,
        "today_reviewed": today_reviewed,
        "streak_days": streak_days,
        "subjects": [r["subject"] for r in subj_rows],
    }


@router.post("")
def create_flashcard(body: FlashcardCreateBody):
    """手动新建一张记忆闪卡。"""
    ts = now_iso()
    today_str = date.today().isoformat()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO flashcards (note_id, subject, front, back, tip, due_date, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (body.note_id, body.subject.strip(), body.front.strip(), body.back.strip(), body.tip.strip(), today_str, ts),
        )
        row = conn.execute("SELECT * FROM flashcards WHERE id = ?", (cur.lastrowid,)).fetchone()
        upsert_search_doc(
            conn,
            "flashcards",
            int(row["id"]),
            row["front"],
            f"{row['back']} {row['tip'] or ''}",
            meta=f"{row['subject'] or '综合'} · 下次 {row['due_date'] or ''}",
        )
    return dict(row)


@router.delete("/{card_id}")
def delete_flashcard(card_id: int):
    """删除一张闪卡。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM flashcards WHERE id = ?", (card_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该闪卡")
        delete_search_doc(conn, "flashcards", card_id)
    return {"ok": True}


@router.post("/{card_id}/review")
def review_flashcard(card_id: int, body: FlashcardReviewBody):
    """提交复习记忆度评分，计算下次复习日期并记录今日打卡。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM flashcards WHERE id = ?", (card_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该闪卡")

        next_state = schedule_next_review(
            rating=body.rating,
            stability=row["stability"],
            difficulty=row["difficulty"],
            reps=row["reps"],
            lapses=row["lapses"],
        )
        conn.execute(
            """
            UPDATE flashcards SET
                stability = ?, difficulty = ?, reps = ?, lapses = ?,
                due_date = ?, last_reviewed_at = ?
            WHERE id = ?
            """,
            (
                next_state["stability"],
                next_state["difficulty"],
                next_state["reps"],
                next_state["lapses"],
                next_state["due_date"],
                now_iso(),
                card_id,
            ),
        )
        record_daily_activity(conn, cards_reviewed=1)
        # 阶段 4 联动：点「没记住(1)」时自动调低对应学科知识地图掌握度，触发红灯提醒
        if body.rating == 1:
            sync_weakness_to_knowledge_nodes(conn, row["subject"], delta=-6)
        updated = conn.execute("SELECT * FROM flashcards WHERE id = ?", (card_id,)).fetchone()

    return {"ok": True, "interval_days": next_state["interval_days"], "card": dict(updated)}


# ========================
# 错题复盘本接口
# ========================


@router.get("/wrong-questions/list")
def list_wrong_questions(status: str = Query(default="all", pattern="^(all|todo|done)$")):
    """列出错题复盘本记录，并标记每道错题当前是否已有对应的记忆闪卡。"""
    # 根据状态筛选条件拼接 WHERE 子句（使用表别名 w 以配合关联查询）
    where_sql = "" if status == "all" else "WHERE w.status = ?"
    params = [] if status == "all" else [status]
    with db_session() as conn:
        # 查询错题列表，并通过 EXISTS 检查 flashcards 表中是否已存在关联闪卡
        # 同时兼容新字段 wrong_question_id 关联与旧数据按「科目+题干」匹配
        rows = conn.execute(
            f"""
            SELECT w.*,
                   EXISTS(
                       SELECT 1 FROM flashcards f
                       WHERE f.wrong_question_id = w.id
                          OR (TRIM(f.subject) = TRIM(w.subject) AND TRIM(f.front) = TRIM(w.question))
                   ) AS has_flashcard
            FROM wrong_questions w
            {where_sql}
            ORDER BY CASE WHEN w.status='todo' THEN 0 ELSE 1 END ASC, w.id DESC
            """,
            params,
        ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        # 将 SQLite 的 0/1 整数字段转换为标准布尔值，供前端判断是否已转闪卡
        d["has_flashcard"] = bool(d.get("has_flashcard"))
        try:
            d["options"] = json.loads(d.pop("options_json", "[]") or "[]")
        except json.JSONDecodeError:
            d["options"] = []
        items.append(d)
    return {"wrong_questions": items}


@router.post("/wrong-questions")
def add_wrong_question(body: WrongQuestionCreateBody):
    """将自测答错的题目收进错题复盘本。"""
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO wrong_questions (
                subject, question, options_json, correct_answer, user_answer, explanation, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'todo', ?)
            """,
            (
                body.subject.strip(),
                body.question.strip(),
                json.dumps(body.options, ensure_ascii=False),
                body.correct_answer.strip(),
                body.user_answer.strip(),
                body.explanation.strip(),
                now_iso(),
            ),
        )
        # 阶段 4 联动：新增错题时同步调红对应学科的知识地图预警节点
        sync_weakness_to_knowledge_nodes(conn, body.subject.strip(), delta=-8)
        row = conn.execute("SELECT * FROM wrong_questions WHERE id = ?", (cur.lastrowid,)).fetchone()
        upsert_search_doc(
            conn,
            "wrong_questions",
            int(row["id"]),
            row["question"],
            f"{row['explanation'] or ''}\n正确答案：{row['correct_answer'] or ''}",
            meta=f"{row['subject'] or '综合'} · 待复盘",
        )
    d = dict(row)
    d["options"] = json.loads(d.pop("options_json", "[]") or "[]")
    return d


@router.patch("/wrong-questions/{wq_id}/resolve")
def toggle_wrong_question(wq_id: int):
    """切换错题状态（待复盘 todo <-> 已搞懂 done）。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM wrong_questions WHERE id = ?", (wq_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该错题")
        nxt = "done" if row["status"] == "todo" else "todo"
        conn.execute("UPDATE wrong_questions SET status = ? WHERE id = ?", (nxt, wq_id))
        updated = conn.execute("SELECT * FROM wrong_questions WHERE id = ?", (wq_id,)).fetchone()
        upsert_search_doc(
            conn,
            "wrong_questions",
            int(updated["id"]),
            updated["question"],
            f"{updated['explanation'] or ''}\n正确答案：{updated['correct_answer'] or ''}",
            meta=f"{updated['subject'] or '综合'} · {'待复盘' if updated['status'] == 'todo' else '已搞懂'}",
        )
    d = dict(updated)
    d["options"] = json.loads(d.pop("options_json", "[]") or "[]")
    return d


@router.post("/wrong-questions/{wq_id}/to-card")
def wrong_question_to_flashcard(wq_id: int):
    """一键把一道错题转成记忆闪卡加入每日抽背队列（同一错题在闪卡未被删除前不可重复添加）。"""
    with db_session() as conn:
        # 1. 先查询该错题是否存在，不存在则返回 404
        row = conn.execute("SELECT * FROM wrong_questions WHERE id = ?", (wq_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该错题")

        # 2. 检查闪卡库中是否已经存在由该错题转入的卡片（兼容旧数据按科目和题干去重）
        existing = conn.execute(
            """
            SELECT * FROM flashcards
            WHERE wrong_question_id = ?
               OR (TRIM(subject) = TRIM(?) AND TRIM(front) = TRIM(?))
            LIMIT 1
            """,
            (wq_id, row["subject"], row["question"]),
        ).fetchone()
        if existing:
            # 若已存在对应闪卡，直接提示不可重复添加，不插入新记录
            return {
                "ok": False,
                "already_exists": True,
                "message": "你已经添加过了，不可再添加",
                "card": dict(existing),
            }

        # 3. 尚未存在对应闪卡时，写入新卡片并记录来源 wrong_question_id
        cur = conn.execute(
            """
            INSERT INTO flashcards (wrong_question_id, subject, front, back, tip, due_date, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                wq_id,
                row["subject"],
                row["question"],
                f"正确答案：{row['correct_answer']}\n{row['explanation']}",
                "来自错题复盘本，注意避坑！",
                date.today().isoformat(),
                now_iso(),
            ),
        )
        card = conn.execute("SELECT * FROM flashcards WHERE id = ?", (cur.lastrowid,)).fetchone()
        upsert_search_doc(
            conn,
            "flashcards",
            int(card["id"]),
            card["front"],
            f"{card['back']} {card['tip'] or ''}",
            meta=f"{card['subject'] or '综合'} · 下次 {card['due_date'] or ''}",
        )
    return {
        "ok": True,
        "already_exists": False,
        "message": "已将该错题转成记忆闪卡加入今日队列！",
        "card": dict(card),
    }


@router.delete("/wrong-questions/{wq_id}")
def delete_wrong_question(wq_id: int):
    """删除错题。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM wrong_questions WHERE id = ?", (wq_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该错题")
    return {"ok": True}
