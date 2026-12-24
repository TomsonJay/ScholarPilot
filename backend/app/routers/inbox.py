"""
ScholarPilot 日常信息收集箱路由
负责接收杂乱文本（通知、政策、群消息、学习片段），调用 AI 提炼核心要点与日期节点，
并支持一键转为日程事件或沉淀为 D 盘本地 Markdown 知识笔记。
"""

from datetime import datetime
import json
import re
from fastapi import APIRouter, HTTPException, Query

from app.ai_analyzer import analyze_inbox_content
from app.config import NOTES_DIR
from app.database import db_session, now_iso
from app.llm_client import LLMError, has_active_profile
from app.radar_engine import extract_clean_article, fetch_html
from app.schemas import InboxClipUrlRequest, InboxCreate, InboxUpdate, PromoteEventRequest, PromoteNoteRequest
from app.search_engine import delete_search_doc, upsert_search_doc
from app.security import validate_external_url
from app.utils import enrich_event_row

router = APIRouter(prefix="/api/inbox", tags=["inbox"])


def _safe_json_loads(raw: str | None, default):
    """安全反序列化存储在 SQLite 中的 JSON 字符串字段。"""
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def serialize_inbox_row(row) -> dict:
    """将数据库收集箱行转为前端友好的嵌套结构。"""
    d = dict(row)
    d["ai_key_points"] = _safe_json_loads(d.pop("ai_key_points_json", "[]"), [])
    d["ai_extracted_events"] = _safe_json_loads(d.pop("ai_extracted_events_json", "[]"), [])
    d["tags"] = _safe_json_loads(d.pop("tags_json", "[]"), [])
    d["is_archived"] = bool(d.get("is_archived"))
    return d


def _slugify_filename(title: str) -> str:
    """把中文或英文标题清洗为安全的文件名片段，剔除 Windows 非法字符。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", title).strip(" .")
    return cleaned[:50] or "未命名笔记"


@router.get("")
def list_inbox_items(
    archived: str = Query(default="0", pattern="^(0|1|all)$"),
    q: str = Query(default=""),
):
    """查询收集箱条目，支持归档过滤与关键词搜索（匹配标题、原文、AI 摘要）。"""
    clauses = []
    params: list = []

    if archived in ("0", "1"):
        clauses.append("is_archived = ?")
        params.append(int(archived))

    if q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(title LIKE ? OR raw_content LIKE ? OR ai_summary LIKE ? OR tags_json LIKE ?)")
        params.extend([like, like, like, like])

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    with db_session() as conn:
        rows = conn.execute(
            f"SELECT * FROM inbox_items {where_sql} ORDER BY id DESC",
            params,
        ).fetchall()

    return {"items": [serialize_inbox_row(r) for r in rows]}


@router.post("")
async def create_inbox_item(body: InboxCreate):
    """
    新增收集箱条目：
    - 无论是否配置 API Key 或 AI 调用是否成功，原始内容都会先稳妥存入数据库，绝不丢失用户输入；
    - 如果 auto_analyze=True 且已有可用大模型 Key，则立即执行 AI 提炼分析。
    """
    ts = now_iso()
    initial_title = body.title.strip() or body.raw_content.strip().splitlines()[0][:32]

    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO inbox_items (
                title, raw_content, source_type, ai_status, created_at, updated_at
            ) VALUES (?, ?, ?, 'pending', ?, ?)
            """,
            (initial_title, body.raw_content.strip(), body.source_type, ts, ts),
        )
        item_id = cur.lastrowid
        upsert_search_doc(
            conn,
            "inbox",
            int(item_id),
            initial_title,
            body.raw_content.strip(),
            meta=body.source_type,
        )

    ai_notice = ""
    if body.auto_analyze:
        # 检查是否已有配置好 Key 的模型；未配置时优雅跳过，留待用户配置后手动点解析
        with db_session() as conn:
            ready = has_active_profile(conn)
        if not ready:
            ai_notice = "已保存原文！你还没有配置大模型 API Key，配置后点击「AI 整理」即可自动提炼要点与时间。"
        else:
            try:
                await _run_ai_analysis_for_item(item_id)
            except LLMError as exc:
                ai_notice = f"原文已保存，但 AI 解析失败：{exc}"

    with db_session() as conn:
        row = conn.execute("SELECT * FROM inbox_items WHERE id = ?", (item_id,)).fetchone()
    return {"item": serialize_inbox_row(row), "notice": ai_notice}


