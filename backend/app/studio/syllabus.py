"""
ScholarPilot 万能动态学习画布 2.0：无电子版教材动态目录树（报书名 / 上传考纲 / 拍照识图）
"""

import json
import re
import sqlite3
from typing import Any

from app.database import now_iso
from app.llm_client import (
    LLMError,
    call_llm_with_fallback,
    extract_json_from_text,
    has_active_profile,
    select_candidate_profiles,
)
from app.logger import get_logger
from app.studio.presets import _default_tongji_chapters

logger = get_logger("studio.syllabus")


def serialize_syllabus(row: sqlite3.Row) -> dict[str, Any]:
    """序列化动态教材目录树。"""
    return {
        "id": row["id"],
        "book_title": row["book_title"],
        "chapters": json.loads(row["chapters_json"] or "[]"),
        "style_notes": row["style_notes"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


async def generate_syllabus_from_book(conn: sqlite3.Connection, book_title: str) -> dict[str, Any]:
    """路径 A：报书名生成完整教材动态目录树（无 Key 时用标准完整目录兜底）。"""
    title = (book_title or "同济第七版《高等数学》上册").strip()[:80]
    chapters: list[dict[str, Any]] | None = None

    if has_active_profile(conn):
        try:
            profiles = select_candidate_profiles(conn, preferred_role="fast", require_vision=False)
            conn.commit()
            system_prompt = (
                "你是高校教材编目助手。请根据用户给出的教材书名或考纲名称，"
                "生成完整系统的章节目次（6~10 章，每章 3~6 个核心小节）。严格输出 JSON 数组。"
            )
            user_prompt = f"""教材名称：{title}
返回 JSON 数组格式：
[
  {{
    "name": "第 1 章 章节名",
    "sections": [
      {{"title": "1.1 小节核心考点", "status": "must", "chars": 100}}
    ]
  }}
]
status 填 "must"(必考)、"know"(了解) 或 "skip"(选学/不考)，请尽量输出完整全书目录以便用户自行筛选考试范围。"""
            raw = await call_llm_with_fallback(
                profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.2, scene="syllabus_book"
            )
            parsed = extract_json_from_text(raw)
            if isinstance(parsed, list) and parsed:
                chapters = parsed
        except Exception as exc:
            logger.warning("报书名生成目录失败，回退默认目录：%s", exc)
            chapters = None

    if not chapters:
        chapters = _default_tongji_chapters()

    ts = now_iso()
    cur = conn.execute(
        """
        INSERT INTO textbook_syllabi (book_title, chapters_json, style_notes, created_at, updated_at)
        VALUES (?, ?, '', ?, ?)
        """,
        (title, json.dumps(chapters, ensure_ascii=False), ts, ts),
    )
    row = conn.execute("SELECT * FROM textbook_syllabi WHERE id = ?", (cur.lastrowid,)).fetchone()
    return serialize_syllabus(row)


async def generate_syllabus_from_text(
    conn: sqlite3.Connection,
    book_title: str,
    raw_text: str,
) -> dict[str, Any]:
    """路径 C：把用户上传的 PDF/DOCX/TXT/MD 考纲或目录文本解析为交互式章节目录树。"""
    title = (book_title or "上传考纲目录").strip()[:80]
    body = (raw_text or "").strip()
    if not body:
        raise ValueError("上传的文档没有提取到文字")

    chapters: list[dict[str, Any]] = []
    if has_active_profile(conn):
        try:
            profiles = select_candidate_profiles(conn, preferred_role="fast", require_vision=False)
            conn.commit()
            system_prompt = "你是教材考纲解析助手，负责把目录或大纲纯文本整理为标准章节 JSON 数组。严格只输出 JSON 数组。"
            user_prompt = f"""教材/考纲名：{title}
原文内容（前 6000 字）：
{body[:6000]}

返回格式：
[{{"name": "第 1 章 ...", "sections": [{{"title": "1.1 ...", "status": "must", "chars": 100}}]}}]"""
            raw = await call_llm_with_fallback(
                profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.15, scene="syllabus_file"
            )
            parsed = extract_json_from_text(raw)
            if isinstance(parsed, list) and parsed:
                chapters = parsed
        except Exception as exc:
            logger.warning("解析文本考纲失败，回退本地正则解析：%s", exc)
            chapters = []

    if not chapters:
        current_ch: dict[str, Any] | None = None
        for line in body.splitlines():
            ln = line.strip()
            if not ln:
                continue
            if re.match(r"^(第\s*[一二三四五六七八九十\d]+\s*[章单元篇]|Chapter\s*\d+)", ln, re.IGNORECASE):
                current_ch = {"name": ln[:60], "sections": []}
                chapters.append(current_ch)
            else:
                if current_ch is None:
                    current_ch = {"name": "第 1 章 核心目录", "sections": []}
                    chapters.append(current_ch)
                if len(current_ch["sections"]) < 15:
                    current_ch["sections"].append({"title": ln[:70], "status": "must", "chars": 100})
        chapters = [ch for ch in chapters if ch["sections"]]

    if not chapters:
        chapters = _default_tongji_chapters()

    ts = now_iso()
    cur = conn.execute(
        """
        INSERT INTO textbook_syllabi (book_title, chapters_json, style_notes, created_at, updated_at)
        VALUES (?, ?, '', ?, ?)
        """,
        (title, json.dumps(chapters, ensure_ascii=False), ts, ts),
    )
    row = conn.execute("SELECT * FROM textbook_syllabi WHERE id = ?", (cur.lastrowid,)).fetchone()
    return serialize_syllabus(row)


async def scan_syllabus_photo(
    conn: sqlite3.Connection,
    syllabus_id: int,
    scan_kind: str,
    image_base64: str,
    image_mime: str = "image/png",
) -> dict[str, Any]:
    """路径 B：无电子版教材时，拍「目录页 / 黑板划重点 / 课后习题」照片识别并合并进目录树。"""
    row = conn.execute("SELECT * FROM textbook_syllabi WHERE id = ?", (syllabus_id,)).fetchone()
    if not row:
        raise ValueError("找不到该教材目录")
    if not has_active_profile(conn):
        raise LLMError("拍照识教材需要支持识图的大模型 API Key，请先到【AI 引擎与设置】配置 Gemini 或 DeepSeek Key。")

    profiles = select_candidate_profiles(conn, preferred_role="strong", require_vision=True)
    existing_chapters = json.loads(row["chapters_json"] or "[]")
    style_notes = row["style_notes"] or ""
    new_title = row["book_title"]
    conn.commit()

    if scan_kind == "catalog":
        prompt = """请仔细识别这张教材目录照片，整理成完整章节目录树 JSON：
{"book_title": "识别出的书名或校本讲义名", "chapters": [{"name": "第1章 ...", "sections": [{"title": "1.1 ...", "status": "must", "chars": 100}]}]}"""
    elif scan_kind == "teacher_key":
        prompt = f"""这是老师黑板划重点/考纲照片。请结合已有目录：{json.dumps(existing_chapters, ensure_ascii=False)[:2200]}
标出哪些小节是必考(must)、了解(know)或不考(skip)，返回 JSON：
{{"chapters": 完整更新后的章节数组}}"""
    else:
        prompt = """这是教材课后典型题或往年试卷照片。请总结出题风格、常见题型配比与难度特点（120字以内）。
返回 JSON：{"style_notes": "出题风格总结"}"""

    raw = await call_llm_with_fallback(
        profiles,
        system_prompt="你是精准的教材识图整理助手，严格只输出合法 JSON 对象。",
        user_prompt=prompt,
        image_base64=image_base64,
        image_mime=image_mime,
        temperature=0.2,
        scene=f"syllabus_scan_{scan_kind}",
    )
    parsed = extract_json_from_text(raw)
    if isinstance(parsed, dict):
        if parsed.get("book_title"):
            new_title = str(parsed["book_title"]).strip()[:80]
        if isinstance(parsed.get("chapters"), list) and parsed["chapters"]:
            existing_chapters = parsed["chapters"]
        if parsed.get("style_notes"):
            style_notes = str(parsed["style_notes"]).strip()[:300]

    conn.execute(
        """
        UPDATE textbook_syllabi
        SET book_title = ?, chapters_json = ?, style_notes = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_title, json.dumps(existing_chapters, ensure_ascii=False), style_notes, now_iso(), syllabus_id),
    )
    updated = conn.execute("SELECT * FROM textbook_syllabi WHERE id = ?", (syllabus_id,)).fetchone()
    return serialize_syllabus(updated)
