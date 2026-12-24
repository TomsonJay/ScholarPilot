"""
ScholarPilot 阶段 2：备考与备赛学习空间 + AI 模拟答辩
以及方案 B（红绿知识地图节点管理 + 费曼教练过关舱）路由
"""

from datetime import date
import json
from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.ai_study import feynman_coach_evaluate, judge_defense_turn
from app.database import db_session, now_iso
from app.llm_client import LLMError

router = APIRouter(prefix="/api/spaces", tags=["spaces"])

# 各学习模式默认阶段路线（创建空间时自动初始化）
DEFAULT_STAGES_BY_MODE = {
    "competition": ["1. 选题调研", "2. 搭模型算数据", "3. 写论文/打磨作品", "4. 模拟答辩"],
    "exam": ["1. 梳理重点框架", "2. 刷题查漏补缺", "3. 费曼自测过关", "4. 考前模拟冲刺"],
    "coding": ["1. 吃透核心原理", "2. 敲代码跑通Demo", "3. 踩坑与调试复盘", "4. 输出实战笔记"],
    "general": ["1. 收集阅读资料", "2. 提炼核心要点", "3. 关联知识地图", "4. 抽背复习巩固"],
}


class SpaceCreateBody(BaseModel):
    """新建备考/备赛学习空间。"""

    name: str = Field(..., min_length=1, max_length=80)
    mode_type: Literal["competition", "exam", "coding", "general"] = "competition"
    target_date: str = Field(default="", max_length=20)
    description: str = Field(default="", max_length=400)


class SpaceUpdateBody(BaseModel):
    """更新学习空间名称、目标日期或当前所处阶段。"""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    target_date: str | None = None
    current_stage: int | None = Field(default=None, ge=1, le=6)
    description: str | None = None


class TaskCreateBody(BaseModel):
    """新增空间待办清单项。"""

    title: str = Field(..., min_length=1, max_length=150)
    tag: str = Field(default="", max_length=30)


class DefenseBody(BaseModel):
    """AI 模拟评委答辩交互请求体。"""

    last_question: str = ""
    user_message: str = ""
    ask_hint: bool = False


class NodeCreateBody(BaseModel):
    """新增红绿知识地图节点。"""

    space_id: int | None = None
    subject: str = Field(default="综合", min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=60)
    mastery: int = Field(default=45, ge=0, le=100)
    related_node_ids: list[int] = Field(default_factory=list)


class NodeUpdateBody(BaseModel):
    """更新知识地图节点名称、掌握度或关联关系。"""

    name: str | None = Field(default=None, min_length=1, max_length=60)
    subject: str | None = None
    mastery: int | None = Field(default=None, ge=0, le=100)
    related_node_ids: list[int] | None = None


class FeynmanBody(BaseModel):
    """费曼教练请求体：不传 explanation 则让 AI 出好奇追问；传入则做 3 维体检。"""

    topic: str = Field(..., min_length=1, max_length=80)
    subject: str = Field(default="综合", max_length=40)
    user_explanation: str = ""
    save_gap_card: bool = False


def _serialize_space(conn, row) -> dict:
    """组装学习空间及其待办清单和剩余天数。"""
    d = dict(row)
    try:
        d["stages"] = json.loads(d.pop("stages_json", "[]") or "[]")
    except json.JSONDecodeError:
        d["stages"] = []

    task_rows = conn.execute(
        "SELECT * FROM space_tasks WHERE space_id = ? ORDER BY is_done ASC, id ASC",
        (d["id"],),
    ).fetchall()
    d["tasks"] = [{**dict(t), "is_done": bool(t["is_done"])} for t in task_rows]

    d["days_left"] = None
    if d.get("target_date"):
        try:
            d["days_left"] = (date.fromisoformat(d["target_date"][:10]) - date.today()).days
        except ValueError:
            pass
    return d


@router.get("")
def list_spaces():
    """获取全部学习空间及旗下待办清单。"""
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM learning_spaces ORDER BY id DESC").fetchall()
        return {"spaces": [_serialize_space(conn, r) for r in rows]}


