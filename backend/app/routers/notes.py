"""
ScholarPilot 阶段 2：知识笔记（D 盘 .md 文件读写）、翻笔记问答（RAG）、一键制卡/出题
以及方案 A（全能资料消化炉 & 新旧文件找不同）路由
"""

from datetime import date, datetime
import json
from pathlib import Path
import re
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from app.config import note_path
from app.ai_study import (
    diff_two_documents,
    digest_material_to_bundle,
    generate_flashcards_from_note,
    generate_quiz_from_note,
    rag_answer_from_notes,
)
from app.config import NOTES_DIR
from app.database import db_session, now_iso, record_daily_activity
from app.doc_parser import DocParseError, extract_text_from_file
from app.llm_client import LLMError
from app.search_engine import delete_search_doc, search_notes_for_rag, upsert_search_doc

router = APIRouter(prefix="/api/notes", tags=["notes"])


class NoteCreateBody(BaseModel):
    """手动新建或编辑笔记请求体。"""

    title: str = Field(..., min_length=1, max_length=120)
    subject: str = Field(default="综合", max_length=40)
    domain_mode: str = Field(default="general", max_length=30)
    tags: list[str] = Field(default_factory=list)
    summary: str = Field(default="", max_length=500)
    content: str = Field(..., min_length=1)
    space_id: int | None = None


class NoteUpdateBody(BaseModel):
    """更新笔记标题、学科、标签或 Markdown 正文。"""

    title: str | None = Field(default=None, min_length=1, max_length=120)
    subject: str | None = Field(default=None, max_length=40)
    tags: list[str] | None = None
    summary: str | None = None
    content: str | None = None


class AskNotesBody(BaseModel):
    """翻笔记提问请求体。"""

    question: str = Field(..., min_length=1, max_length=500)
    subject: str = Field(default="", max_length=40)


class DiffTextBody(BaseModel):
    """纯文本方式的新旧文件对比请求体。"""

    old_name: str = Field(default="旧版文件", max_length=100)
    old_text: str = Field(..., min_length=5)
    new_name: str = Field(default="新版文件", max_length=100)
    new_text: str = Field(..., min_length=5)


def _slugify(title: str) -> str:
    """将笔记标题清洗为安全的 Windows 文件名。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", title).strip(" .")
    return cleaned[:50] or "未命名笔记"


def _write_markdown_file(
    file_path: Path,
    title: str,
    subject: str,
    domain_mode: str,
    tags: list[str],
    summary: str,
    body: str,
    created_at: str,
) -> None:
    """将笔记以开放标准的 YAML Frontmatter + Markdown 正文写入 D 盘。"""
    tags_str = ", ".join(tags) if tags else subject
    md_text = f"""---
title: "{title.replace('"', "'")}"
subject: "{subject}"
domain_mode: "{domain_mode}"
tags: [{tags_str}]
created_at: "{created_at}"
---

# {title}

{f'> **一句话摘要**：{summary}' if summary else ''}

