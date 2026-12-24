"""本地题库、备卷和作答。所有数据只属于当前单人资料目录。"""

import json
import sqlite3
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.answer_rules import answer_known, set_answer
from app.database import db_session, now_iso
from app.preparation import replenish, revise
from app.studio.compiler import serialize_tool_detail
from app.studio.grader import _grade_objective_item, evaluate_and_submit_exam
from app.study_bank import (
    bank,
    check_figure,
    commit_material,
    dump,
    parse_material,
    preview,
)

router = APIRouter(prefix="/api/studio/prep")


def get(db, table, key, column="id"):
    row = db.execute(f"SELECT * FROM {table} WHERE {column}=?", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "记录不存在，请刷新")
    return row


def rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]


@router.get("")
def overview():
    with db_session() as db:
        spaces = rows(
            db, "SELECT id,name,target_date FROM learning_spaces ORDER BY id DESC"
        )
        books = rows(db, "SELECT id,book_title,chapters_json FROM textbook_syllabi")
        for book in books:
            book["chapters"] = [
                c.get("name")
                for c in json.loads(book.pop("chapters_json"))
                if isinstance(c, dict)
            ]
        goals = rows(
            db,
            """SELECT g.*,s.name,s.target_date, count(DISTINCT q.id) AS total,
                      count(DISTINCT CASE WHEN json_extract(q.payload,'$.content.answer_status')='pending' THEN q.id END) AS pending
                      FROM study_goals g JOIN learning_spaces s ON s.id=g.space_id
                      LEFT JOIN question_topics t ON t.goal_id=g.id LEFT JOIN questions q ON t.question_id=q.id
                      GROUP BY g.id ORDER BY g.id DESC""",
        )
        for g in goals:
            g["spec"] = json.loads(g["spec"])
        jobs = rows(
            db,
            """SELECT j.* FROM preparation_jobs j JOIN study_goals g ON j.goal_id=g.id
                           WHERE j.revision=g.revision AND j.id IN
                           (SELECT MAX(id) FROM preparation_jobs GROUP BY goal_id,kind) ORDER BY j.id DESC""",
        )
        papers = rows(
            db,
            """SELECT p.*, t.title, count(i.id) AS total,
                         sum(CASE WHEN i.user_state_json!='{}' THEN 1 ELSE 0 END) AS answered,
                         MIN(CASE WHEN i.user_state_json='{}' THEN i.global_index+1 END) AS next
                         FROM paper_versions p JOIN studio_tools t ON p.tool_id=t.id
                         JOIN studio_items i ON i.tool_id=p.tool_id WHERE p.state IN ('active','ready')
                         GROUP BY p.tool_id ORDER BY p.state,t.updated_at DESC,p.tool_id""",
        )
        attempts = rows(
            db,
            """SELECT a.id,a.tool_id,t.title,a.updated_at,p.goal_id,
                           json_extract(a.report,'$.raw_score') score,json_extract(a.report,'$.full_score') total
                           FROM exam_attempts a JOIN studio_tools t ON t.id=a.tool_id
                           JOIN paper_versions p ON p.tool_id=a.tool_id WHERE a.report IS NOT NULL ORDER BY a.id DESC""",
        )
        nodes = rows(
            db,
            "SELECT id,space_id,name FROM knowledge_nodes WHERE space_id IS NOT NULL",
        )
        return {
            "goals": goals,
            "spaces": spaces,
            "books": books,
            "nodes": nodes,
            "jobs": jobs,
            "papers": papers,
            "attempts": attempts,
        }


class Goal(BaseModel):
    id: int | None = None
    space_id: int | None = None
    name: str = Field(default="", max_length=80)
    target_date: str = Field(default="", max_length=10)
    chapter: str = Field(min_length=1, max_length=80)
    enabled: bool = False
    syllabus_id: int | None = None
    book_title: str = Field(default="", max_length=100)
    chapter_list: str = Field(default="", max_length=12000)
    node_id: int | None = None
    spec: dict[Literal["choice", "multi_choice", "judge"], int] = {}