@router.post("")
def create_space(body: SpaceCreateBody):
    """创建一个新的备考/备赛学习空间。"""
    ts = now_iso()
    stages = DEFAULT_STAGES_BY_MODE.get(body.mode_type, DEFAULT_STAGES_BY_MODE["general"])
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO learning_spaces (
                name, mode_type, target_date, current_stage, stages_json, description, created_at, updated_at
            ) VALUES (?, ?, ?, 1, ?, ?, ?, ?)
            """,
            (
                body.name.strip(),
                body.mode_type,
                body.target_date.strip(),
                json.dumps(stages, ensure_ascii=False),
                body.description.strip(),
                ts,
                ts,
            ),
        )
        row = conn.execute("SELECT * FROM learning_spaces WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _serialize_space(conn, row)


@router.put("/{space_id}")
def update_space(space_id: int, body: SpaceUpdateBody):
    """更新学习空间信息或推进当前关卡阶段。"""
    with db_session() as conn:
        existing = conn.execute("SELECT * FROM learning_spaces WHERE id = ?", (space_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到该学习空间")
        conn.execute(
            """
            UPDATE learning_spaces SET
                name = ?, target_date = ?, current_stage = ?, description = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                body.name.strip() if body.name is not None else existing["name"],
                body.target_date.strip() if body.target_date is not None else existing["target_date"],
                body.current_stage if body.current_stage is not None else existing["current_stage"],
                body.description.strip() if body.description is not None else existing["description"],
                now_iso(),
                space_id,
            ),
        )
        updated = conn.execute("SELECT * FROM learning_spaces WHERE id = ?", (space_id,)).fetchone()
        return _serialize_space(conn, updated)


@router.delete("/{space_id}")
def delete_space(space_id: int):
    """删除学习空间。"""
    with db_session() as conn:
        if conn.execute("SELECT 1 FROM study_goals WHERE space_id=?",(space_id,)).fetchone():
            raise HTTPException(409,"此空间仍有关联题库和作答记录，已保留空间。")
        cur = conn.execute("DELETE FROM learning_spaces WHERE id = ?", (space_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该学习空间")
    return {"ok": True}


@router.post("/{space_id}/tasks")
def add_space_task(space_id: int, body: TaskCreateBody):
    """向指定学习空间添加一条待办材料或复习任务。"""
    with db_session() as conn:
        if not conn.execute("SELECT 1 FROM learning_spaces WHERE id = ?", (space_id,)).fetchone():
            raise HTTPException(status_code=404, detail="找不到该学习空间")
        cur = conn.execute(
            "INSERT INTO space_tasks (space_id, title, tag, is_done, created_at) VALUES (?, ?, ?, 0, ?)",
            (space_id, body.title.strip(), body.tag.strip(), now_iso()),
        )
        row = conn.execute("SELECT * FROM space_tasks WHERE id = ?", (cur.lastrowid,)).fetchone()
    return {**dict(row), "is_done": bool(row["is_done"])}


@router.patch("/tasks/{task_id}/toggle")
def toggle_space_task(task_id: int):
    """切换空间待办任务完成状态。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM space_tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该待办任务")
        next_val = 0 if row["is_done"] else 1
        conn.execute("UPDATE space_tasks SET is_done = ? WHERE id = ?", (next_val, task_id))
        updated = conn.execute("SELECT * FROM space_tasks WHERE id = ?", (task_id,)).fetchone()
    return {**dict(updated), "is_done": bool(updated["is_done"])}


@router.delete("/tasks/{task_id}")
def delete_space_task(task_id: int):
    """删除空间待办任务。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM space_tasks WHERE id = ?", (task_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该待办任务")
    return {"ok": True}


@router.post("/{space_id}/defense")
async def ai_mock_defense(space_id: int, body: DefenseBody):
    """AI 模拟评委答辩与破题思路提示。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM learning_spaces WHERE id = ?", (space_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该学习空间")
        space = _serialize_space(conn, row)
        tasks_summary = "、".join(t["title"] for t in space["tasks"][:5]) or "暂无具体待办"
        ctx = f"{space.get('description') or ''}；当前待办：{tasks_summary}"

        try:
            res = await judge_defense_turn(
                conn,
                space_name=space["name"],
                mode_type=space["mode_type"],
                context_summary=ctx,
                user_message=body.user_message.strip() or None,
                last_question=body.last_question.strip(),
                ask_hint=body.ask_hint,
            )
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **res}


# ========================
# 方案 B：红绿知识地图节点与费曼教练
# ========================


def _serialize_node(row) -> dict:
    """将 knowledge_nodes 行序列化，并计算红/蓝/绿颜色状态。"""
    d = dict(row)
    try:
        d["linked_note_ids"] = json.loads(d.pop("linked_note_ids_json", "[]") or "[]")
    except json.JSONDecodeError:
        d["linked_note_ids"] = []
    try:
        d["related_node_ids"] = json.loads(d.pop("related_node_ids_json", "[]") or "[]")
    except json.JSONDecodeError:
        d["related_node_ids"] = []
    m = int(d["mastery"])
    d["level"] = "strong" if m >= 80 else ("medium" if m >= 55 else "weak")
    return d


@router.get("/nodes/all")
def list_knowledge_nodes(subject: str = ""):
    """获取红绿知识地图所有知识点节点。"""
    with db_session() as conn:
        if subject.strip():
            rows = conn.execute(
                "SELECT * FROM knowledge_nodes WHERE subject = ? ORDER BY id ASC",
                (subject.strip(),),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM knowledge_nodes ORDER BY id ASC").fetchall()
    return {"nodes": [_serialize_node(r) for r in rows]}


@router.post("/nodes")
def create_knowledge_node(body: NodeCreateBody):
    """新增知识地图节点。"""
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO knowledge_nodes (
                space_id, subject, name, mastery, related_node_ids_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                body.space_id,
                body.subject.strip(),
                body.name.strip(),
                body.mastery,
                json.dumps(body.related_node_ids),
                now_iso(),
            ),
        )
        row = conn.execute("SELECT * FROM knowledge_nodes WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _serialize_node(row)


@router.put("/nodes/{node_id}")
def update_knowledge_node(node_id: int, body: NodeUpdateBody):
    """更新知识地图节点的掌握度或关联线。"""
    with db_session() as conn:
        existing = conn.execute("SELECT * FROM knowledge_nodes WHERE id = ?", (node_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到该知识点节点")
        conn.execute(
            """
            UPDATE knowledge_nodes SET
                name = ?, subject = ?, mastery = ?, related_node_ids_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                body.name.strip() if body.name is not None else existing["name"],
                body.subject.strip() if body.subject is not None else existing["subject"],
                body.mastery if body.mastery is not None else existing["mastery"],
                json.dumps(body.related_node_ids) if body.related_node_ids is not None else existing["related_node_ids_json"],
                now_iso(),
                node_id,
            ),
        )
        updated = conn.execute("SELECT * FROM knowledge_nodes WHERE id = ?", (node_id,)).fetchone()
    return _serialize_node(updated)