async def _run_ai_analysis_for_item(item_id: int) -> None:
    """内部辅助函数：对指定收集箱条目执行 AI 提炼并回写数据库。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM inbox_items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该收集箱条目")
        title = row["title"]
        raw_content = row["raw_content"]
        source_type = row["source_type"]

    try:
        with db_session() as conn:
            result = await analyze_inbox_content(conn, title=title, raw_content=raw_content, source_type=source_type)
    except LLMError as exc:
        with db_session() as conn:
            conn.execute(
                "UPDATE inbox_items SET ai_status = 'failed', ai_summary = ?, updated_at = ? WHERE id = ?",
                (str(exc), now_iso(), item_id),
            )
        raise

    with db_session() as conn:
        conn.execute(
            """
            UPDATE inbox_items SET
                title = ?,
                ai_status = 'done',
                ai_summary = ?,
                ai_category = ?,
                ai_key_points_json = ?,
                ai_extracted_events_json = ?,
                tags_json = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                result["refined_title"] or title,
                result["summary"],
                result["category"],
                json.dumps(result["key_points"], ensure_ascii=False),
                json.dumps(result["extracted_events"], ensure_ascii=False),
                json.dumps(result["tags"], ensure_ascii=False),
                now_iso(),
                item_id,
            ),
        )
        upsert_search_doc(
            conn,
            "inbox",
            int(item_id),
            result["refined_title"] or title,
            f"{result['summary']}\n{raw_content}",
            meta=result["category"] or source_type,
        )


@router.post("/{item_id}/analyze")
async def analyze_inbox_item(item_id: int):
    """手动触发（或重试）某条收集箱记录的 AI 智能提炼。"""
    try:
        await _run_ai_analysis_for_item(item_id)
    except LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with db_session() as conn:
        row = conn.execute("SELECT * FROM inbox_items WHERE id = ?", (item_id,)).fetchone()
    return {"ok": True, "item": serialize_inbox_row(row)}


@router.post("/{item_id}/promote-event")
def promote_to_event(item_id: int, body: PromoteEventRequest):
    """将收集箱中提炼出的关键时间节点一键添加到日程与重大事件表。"""
    with db_session() as conn:
        existing = conn.execute("SELECT id FROM inbox_items WHERE id = ?", (item_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到该收集箱条目")

        ts = now_iso()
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
                body.event_date.strip(),
                body.priority,
                body.description.strip(),
                item_id,
                ts,
                ts,
            ),
        )
        ev_row = conn.execute("SELECT * FROM events WHERE id = ?", (cur.lastrowid,)).fetchone()
        upsert_search_doc(
            conn,
            "events",
            int(ev_row["id"]),
            ev_row["title"],
            f"{ev_row['description'] or ''}\n{ev_row['category']} {ev_row['event_date']}",
            meta=f"{ev_row['event_date']} · 待办",
        )
    return {"ok": True, "event": enrich_event_row(ev_row)}