{body}
"""
    file_path.write_text(md_text, encoding="utf-8")


def _extract_markdown_body(raw_md: str) -> str:
    """读取磁盘 .md 文件时剥离顶部 YAML Frontmatter，方便编辑器直接展示正文。"""
    if raw_md.startswith("---"):
        end_idx = raw_md.find("\n---", 3)
        if end_idx != -1:
            return raw_md[end_idx + 4 :].lstrip("\r\n")
    return raw_md


def _serialize_note(row) -> dict:
    """将数据库 notes 行转为前端标准对象。"""
    d = dict(row)
    try:
        d["tags"] = json.loads(d.pop("tags_json", "[]") or "[]")
    except json.JSONDecodeError:
        d["tags"] = []
    return d


@router.get("")
def list_notes(subject: str = Query(default=""), q: str = Query(default="")):
    """列出全部知识笔记，支持按学科过滤和关键词搜索。"""
    clauses = []
    params: list = []
    if subject.strip():
        clauses.append("subject = ?")
        params.append(subject.strip())
    if q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(title LIKE ? OR summary LIKE ? OR tags_json LIKE ? OR subject LIKE ?)")
        params.extend([like, like, like, like])

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    with db_session() as conn:
        rows = conn.execute(f"SELECT * FROM notes {where_sql} ORDER BY id DESC", params).fetchall()
        subj_rows = conn.execute(
            "SELECT DISTINCT subject FROM notes WHERE TRIM(subject) != '' ORDER BY subject ASC"
        ).fetchall()

    return {
        "notes": [_serialize_note(r) for r in rows],
        "subjects": [r["subject"] for r in subj_rows],
    }


@router.get("/{note_id}")
def get_note_detail(note_id: int):
    """读取单篇笔记详情及本地 .md 文件正文。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该笔记")
        note = _serialize_note(row)

    file_path = note_path(note["file_path"])
    raw_md = file_path.read_text(encoding="utf-8") if file_path.is_file() else ""
    note["raw_markdown"] = raw_md
    note["content"] = _extract_markdown_body(raw_md)
    return note


@router.post("")
def create_note(body: NoteCreateBody):
    """新建一篇笔记并实时写入 D 盘 data/notes/ 目录。"""
    ts = now_iso()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_path = NOTES_DIR / f"{stamp}_{_slugify(body.title)}.md"
    _write_markdown_file(
        file_path=file_path,
        title=body.title.strip(),
        subject=body.subject.strip() or "综合",
        domain_mode=body.domain_mode,
        tags=body.tags,
        summary=body.summary.strip(),
        body=body.content.strip(),
        created_at=ts,
    )

    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO notes (
                title, file_path, domain_mode, tags_json, summary,
                space_id, subject, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                body.title.strip(),
                file_path.name,
                body.domain_mode,
                json.dumps(body.tags, ensure_ascii=False),
                body.summary.strip(),
                body.space_id,
                body.subject.strip() or "综合",
                ts,
                ts,
            ),
        )
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (cur.lastrowid,)).fetchone()
        upsert_search_doc(
            conn,
            "notes",
            int(row["id"]),
            body.title.strip(),
            f"{body.summary.strip()}\n{' '.join(body.tags)}\n{body.content.strip()}",
            meta=body.subject.strip() or "综合",
        )
    res = _serialize_note(row)
    res["content"] = body.content.strip()
    return res


@router.put("/{note_id}")
def update_note(note_id: int, body: NoteUpdateBody):
    """更新笔记元数据并把修改同步写回 D 盘对应的 .md 文件。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该笔记")
        existing = _serialize_note(row)

        new_title = body.title.strip() if body.title is not None else existing["title"]
        new_subject = body.subject.strip() if body.subject is not None else (existing.get("subject") or "综合")
        new_tags = body.tags if body.tags is not None else existing["tags"]
        new_summary = body.summary.strip() if body.summary is not None else (existing.get("summary") or "")

        file_path = note_path(existing["file_path"])
        old_content = _extract_markdown_body(file_path.read_text(encoding="utf-8")) if file_path.is_file() else ""
        new_content = body.content.strip() if body.content is not None else old_content

        _write_markdown_file(
            file_path=file_path,
            title=new_title,
            subject=new_subject,
            domain_mode=existing.get("domain_mode") or "general",
            tags=new_tags,
            summary=new_summary,
            body=new_content,
            created_at=existing["created_at"],
        )

        conn.execute(
            """
            UPDATE notes SET
                title = ?, subject = ?, tags_json = ?, summary = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_title, new_subject, json.dumps(new_tags, ensure_ascii=False), new_summary, now_iso(), note_id),
        )
        updated = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        upsert_search_doc(
            conn,
            "notes",
            int(updated["id"]),
            new_title,
            f"{new_summary}\n{' '.join(new_tags)}\n{new_content}",
            meta=new_subject,
        )

    res = _serialize_note(updated)
    res["content"] = new_content
    return res