@router.delete("/nodes/{node_id}")
def delete_knowledge_node(node_id: int):
    """删除知识地图节点。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM knowledge_nodes WHERE id = ?", (node_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该知识点节点")
    return {"ok": True}


@router.post("/feynman")
async def run_feynman_coach(body: FeynmanBody):
    """
    方案 B · 费曼教练过关舱：
    - 仅传 topic：AI 扮演好奇同桌发问；
    - 传入 user_explanation：返回 3 维体检报告，若 save_gap_card=True 则自动把盲区闪卡入库。
    """
    with db_session() as conn:
        # 顺带从本地 notes 查找同名或相关摘要作为上下文
        note_rows = conn.execute(
            "SELECT title, summary FROM notes WHERE title LIKE ? OR subject = ? LIMIT 3",
            (f"%{body.topic}%", body.subject),
        ).fetchall()
        ctx = "\n".join(f"{r['title']}：{r['summary']}" for r in note_rows)

    try:
        with db_session() as conn:
            res = await feynman_coach_evaluate(
                conn,
                topic=body.topic.strip(),
                context_notes=ctx,
                user_explanation=body.user_explanation.strip() or None,
            )
    except LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if body.save_gap_card and res.get("gap_flashcard"):
        with db_session() as conn:
            gc = res["gap_flashcard"]
            conn.execute(
                """
                INSERT INTO flashcards (subject, front, back, tip, due_date, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    body.subject or "综合",
                    gc.get("front") or f"关于《{body.topic}》的易错盲区",
                    gc.get("back") or res.get("feedback", ""),
                    gc.get("tip") or "",
                    date.today().isoformat(),
                    now_iso(),
                ),
            )
            res["gap_card_saved"] = True

    return {"ok": True, **res}
