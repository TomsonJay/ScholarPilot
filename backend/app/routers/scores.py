"""
ScholarPilot 阶段 2（方案 D）：自定义科目 + 考试成绩导入与动态折线图路由
支持手记单条成绩、粘贴表格/上传成绩截图 AI 批量识别，以及自动折算百分制与目标分数线对比。
"""

from datetime import date
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.ai_study import parse_scores_from_text_or_image
from app.database import db_session, now_iso
from app.llm_client import LLMError
from app.utils import get_app_settings_map

router = APIRouter(prefix="/api/scores", tags=["scores"])

# 新建科目时自动循环使用的 6 组清晰图表色彩
SUBJECT_PALETTE = [
    "#4F46E5",  # 靛蓝
    "#F59E0B",  # 琥珀橙
    "#10B981",  # 翡翠绿
    "#0EA5E9",  # 天空蓝
    "#EC4899",  # 玫瑰粉
    "#8B5CF6",  # 紫罗兰
]


class SubjectCreateBody(BaseModel):
    """自定义添加科目。"""

    name: str = Field(..., min_length=1, max_length=40)
    color: str = Field(default="", max_length=20)


class ScoreCreateBody(BaseModel):
    """录入单条考试成绩（支持非 100 分制小测，后端自动折算百分制）。"""

    subject_name: str = Field(..., min_length=1, max_length=40)
    exam_name: str = Field(..., min_length=1, max_length=80)
    raw_score: float = Field(..., ge=0, le=1000)
    full_score: float = Field(default=100.0, gt=0, le=1000)
    exam_date: str = Field(default="", max_length=20)
    note: str = Field(default="", max_length=300)


class ScoreBatchBody(BaseModel):
    """批量导入核对后的成绩列表。"""

    scores: list[ScoreCreateBody] = Field(..., min_length=1)


class GoalUpdateBody(BaseModel):
    """更新目标分数线。"""

    score_goal: float = Field(..., ge=1, le=100)


class ImportTextBody(BaseModel):
    """AI 文本识别成绩请求体。"""

    text: str = Field(..., min_length=3)


class ImportImageBody(BaseModel):
    """AI 截图识别成绩请求体。"""

    image_base64: str = Field(..., min_length=20)
    image_mime: str = Field(default="image/png")


def _ensure_subject_exists(conn, subject_name: str) -> None:
    """若录入成绩时携带了新科目名，自动在 exam_subjects 中建档并分配颜色。"""
    clean_name = subject_name.strip()
    if not clean_name:
        return
    if conn.execute("SELECT 1 FROM exam_subjects WHERE name = ?", (clean_name,)).fetchone():
        return
    count = conn.execute("SELECT COUNT(*) FROM exam_subjects").fetchone()[0]
    color = SUBJECT_PALETTE[count % len(SUBJECT_PALETTE)]
    conn.execute(
        "INSERT INTO exam_subjects (name, color, created_at) VALUES (?, ?, ?)",
        (clean_name, color, now_iso()),
    )


@router.get("")
def list_scores_overview(subject: str = Query(default="all")):
    """获取全部自定义科目、目标分数线、成绩列表与统计指标。"""
    with db_session() as conn:
        app_settings = get_app_settings_map(conn)
        try:
            score_goal = float(app_settings.get("score_goal", "85"))
        except ValueError:
            score_goal = 85.0

        subj_rows = conn.execute("SELECT * FROM exam_subjects ORDER BY id ASC").fetchall()
        if subject != "all":
            score_rows = conn.execute(
                "SELECT * FROM exam_scores WHERE subject_name = ? ORDER BY exam_date ASC, id ASC",
                (subject,),
            ).fetchall()
        else:
            score_rows = conn.execute(
                "SELECT * FROM exam_scores ORDER BY exam_date ASC, id ASC"
            ).fetchall()

    scores = [dict(r) for r in score_rows]
    pcts = [float(s["percent_score"]) for s in scores]
    avg_score = round(sum(pcts) / len(pcts), 1) if pcts else None
    max_score = round(max(pcts), 1) if pcts else None
    latest_delta = round(pcts[-1] - pcts[-2], 1) if len(pcts) >= 2 else None

    return {
        "subjects": [dict(r) for r in subj_rows],
        "scores": scores,
        "score_goal": score_goal,
        "stats": {
            "count": len(scores),
            "avg_score": avg_score,
            "max_score": max_score,
            "latest_delta": latest_delta,
        },
    }