@router.post("/goals")
def save_goal(body: Goal):
    if (
        not body.chapter.strip()
        or any(v < 0 for v in body.spec.values())
        or sum(body.spec.values()) > 100
    ):
        raise HTTPException(400, "请选择章节，模拟卷总题数应在 0～100 之间")
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        ts, sid = now_iso(), body.space_id
        if sid:
            get(db, "learning_spaces", sid)
        elif body.name.strip() and not body.id:
            sid = db.execute(
                """INSERT INTO learning_spaces(name,target_date,created_at,updated_at)
                               VALUES(?,?,?,?)""",
                (body.name.strip(), body.target_date, ts, ts),
            ).lastrowid
        else:
            raise HTTPException(400, "请选择备考空间或输入名称")
        if body.syllabus_id:
            get(db, "textbook_syllabi", body.syllabus_id)
        elif body.book_title.strip():
            names = list(
                dict.fromkeys(
                    n.strip() for n in body.chapter_list.splitlines() if n.strip()
                )
            )
            if (
                body.chapter.strip() not in names
                or any(len(n) > 100 for n in names)
                or len(names) > 200
            ):
                raise HTTPException(
                    400, "请按行填写目录，所选章节必须在目录内（最多 200 行）"
                )
            chapters = [{"name": n, "sections": []} for n in names]
            body.syllabus_id = db.execute(
                """INSERT INTO textbook_syllabi(book_title,chapters_json,style_notes,created_at,updated_at)
                                           VALUES(?,?,?,?,?)""",
                (body.book_title.strip(), dump(chapters), "本地录入目录", ts, ts),
            ).lastrowid
        if body.node_id and get(db, "knowledge_nodes", body.node_id)["space_id"] != sid:
            raise HTTPException(400, "知识点不在当前空间")
        values = (
            sid,
            body.chapter.strip(),
            body.enabled,
            body.syllabus_id,
            body.node_id,
            dump(body.spec),
        )
        try:
            if body.id:
                gid = body.id
                old = get(db, "study_goals", gid)
                if old["space_id"] != sid:
                    raise HTTPException(409, "请在目标空间另建范围")
                if (
                    old["space_id"],
                    old["chapter"],
                    old["enabled"],
                    old["syllabus_id"],
                    old["node_id"],
                    old["spec"],
                ) == values:
                    return {"id": gid}
                db.execute(
                    """UPDATE study_goals SET space_id=?,chapter=?,enabled=?,syllabus_id=?,node_id=?,
                           spec=?,updated_at=? WHERE id=?""",
                    (*values, ts, gid),
                )
            else:
                gid = db.execute(
                    """INSERT INTO study_goals(space_id,chapter,enabled,syllabus_id,node_id,spec,updated_at)
                                    VALUES(?,?,?,?,?,?,?)""",
                    (*values, ts),
                ).lastrowid
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "此空间已有同名章节") from exc
        revise(db, gid)
        return {"id": gid}


@router.post("/jobs/{jid}/{action}")
def manage_job(jid: int, action: Literal["retry", "cancel"]):
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        j = get(db, "preparation_jobs", jid)
        g = get(db, "study_goals", j["goal_id"])
        if not g["enabled"] or g["revision"] != j["revision"] or j["state"] == "done":
            raise HTTPException(409, "该任务已经结束")
        db.execute(
            "UPDATE preparation_jobs SET state=?,lease=0,retries=0,progress=0,message='',updated_at=? WHERE id=?",
            ("queued" if action == "retry" else "cancelled", now_iso(), jid),
        )
        return {"ok": True}


@router.post("/goals/{gid}/import")
def material(
    gid: int,
    text: str = Form(""),
    keys: str = Form(""),
    file: Annotated[UploadFile | None, File()] = None,
    confirm: str = Form(""),
):
    raw = file.file.read(15 * 1024 * 1024 + 1) if file else b""
    if len(raw) > 15 * 1024 * 1024:
        raise HTTPException(413, "请将文件拆成 15 MB 以内的部分")
    try:
        parsed = parse_material(
            Path(file.filename).name if file and file.filename else "", raw, text, keys
        )
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            400, "文件结构无法识别，请核对原文件或改用粘贴文本"
        ) from exc
    with db_session() as db:
        if confirm:
            db.execute("BEGIN IMMEDIATE")
        goal = get(db, "study_goals", gid)
        result = preview(db, gid, parsed)
        token = f"{gid}-{goal['revision']}-{parsed['fingerprint']}"
        if not confirm:
            candidates = []
            for node in db.execute(
                "SELECT id,name,linked_note_ids_json FROM knowledge_nodes WHERE space_id=?",
                (goal["space_id"],),
            ):
                name = node["name"].strip()
                if len(name) < 2:
                    continue
                match = next(
                    (
                        it["content"]
                        for it in parsed["items"]
                        if name in it["content"]["prompt"]
                    ),
                    None,
                )
                if not match:
                    continue
                notes = []
                for nid in json.loads(node["linked_note_ids_json"] or "[]")[:10]:
                    r = db.execute(
                        "SELECT title,summary FROM notes WHERE id=?", (nid,)
                    ).fetchone()
                    if r and name in (r["summary"] or ""):
                        start = max(0, r["summary"].index(name) - 20)
                        notes.append(
                            r["title"] + " · " + r["summary"][start : start + 80]
                        )
                candidates.append(
                    {"name": name, "number": match["source_number"], "notes": notes}
                )
            return {**result, "token": token, "candidates": candidates[:8]}
        if confirm != token:
            raise HTTPException(409, "资料或章节已变动，请重新预览")
        try:
            return commit_material(db, goal, result)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@router.get("/goals/{gid}/questions")