@router.delete("/{note_id}")
def delete_note(note_id: int):
    """删除笔记记录及对应的 D 盘 .md 文件。"""
    with db_session() as conn:
        row = conn.execute("SELECT file_path FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该笔记")
        fp = note_path(row["file_path"])
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        delete_search_doc(conn, "notes", note_id)
    if fp.is_file():
        fp.unlink(missing_ok=True)
    return {"ok": True}


@router.post("/ask")
async def ask_my_notes(body: AskNotesBody):
    """翻笔记提问（本地 RAG）：使用阶段 4 中文切词引擎筛选最相关笔记喂给 AI，只据用户笔记回答。"""
    with db_session() as conn:
        candidates = search_notes_for_rag(
            conn,
            query=body.question,
            subject=body.subject.strip(),
            limit=5,
        )
        try:
            res = await rag_answer_from_notes(conn, question=body.question, candidate_notes=candidates)
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return res


@router.post("/{note_id}/generate-cards")
async def note_to_flashcards(note_id: int):
    """一键把单篇笔记拆成记忆闪卡并写入 flashcards 表。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该笔记")
        note = _serialize_note(row)
        fp = note_path(note["file_path"])
        content = _extract_markdown_body(fp.read_text(encoding="utf-8")) if fp.is_file() else note.get("summary", "")

    # 释放数据库连接后再等待大模型回复，拿到结果后再短事务入库
    try:
        with db_session() as conn:
            cards = await generate_flashcards_from_note(conn, title=note["title"], content=content, count=6)
    except LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    ts = now_iso()
    today_str = date.today().isoformat()
    inserted = []
    with db_session() as conn:
        for c in cards:
            cur = conn.execute(
                """
                INSERT INTO flashcards (
                    note_id, subject, front, back, tip, due_date, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    note_id,
                    note.get("subject") or "综合",
                    c["front"],
                    c["back"],
                    c.get("tip", ""),
                    today_str,
                    ts,
                ),
            )
            upsert_search_doc(
                conn,
                "flashcards",
                int(cur.lastrowid),
                c["front"],
                f"{c['back']} {c.get('tip', '')}",
                meta=f"{note.get('subject') or '综合'} · 下次 {today_str}",
            )
            inserted.append({"id": cur.lastrowid, **c})

    return {"ok": True, "count": len(inserted), "flashcards": inserted}