@router.post("/{item_id}/promote-note")
def promote_to_note(item_id: int, body: PromoteNoteRequest | None = None):
    """
    将收集箱条目整理生成标准 Markdown 文件（含 YAML Frontmatter），
    直接写入 D:\\MovedWorkspace\\ScholarPilot\\data\\notes\\ 目录，并在 notes 表留档。
    """
    domain_mode = body.domain_mode if body else "general"
    with db_session() as conn:
        row = conn.execute("SELECT * FROM inbox_items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该收集箱条目")
        item = serialize_inbox_row(row)

    # 1. 生成带时间戳的 Markdown 文件名，避免重名覆盖
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = _slugify_filename(item["title"])
    filename = f"{stamp}_{safe_name}.md"
    file_path = NOTES_DIR / filename

    # 2. 拼装开放标准的 Markdown 内容（用 Obsidian 等任意工具都能直接打开）
    tags_yaml = ", ".join(item["tags"]) if item["tags"] else item.get("ai_category") or "未分类"
    points_md = "\n".join(f"- {p}" for p in item["ai_key_points"]) if item["ai_key_points"] else "- （暂无提取要点）"
    events_md = (
        "\n".join(f"- **{ev.get('event_date', '')}**｜{ev.get('title', '')}" for ev in item["ai_extracted_events"])
        if item["ai_extracted_events"]
        else "- （无）"
    )

    md_content = f"""---
title: "{item['title'].replace('"', "'")}"
source_type: "{item['source_type']}"
domain_mode: "{domain_mode}"
category: "{item.get('ai_category') or '日常信息'}"
tags: [{tags_yaml}]
created_at: "{item['created_at']}"
---

# {item['title']}

## 核心摘要
{item.get('ai_summary') or '（暂无 AI 摘要）'}

## 关键要点
{points_md}

## 关键时间节点
{events_md}

## 原始记录
{item['raw_content']}
"""

    file_path.write_text(md_content, encoding="utf-8")

    ts = now_iso()
    with db_session() as conn:
        cur_n = conn.execute(
            """
            INSERT INTO notes (
                title, file_path, domain_mode, tags_json, summary, source_inbox_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item["title"],
                str(file_path),
                domain_mode,
                json.dumps(item["tags"], ensure_ascii=False),
                item.get("ai_summary") or "",
                item_id,
                ts,
                ts,
            ),
        )
        upsert_search_doc(
            conn,
            "notes",
            int(cur_n.lastrowid),
            item["title"],
            f"{item.get('ai_summary') or ''}\n{' '.join(item['tags'])}\n{md_content}",
            meta="综合",
        )
        conn.execute(
            "UPDATE inbox_items SET promoted_to_note_path = ?, updated_at = ? WHERE id = ?",
            (str(file_path), ts, item_id),
        )
        updated = conn.execute("SELECT * FROM inbox_items WHERE id = ?", (item_id,)).fetchone()

    return {"ok": True, "file_path": str(file_path), "item": serialize_inbox_row(updated)}


@router.put("/{item_id}")
def update_inbox_item(item_id: int, body: InboxUpdate):
    """更新收集箱标题、正文或归档状态。"""
    with db_session() as conn:
        existing = conn.execute("SELECT * FROM inbox_items WHERE id = ?", (item_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到该收集箱条目")

        conn.execute(
            """
            UPDATE inbox_items SET
                title = ?, raw_content = ?, source_type = ?, is_archived = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                body.title.strip() if body.title is not None else existing["title"],
                body.raw_content.strip() if body.raw_content is not None else existing["raw_content"],
                body.source_type if body.source_type is not None else existing["source_type"],
                (1 if body.is_archived else 0) if body.is_archived is not None else existing["is_archived"],
                now_iso(),
                item_id,
            ),
        )
        upsert_search_doc(
            conn,
            "inbox",
            int(item_id),
            result["refined_title"] or title,
            f"{result['summary']}\n{raw_content}",
            meta=result["category"] or source_type,
        )
        updated = conn.execute("SELECT * FROM inbox_items WHERE id = ?", (item_id,)).fetchone()
        upsert_search_doc(
            conn,
            "inbox",
            int(updated["id"]),
            updated["title"],
            f"{updated['ai_summary'] or ''}\n{updated['raw_content'] or ''}",
            meta=updated["ai_category"] or updated["source_type"] or "manual",
        )
    return serialize_inbox_row(updated)


@router.post("/clip-url")
async def clip_url_to_inbox(body: InboxClipUrlRequest):
    """
    阶段 3：网址一键吞咽。
    自动使用双引擎抓取网页正文并清洗噪音，写入消息暂存箱，若已配大模型 Key 则立即提炼要点与时间节点。
    """
    target_url = body.url.strip()
    try:
        target_url = validate_external_url(target_url)
        raw_html, used_engine = await fetch_html(target_url, engine=body.fetch_engine)
        article = extract_clean_article(raw_html, target_url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"抓取网页失败：{exc}") from exc

    if not article["text"].strip():
        raise HTTPException(status_code=400, detail="未能从该网页提取到有效正文文字，可以尝试切换「透视引擎」重试。")

    ts = now_iso()
    raw_content = f"来源网址：{target_url}（抓取引擎：{used_engine}）\n\n{article['text']}"
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO inbox_items (
                title, raw_content, source_type, ai_status, created_at, updated_at
            ) VALUES (?, ?, ?, 'pending', ?, ?)
            """,
            (article["title"][:140], raw_content, body.source_type, ts, ts),
        )
        item_id = cur.lastrowid
        upsert_search_doc(
            conn,
            "inbox",
            int(item_id),
            article["title"][:140],
            raw_content,
            meta=body.source_type,
        )

    ai_notice = ""
    if body.auto_analyze and item_id is not None:
        with db_session() as conn:
            ready = has_active_profile(conn)
        if not ready:
            ai_notice = "已抓取网页正文！配置大模型 API Key 后点击「AI 整理」即可自动提炼要点。"
        else:
            try:
                await _run_ai_analysis_for_item(int(item_id))
            except LLMError as exc:
                ai_notice = f"已抓取网页正文，但 AI 提炼失败：{exc}"

    with db_session() as conn:
        row = conn.execute("SELECT * FROM inbox_items WHERE id = ?", (item_id,)).fetchone()
    return {"item": serialize_inbox_row(row), "notice": ai_notice, "engine_used": used_engine}


@router.delete("/{item_id}")
def delete_inbox_item(item_id: int):
    """删除收集箱条目。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM inbox_items WHERE id = ?", (item_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该收集箱条目")
        delete_search_doc(conn, "inbox", item_id)
    return {"ok": True}