def questions(gid: int):
    with db_session() as db:
        get(db, "study_goals", gid)
        return {
            "items": bank(db, gid),
            "sources": rows(
                db,
                "SELECT id,filename,report,created_at FROM question_sources WHERE goal_id=?",
                (gid,),
            ),
        }


class Correction(BaseModel):
    revision: int
    answer: str = Field(max_length=30)
    figure: str = Field(default="", max_length=820000)
    difficulty: Literal["基础", "提高", "综合"] = "基础"


@router.put("/questions/{qid}")
def verify(qid: int, body: Correction):
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        q = get(db, "questions", qid)
        if body.revision != q["revision"]:
            raise HTTPException(409, "此题已更新，请刷新重试")
        item = json.loads(q["payload"])
        c = item["content"]
        if c.get("structural_error"):
            raise HTTPException(400, "题干、图片或选项缺失，请修正原文后重新导入")
        if body.figure:
            try:
                check_figure(body.figure)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            c.update(figure=body.figure, needs_figure=False)
        if c.get("needs_figure"):
            raise HTTPException(400, "请补充题图后再核对答案")
        set_answer(item, [body.answer])
        if not answer_known(item["atomType"], c):
            raise HTTPException(400, "请填写对应的选项字母或正确、错误")
        c.update(confirmed_at=now_iso(), difficulty=body.difficulty)
        db.execute(
            "UPDATE questions SET payload=?,revision=revision+1,updated_at=? WHERE id=?",
            (dump(item), now_iso(), qid),
        )
        for g in db.execute(
            "SELECT DISTINCT goal_id FROM question_topics WHERE question_id=?", (qid,)
        ).fetchall():
            revise(db, g[0])
        return {"ok": True}


def detail(db, attempt):
    tool = get(db, "studio_tools", attempt["tool_id"])
    paper = get(db, "paper_versions", tool["id"], "tool_id")
    data = serialize_tool_detail(db, tool)
    snapshot = json.loads(attempt["snapshot"] or "{}")
    for item in data["items"]:
        if attempt["report"]:
            item["user_state"] = snapshot[str(item["id"])]
        elif paper["kind"] == "exam" or not item["user_state"].get("gradeStatus"):
            c = item["content"]
            item["content"] = {
                k: c[k]
                for k in (
                    "prompt",
                    "options",
                    "source_number",
                    "source_page",
                    "bank_id",
                    "revision",
                    "figure",
                )
                if k in c
            }
            item["content"]["sources"] = [
                {k: s.get(k) for k in ("name", "page", "number", "line")}
                for s in c["sources"]
            ]
    return {
        "id": attempt["id"],
        "version": attempt["version"],
        "tool_id": tool["id"],
        "kind": paper["kind"],
        "title": tool["title"],
        "items": data["items"],
        "report": json.loads(attempt["report"] or "null"),
    }