@router.post("/{note_id}/generate-quiz")
async def note_to_quiz(note_id: int):
    """一键根据单篇笔记出 5 道带大白话解析的四选一自测题。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该笔记")
        note = _serialize_note(row)
        fp = note_path(note["file_path"])
        content = _extract_markdown_body(fp.read_text(encoding="utf-8")) if fp.is_file() else note.get("summary", "")

    try:
        with db_session() as conn:
            quiz = await generate_quiz_from_note(conn, title=note["title"], content=content, count=5)
    except LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with db_session() as conn:
        record_daily_activity(conn, quizzes_done=1)

    return {"ok": True, "subject": note.get("subject") or "综合", "quiz": quiz}


@router.post("/digest")
async def digest_uploaded_material(
    file: UploadFile = File(...),
    subject: str = Form(default=""),
):
    """
    方案 A · 全能资料消化炉：
    上传 PDF / Word / PPT / TXT / 图片截图 -> 提取文字或走多模态识图 ->
    AI 一次性产出「笔记(.md入库) + 记忆闪卡(入库) + 自测题 + 关键日期」。
    """
    content_bytes = await file.read()
    if not content_bytes:
        raise HTTPException(status_code=400, detail="上传的文件是空的。")

    filename = file.filename or "未命名资料"
    try:
        parsed = extract_text_from_file(filename, content_bytes)
    except DocParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    img_b64 = None
    img_mime = None
    if parsed["kind"] == "image" and parsed.get("images"):
        img_b64 = parsed["images"][0]["image_base64"]
        img_mime = parsed["images"][0]["image_mime"]

    with db_session() as conn:
        try:
            bundle = await digest_material_to_bundle(
                conn,
                filename=filename,
                text=parsed.get("text"),
                image_base64=img_b64,
                image_mime=img_mime,
                subject=subject.strip(),
            )
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # 1. 将整理好的笔记写入 D 盘 .md 并登记 notes 表（短事务写库）
    ts = now_iso()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_path = NOTES_DIR / f"{stamp}_{_slugify(bundle['title'])}.md"
    _write_markdown_file(
        file_path=file_path,
        title=bundle["title"],
        subject=bundle["subject"],
        domain_mode="general",
        tags=bundle["tags"],
        summary=bundle["summary"],
        body=bundle["markdown_body"],
        created_at=ts,
    )
    with db_session() as conn:
        cur_note = conn.execute(
            """
            INSERT INTO notes (
                title, file_path, domain_mode, tags_json, summary, subject, created_at, updated_at
            ) VALUES (?, ?, 'general', ?, ?, ?, ?, ?)
            """,
            (
                bundle["title"],
                file_path.name,
                json.dumps(bundle["tags"], ensure_ascii=False),
                bundle["summary"],
                bundle["subject"],
                ts,
                ts,
            ),
        )
        note_id = cur_note.lastrowid
        upsert_search_doc(
            conn,
            "notes",
            int(note_id),
            bundle["title"],
            f"{bundle['summary']}\n{' '.join(bundle['tags'])}\n{bundle['markdown_body']}",
            meta=bundle["subject"],
        )

        # 2. 将生成的闪卡直接入库 flashcards 表
        today_str = date.today().isoformat()
        saved_cards = []
        for c in bundle["flashcards"]:
            cur_c = conn.execute(
                """
                INSERT INTO flashcards (note_id, subject, front, back, tip, due_date, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (note_id, bundle["subject"], c["front"], c["back"], c.get("tip", ""), today_str, ts),
            )
            upsert_search_doc(
                conn,
                "flashcards",
                int(cur_c.lastrowid),
                c["front"],
                f"{c['back']} {c.get('tip', '')}",
                meta=f"{bundle['subject']} · 下次 {today_str}",
            )
            saved_cards.append({"id": cur_c.lastrowid, **c})

    return {
        "ok": True,
        "note": {
            "id": note_id,
            "title": bundle["title"],
            "subject": bundle["subject"],
            "summary": bundle["summary"],
            "file_path": file_path.name,
            "tags": bundle["tags"],
            "content": bundle["markdown_body"],
        },
        "flashcards": saved_cards,
        "quiz": bundle["quiz"],
        "extracted_events": bundle["extracted_events"],
    }


@router.post("/diff-text")
async def diff_documents_by_text(body: DiffTextBody):
    """方案 A · 新旧文件找不同（文本直贴对比）。"""
    with db_session() as conn:
        try:
            res = await diff_two_documents(
                conn,
                old_name=body.old_name,
                old_text=body.old_text,
                new_name=body.new_name,
                new_text=body.new_text,
            )
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **res}


@router.post("/diff-files")
async def diff_documents_by_files(
    old_file: UploadFile = File(...),
    new_file: UploadFile = File(...),
):
    """方案 A · 新旧文件找不同（直接上传两份 PDF/Word/TXT 对比）。"""
    old_bytes = await old_file.read()
    new_bytes = await new_file.read()
    try:
        old_parsed = extract_text_from_file(old_file.filename or "旧文件", old_bytes)
        new_parsed = extract_text_from_file(new_file.filename or "新文件", new_bytes)
    except DocParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not old_parsed.get("text") or not new_parsed.get("text"):
        raise HTTPException(status_code=400, detail="文件对比目前需要可提取文字的 PDF/Word/TXT 文档。")

    with db_session() as conn:
        try:
            res = await diff_two_documents(
                conn,
                old_name=old_file.filename or "旧版文件",
                old_text=old_parsed["text"],
                new_name=new_file.filename or "新版文件",
                new_text=new_parsed["text"],
            )
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **res}