@router.post("/subjects")
def create_subject(body: SubjectCreateBody):
    """自定义添加一个考试科目名称，并自动分配折线颜色。"""
    clean_name = body.name.strip()
    with db_session() as conn:
        existing = conn.execute("SELECT * FROM exam_subjects WHERE name = ?", (clean_name,)).fetchone()
        if existing:
            return {"ok": True, "existed": True, "subject": dict(existing)}

        count = conn.execute("SELECT COUNT(*) FROM exam_subjects").fetchone()[0]
        color = body.color.strip() or SUBJECT_PALETTE[count % len(SUBJECT_PALETTE)]
        cur = conn.execute(
            "INSERT INTO exam_subjects (name, color, created_at) VALUES (?, ?, ?)",
            (clean_name, color, now_iso()),
        )
        row = conn.execute("SELECT * FROM exam_subjects WHERE id = ?", (cur.lastrowid,)).fetchone()
    return {"ok": True, "existed": False, "subject": dict(row)}


@router.delete("/subjects/{subject_id}")
def delete_subject(subject_id: int):
    """删除一个科目及其关联成绩记录。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM exam_subjects WHERE id = ?", (subject_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该科目")
        conn.execute("DELETE FROM exam_scores WHERE subject_name = ?", (row["name"],))
        conn.execute("DELETE FROM exam_subjects WHERE id = ?", (subject_id,))
    return {"ok": True}


@router.post("")
def create_score(body: ScoreCreateBody):
    """录入单条考试成绩（自动折算百分制）。"""
    if body.raw_score > body.full_score:
        raise HTTPException(status_code=400, detail="得分不能高于卷面满分")
    pct = round((body.raw_score / body.full_score) * 100.0, 1)
    exam_date = body.exam_date.strip()[:10] or date.today().isoformat()
    subj = body.subject_name.strip()

    with db_session() as conn:
        _ensure_subject_exists(conn, subj)
        cur = conn.execute(
            """
            INSERT INTO exam_scores (
                subject_name, exam_name, raw_score, full_score, percent_score, exam_date, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (subj, body.exam_name.strip(), body.raw_score, body.full_score, pct, exam_date, body.note.strip(), now_iso()),
        )
        row = conn.execute("SELECT * FROM exam_scores WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


@router.post("/batch")
def batch_create_scores(body: ScoreBatchBody):
    """批量导入成绩列表（自动建立缺失科目并折算百分制）。"""
    ts = now_iso()
    today_str = date.today().isoformat()
    created = []
    with db_session() as conn:
        for item in body.scores:
            full = max(1.0, item.full_score)
            raw = min(item.raw_score, full)
            pct = round((raw / full) * 100.0, 1)
            subj = item.subject_name.strip()
            _ensure_subject_exists(conn, subj)
            cur = conn.execute(
                """
                INSERT INTO exam_scores (
                    subject_name, exam_name, raw_score, full_score, percent_score, exam_date, note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    subj,
                    item.exam_name.strip(),
                    raw,
                    full,
                    pct,
                    item.exam_date.strip()[:10] or today_str,
                    item.note.strip(),
                    ts,
                ),
            )
            row = conn.execute("SELECT * FROM exam_scores WHERE id = ?", (cur.lastrowid,)).fetchone()
            created.append(dict(row))
    return {"ok": True, "count": len(created), "scores": created}


@router.delete("/{score_id}")
def delete_score(score_id: int):
    """删除单条考试成绩。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM exam_scores WHERE id = ?", (score_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该成绩记录")
    return {"ok": True}


@router.put("/goal")
def update_score_goal(body: GoalUpdateBody):
    """更新个人目标分数线。"""
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES ('score_goal', ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (str(int(body.score_goal) if body.score_goal.is_integer() else body.score_goal), now_iso()),
        )
    return {"ok": True, "score_goal": body.score_goal}


@router.post("/import/text")
async def ai_import_scores_text(body: ImportTextBody):
    """AI 从粘贴的表格或成绩文本中批量提取候选成绩。"""
    with db_session() as conn:
        try:
            items = await parse_scores_from_text_or_image(conn, text=body.text)
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "scores": items}


@router.post("/import/image")
async def ai_import_scores_image(body: ImportImageBody):
    """AI 从教务成绩单截图里识图提取候选成绩。"""
    with db_session() as conn:
        try:
            items = await parse_scores_from_text_or_image(
                conn, image_base64=body.image_base64, image_mime=body.image_mime
            )
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "scores": items}