@router.post("/papers/{tid}/open")
def open_paper(tid: int, redo: bool = False):
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        paper = get(db, "paper_versions", tid, "tool_id")
        active = db.execute(
            "SELECT * FROM exam_attempts WHERE tool_id=? AND report IS NULL", (tid,)
        ).fetchone()
        if active:
            return detail(db, active)
        if paper["state"] == "retired" or (paper["state"] == "submitted" and not redo):
            raise HTTPException(409, "该卷已更新或已提交，请从列表重新选择")
        ts = now_iso()
        db.execute("UPDATE paper_versions SET state='active' WHERE tool_id=?", (tid,))
        db.execute(
            "UPDATE studio_items SET user_state_json='{}' WHERE tool_id=?", (tid,)
        )
        db.execute(
            "UPDATE studio_tools SET exam_state_json='{}',updated_at=? WHERE id=?",
            (ts, tid),
        )
        aid = db.execute(
            "INSERT INTO exam_attempts(tool_id,started_at,updated_at) VALUES(?,?,?)",
            (tid, ts, ts),
        ).lastrowid
        return detail(db, get(db, "exam_attempts", aid))


@router.get("/attempts/{aid}")
def history(aid: int):
    with db_session() as db:
        return detail(db, get(db, "exam_attempts", aid))


class Answer(BaseModel):
    version: int
    operation: str = Field(min_length=1, max_length=100)
    item_id: int
    selected: list[int] = Field(max_length=8)


@router.put("/attempts/{aid}")
def save_answer(aid: int, body: Answer):
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        a = get(db, "exam_attempts", aid)
        prior = db.execute(
            "SELECT payload FROM answer_operations WHERE attempt_id=? AND op_id=?",
            (aid, body.operation),
        ).fetchone()
        payload = dump(body.model_dump())
        if prior and prior[0] == payload:
            return detail(db, a)
        if prior or a["version"] != body.version or a["report"]:
            raise HTTPException(409, "进度已变化，请重新打开以免覆盖其他设备的答案")
        r = get(db, "studio_items", body.item_id)
        typ, c = r["atom_type"], json.loads(r["content_json"])
        if r["tool_id"] != a["tool_id"] or not answer_known(typ, c):
            raise HTTPException(409, "题目不在该卷内或尚未核验")
        ids = sorted(set(body.selected))
        if (
            not ids
            or (typ != "multi_choice" and len(ids) != 1)
            or min(ids) < 0
            or max(ids) >= (2 if typ == "judge" else len(c["options"]))
        ):
            raise HTTPException(400, "请检查选项")
        if typ == "judge":
            state = {"judgePicked": ids[0] == 0}
        elif typ == "multi_choice":
            state = {"selectedIndices": ids}
        else:
            state = {"selectedIdx": ids[0]}
        if get(db, "paper_versions", a["tool_id"], "tool_id")["kind"] == "practice":
            if not json.loads(r["user_state_json"]).get("gradeStatus"):
                from app.database import record_daily_activity

                record_daily_activity(db, quizzes_done=1)
            state["gradeStatus"] = _grade_objective_item(
                dict(r, user_state_json=dump(state))
            )[2]
        ts = now_iso()
        db.execute(
            "UPDATE studio_items SET user_state_json=?,updated_at=? WHERE id=?",
            (dump(state), ts, body.item_id),
        )
        db.execute(
            "UPDATE studio_tools SET updated_at=? WHERE id=?", (ts, a["tool_id"])
        )
        db.execute(
            "INSERT INTO answer_operations VALUES(?,?,?)",
            (aid, body.operation, payload),
        )
        db.execute(
            "UPDATE exam_attempts SET version=version+1,updated_at=? WHERE id=?",
            (ts, aid),
        )
        return detail(db, get(db, "exam_attempts", aid))


@router.post("/attempts/{aid}/submit")
async def submit(aid: int, version: int):
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        a = get(db, "exam_attempts", aid)
        if a["report"]:
            return detail(db, a)
        if version != a["version"]:
            raise HTTPException(409, "有其他设备更新了进度，请重新打开")
        tid = a["tool_id"]
        paper = get(db, "paper_versions", tid, "tool_id")
        report = await evaluate_and_submit_exam(db, tid, grade_subjective=False)
        snapshot = {
            r["id"]: json.loads(r["user_state_json"])
            for r in db.execute(
                "SELECT id,user_state_json FROM studio_items WHERE tool_id=?", (tid,)
            )
        }
        db.execute(
            "UPDATE exam_attempts SET report=?,snapshot=?,updated_at=? WHERE id=?",
            (dump(report), dump(snapshot), now_iso(), aid),
        )
        db.execute(
            "UPDATE paper_versions SET state='submitted' WHERE tool_id=?", (tid,)
        )
        replenish(db, paper)
        return detail(db, get(db, "exam_attempts", aid))
