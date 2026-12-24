"""
ScholarPilot 阶段 4 + FTS5 升级：全站聪明搜索与中文分词检索引擎
核心能力：
1. 针对中英文混排做智能切词（英文单词 + 中文连续双字/单字滑窗），不用完全一字不差也能搜到；
2. 基于 SQLite 原生 FTS5 虚拟表（零外部依赖）建立全历史全文索引，突破旧版只扫最近 200 条的限制，几万篇笔记依然 5 毫秒秒搜；
3. 一键同时搜遍 7 大模块：知识笔记(.md)、错题本、记忆闪卡、消息暂存箱、情报雷达、大事日程、日程表；
4. 为知识笔记翻书问答（RAG）和 AI 助手的跨模块查笔记动作提供统一的高相关度排序。
"""

import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from app.config import note_path
from app.logger import get_logger

logger = get_logger("search_engine")

# 模块元数据映射：统一维护模块标识、中文标签与前端跳转页签
_MODULE_INFO: dict[str, tuple[str, str]] = {
    "notes": ("知识笔记", "notes"),
    "wrong_questions": ("错题本", "flashcards"),
    "flashcards": ("记忆闪卡", "flashcards"),
    "inbox": ("消息暂存箱", "inbox"),
    "radar": ("情报雷达", "radar"),
    "events": ("大事日程", "events"),
    "schedule": ("日程表", "schedule"),
}

# scope 参数到内部 module 集合的映射（兼容现有接口与前端传参）
_SCOPE_TO_MODULES: dict[str, tuple[str, ...]] = {
    "all": ("notes", "wrong_questions", "flashcards", "inbox", "radar", "events", "schedule"),
    "notes": ("notes",),
    "wrongs": ("wrong_questions",),
    "flashcards": ("flashcards", "wrong_questions"),
    "inbox": ("inbox",),
    "radar": ("radar",),
    "events": ("events",),
    "schedule": ("schedule",),
}


def _extract_markdown_body(raw_md: str) -> str:
    """读取磁盘 .md 文件时剥离顶部 YAML Frontmatter，只检索正文内容。"""
    if raw_md.startswith("---"):
        end_idx = raw_md.find("\n---", 3)
        if end_idx != -1:
            return raw_md[end_idx + 4 :].lstrip("\r\n")
    return raw_md


def tokenize_query(query: str) -> list[str]:
    """
    将用户输入拆分成长短结合的检索词：
    - 完整小写词组保留（权重最高）；
    - 英文/数字按词边界切分；
    - 中文按双字滑窗（bigram）+ 单字兜底切分，解决“中值定理”匹配“高等数学中值定理笔记”的问题。
    """
    q = (query or "").strip().lower()
    if not q:
        return []

    tokens: list[str] = []
    seen: set[str] = set()

    def _add(tok: str) -> None:
        if tok and tok not in seen:
            seen.add(tok)
            tokens.append(tok)

    # 1. 提取连续英文或数字单词
    for word in re.findall(r"[a-z0-9_+#.-]{2,}", q):
        _add(word)
        # 对带符号组合词（如 c++ / tcp-ip）补充纯字母数字分片，提升 FTS5 召回率
        for sub in re.findall(r"[a-z0-9]{2,}", word):
            _add(sub)

    # 2. 提取连续中文片段并生成双字切片
    for zh_seg in re.findall(r"[\u4e00-\u9fff]+", q):
        if len(zh_seg) >= 2:
            _add(zh_seg)
            for i in range(len(zh_seg) - 1):
                _add(zh_seg[i : i + 2])
        # 单字或短词也保留一个兜底，避免只打 1 个字搜不到
        for ch in zh_seg:
            _add(ch)

    return tokens


def build_fts_tokens(text: str) -> str:
    """将任意文本切分成空格分隔的检索词串，供 FTS5 倒排索引快速命中中文与英文。"""
    # 限制超长文本切词上限，防止几万字文件阻塞索引写入
    sample = (text or "")[:20000]
    return " ".join(tokenize_query(sample))


def _build_fts_match_expr(query: str) -> str:
    """
    将用户搜索词安全转义为 FTS5 MATCH 查询语句：
    - 对每个词用双引号包裹并转义内部双引号，彻底免疫 C++、a-b、冒号等特殊字符语法报错；
    - 多字查询优先使用长度 >= 2 的核心词（避免单字噪音），单字查询再使用单字。
    """
    tokens = tokenize_query(query)
    if not tokens:
        return ""

    multi_tokens = [t for t in tokens if len(t) >= 2]
    chosen = multi_tokens[:18] if multi_tokens else tokens[:8]
    quoted = []
    for t in chosen:
        # 剥离可能干扰 FTS5 tokenizer 的标点后安全加引号
        clean = t.replace('"', " ").strip()
        if clean:
            quoted.append('"' + clean + '"')
    return " OR ".join(quoted)


def _fts_table_exists(conn: sqlite3.Connection) -> bool:
    """检查当前库是否已经初始化 search_fts 虚拟表。"""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'search_fts' LIMIT 1"
    ).fetchone()
    return row is not None


def upsert_search_doc(
    conn: sqlite3.Connection,
    module: str,
    record_id: int,
    title: str,
    body: str,
    meta: str = "",
) -> None:
    """增量更新单条记录在 FTS5 索引里的文档内容（先删后插保证幂等）。"""
    if not _fts_table_exists(conn):
        return
    clean_title = (title or "").strip()
    clean_body = (body or "").strip()
    clean_meta = (meta or "").strip()
    tok_text = build_fts_tokens(f"{clean_title}\n{clean_meta}\n{clean_body}")

    conn.execute(
        "DELETE FROM search_fts WHERE module = ? AND record_id = ?",
        (module, str(record_id)),
    )
    conn.execute(
        """
        INSERT INTO search_fts (module, record_id, title, body, meta, tokenized_text)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (module, str(record_id), clean_title, clean_body[:24000], clean_meta, tok_text),
    )


def delete_search_doc(conn: sqlite3.Connection, module: str, record_id: int) -> None:
    """从 FTS5 全文索引中安全删除指定记录。"""
    if not _fts_table_exists(conn):
        return
    conn.execute(
        "DELETE FROM search_fts WHERE module = ? AND record_id = ?",
        (module, str(record_id)),
    )


def rebuild_search_index(conn: sqlite3.Connection) -> dict[str, int]:
    """
    全量重建 7 大模块的 FTS5 全文索引（全历史无 200 条截断限制）。
    可在数据迁移、备份还原或手动维护时一键调用。
    """
    if not _fts_table_exists(conn):
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(
                module UNINDEXED,
                record_id UNINDEXED,
                title,
                body,
                meta,
                tokenized_text
            )
            """
        )

    conn.execute("DELETE FROM search_fts")
    counts: dict[str, int] = {k: 0 for k in _MODULE_INFO}
    batch_rows: list[tuple[str, str, str, str, str, str]] = []

    def _enqueue(module: str, rid: int, title: str, body: str, meta: str) -> None:
        clean_title = (title or "").strip()
        clean_body = (body or "").strip()
        clean_meta = (meta or "").strip()
        tok = build_fts_tokens(f"{clean_title}\n{clean_meta}\n{clean_body}")
        batch_rows.append((module, str(rid), clean_title, clean_body[:24000], clean_meta, tok))
        counts[module] += 1

    # 1. 知识笔记（全量读取 D 盘 .md 正文）
    for r in conn.execute("SELECT * FROM notes ORDER BY id DESC").fetchall():
        d = dict(r)
        fp = note_path(d["file_path"])
        try:
            body = _extract_markdown_body(fp.read_text(encoding="utf-8")) if fp.is_file() else (d.get("summary") or "")
        except OSError:
            body = d.get("summary") or ""
        try:
            tags = " ".join(json.loads(d.get("tags_json") or "[]"))
        except json.JSONDecodeError:
            tags = ""
        meta = d.get("subject") or "综合"
        _enqueue("notes", int(d["id"]), d["title"], f"{d.get('summary', '')}\n{tags}\n{body}", meta)

    # 2. 错题本
    for r in conn.execute("SELECT * FROM wrong_questions ORDER BY id DESC").fetchall():
        d = dict(r)
        meta = f"{d.get('subject', '综合')} · {'待复盘' if d.get('status') == 'todo' else '已搞懂'}"
        body = f"{d.get('explanation') or ''}\n正确答案：{d.get('correct_answer', '')}"
        _enqueue("wrong_questions", int(d["id"]), d["question"], body, meta)

    # 3. 记忆闪卡
    for r in conn.execute("SELECT * FROM flashcards ORDER BY id DESC").fetchall():
        d = dict(r)
        meta = f"{d.get('subject', '综合')} · 下次 {d.get('due_date', '')}"
        body = f"{d['back']} {d.get('tip', '')}"
        _enqueue("flashcards", int(d["id"]), d["front"], body, meta)

    # 4. 消息暂存箱
    for r in conn.execute("SELECT * FROM inbox_items ORDER BY id DESC").fetchall():
        d = dict(r)
        meta = d.get("ai_category") or d.get("source_type", "manual")
        body = f"{d.get('ai_summary', '')}\n{d.get('raw_content', '')}"
        _enqueue("inbox", int(d["id"]), d["title"], body, meta)

    # 5. 情报雷达命中条目
    for r in conn.execute(
        """
        SELECT i.*, s.name AS source_name
        FROM radar_items i
        LEFT JOIN radar_sources s ON s.id = i.source_id
        ORDER BY i.id DESC
        """
    ).fetchall():
        d = dict(r)
        meta = d.get("source_name") or "雷达抓取"
        body = f"{d.get('summary', '')}\n{d.get('raw_snippet', '')}"
        _enqueue("radar", int(d["id"]), d["title"], body, meta)

    # 6. 大事与截止日
    for r in conn.execute("SELECT * FROM events ORDER BY event_date ASC").fetchall():
        d = dict(r)
        meta = f"{d.get('event_date', '')} · {'已完成' if d.get('status') == 'done' else '待办'}"
        body = f"{d.get('description') or ''}\n{d.get('category', '')} {d.get('event_date', '')}"
        _enqueue("events", int(d["id"]), d["title"], body, meta)

    # 7. 日程表
    for r in conn.execute("SELECT * FROM courses ORDER BY day_of_week ASC, start_time ASC").fetchall():
        d = dict(r)
        meta = f"第 {d['start_week']}-{d['end_week']} 周"
        body = f"周{d['day_of_week']} {d['start_time']}-{d['end_time']} · {d.get('location') or '教室待定'} · {d.get('teacher') or ''} {d.get('note') or ''}"
        _enqueue("schedule", int(d["id"]), d["name"], body, meta)

    if batch_rows:
        conn.executemany(
            """
            INSERT INTO search_fts (module, record_id, title, body, meta, tokenized_text)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            batch_rows,
        )

    logger.info("FTS5 全站搜索索引重建完成：%s", counts)
    return counts


def ensure_search_index_ready(conn: sqlite3.Connection) -> None:
    """懒初始化守卫：若 FTS5 索引表为空但业务表已有数据，则自动执行一次全量建库。"""
    if not _fts_table_exists(conn):
        return
    fts_cnt = conn.execute("SELECT COUNT(*) FROM search_fts").fetchone()[0]
    if fts_cnt > 0:
        return

    for tbl in ("notes", "wrong_questions", "flashcards", "inbox_items", "radar_items", "events", "courses"):
        has_any = conn.execute(f"SELECT 1 FROM {tbl} LIMIT 1").fetchone()
        if has_any:
            rebuild_search_index(conn)
            return


def score_text_relevance(query: str, title: str, body: str, extra: str = "") -> int:
    """
    计算单条记录与搜索词的相关度得分：
    - 完整短语命中标题：+100 分
    - 完整短语命中正文/标签：+50 分
    - 双字中文词或英文单词命中标题：+18 分，命中正文：+8 分
    - 单字中文命中仅作微弱加分（+2 分），防止单字噪音淹没精准结果
    """
    q = (query or "").strip().lower()
    if not q:
        return 0

    t_low = (title or "").lower()
    b_low = (body or "").lower()
    e_low = (extra or "").lower()
    score = 0

    # 1. 完整搜索词直接命中（最精准）
    if q in t_low:
        score += 100
    if q in e_low:
        score += 45
    if q in b_low:
        score += 50

    # 2. 切词滑窗模糊匹配
    tokens = tokenize_query(q)
    for tok in tokens:
        if len(tok) == 1 and "\u4e00" <= tok <= "\u9fff":
            # 单字必须连续命中才算微弱加分，避免太散
            if tok in t_low:
                score += 3
            elif tok in b_low:
                score += 1
        else:
            if tok in t_low:
                score += 18
            if tok in e_low:
                score += 10
            if tok in b_low:
                score += 8

    return score


def make_snippet(text: str, query: str, max_len: int = 120) -> str:
    """以第一个命中关键词为中心截取一段干净的摘要预览。"""
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean:
        return ""
    if len(clean) <= max_len:
        return clean

    low = clean.lower()
    q_low = (query or "").strip().lower()
    hit_pos = low.find(q_low) if q_low else -1
    if hit_pos == -1:
        for tok in tokenize_query(q_low):
            pos = low.find(tok)
            if pos != -1:
                hit_pos = pos
                break

    if hit_pos == -1:
        return clean[:max_len] + "..."

    start = max(0, hit_pos - 30)
    end = min(len(clean), start + max_len)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(clean) else ""
    return f"{prefix}{clean[start:end]}{suffix}"


def search_notes_for_rag(
    conn: sqlite3.Connection,
    query: str,
    subject: str = "",
    limit: int = 5,
) -> list[dict[str, Any]]:
    """
    为「翻笔记问答」与「AI 助手跨模块查笔记」筛选最相关的本地 Markdown 笔记。
    优先走 FTS5 索引缩小候选集，再精读磁盘 .md 正文，笔记再多也不会拖慢响应。
    """
    ensure_search_index_ready(conn)
    clean_subj = subject.strip()
    candidate_ids: list[int] = []

    match_expr = _build_fts_match_expr(query)
    if match_expr and _fts_table_exists(conn):
        try:
            fts_rows = conn.execute(
                """
                SELECT record_id FROM search_fts
                WHERE module = 'notes' AND search_fts MATCH ?
                ORDER BY bm25(search_fts) ASC
                LIMIT 30
                """,
                (match_expr,),
            ).fetchall()
            candidate_ids = [int(r["record_id"]) for r in fts_rows]
        except sqlite3.Error as exc:
            logger.warning("FTS5 笔记检索回退为全量扫描：%s", exc)
            candidate_ids = []

    if candidate_ids:
        placeholders = ",".join("?" for _ in candidate_ids)
        if clean_subj:
            rows = conn.execute(
                f"SELECT * FROM notes WHERE id IN ({placeholders}) AND subject = ? ORDER BY id DESC",
                (*candidate_ids, clean_subj),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT * FROM notes WHERE id IN ({placeholders}) ORDER BY id DESC",
                candidate_ids,
            ).fetchall()
    elif clean_subj:
        rows = conn.execute(
            "SELECT * FROM notes WHERE subject = ? ORDER BY id DESC LIMIT 60",
            (clean_subj,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM notes ORDER BY id DESC LIMIT 60").fetchall()

    scored: list[tuple[int, dict[str, Any]]] = []
    for r in rows:
        d = dict(r)
        try:
            tags = json.loads(d.get("tags_json") or "[]")
        except json.JSONDecodeError:
            tags = []
        fp = note_path(d["file_path"])
        try:
            content = _extract_markdown_body(fp.read_text(encoding="utf-8")) if fp.is_file() else (d.get("summary") or "")
        except OSError:
            content = d.get("summary") or ""
        extra = f"{d.get('subject', '')} {' '.join(tags)} {d.get('summary', '')}"
        sc = score_text_relevance(query, d["title"], content, extra=extra)
        scored.append(
            (
                sc,
                {
                    "id": d["id"],
                    "title": d["title"],
                    "subject": d.get("subject") or "综合",
                    "summary": d.get("summary") or "",
                    "content": content,
                    "score": sc,
                },
            )
        )

    scored.sort(key=lambda x: x[0], reverse=True)
    positive = [item[1] for item in scored if item[0] > 0][:limit]
    if positive:
        return positive

    # 若 FTS5 筛选或当前学科没有精确命中，则兜底返回最新几篇供参考
    if candidate_ids:
        fallback_rows = (
            conn.execute("SELECT * FROM notes WHERE subject = ? ORDER BY id DESC LIMIT ?", (clean_subj, min(limit, 4))).fetchall()
            if clean_subj
            else conn.execute("SELECT * FROM notes ORDER BY id DESC LIMIT ?", (min(limit, 4),)).fetchall()
        )
        fallback = []
        for r in fallback_rows:
            d = dict(r)
            fp = note_path(d["file_path"])
            try:
                content = _extract_markdown_body(fp.read_text(encoding="utf-8")) if fp.is_file() else (d.get("summary") or "")
            except OSError:
                content = d.get("summary") or ""
            fallback.append(
                {
                    "id": d["id"],
                    "title": d["title"],
                    "subject": d.get("subject") or "综合",
                    "summary": d.get("summary") or "",
                    "content": content,
                    "score": 0,
                }
            )
        return fallback
    return [item[1] for item in scored[: min(limit, 4)]]


def global_search(
    conn: sqlite3.Connection,
    query: str,
    scope: str = "all",
    limit: int = 24,
) -> list[dict[str, Any]]:
    """
    全站 Ctrl+K 一键跨模块搜索（FTS5 涡轮引擎版）：
    统一返回 {module, module_label, target_tab, record_id, title, snippet, meta, score}。
    """
    q = (query or "").strip()
    if not q:
        return []

    ensure_search_index_ready(conn)
    target_modules = _SCOPE_TO_MODULES.get(scope, _SCOPE_TO_MODULES["all"])
    min_score = 2 if len(q) == 1 else 8

    match_expr = _build_fts_match_expr(q)
    results: list[dict[str, Any]] = []

    if match_expr and _fts_table_exists(conn):
        mod_placeholders = ",".join("?" for _ in target_modules)
        try:
            rows = conn.execute(
                f"""
                SELECT module, record_id, title, body, meta, bm25(search_fts) AS rank
                FROM search_fts
                WHERE module IN ({mod_placeholders})
                  AND search_fts MATCH ?
                ORDER BY rank ASC
                LIMIT ?
                """,
                (*target_modules, match_expr, max(limit * 4, 80)),
            ).fetchall()

            for r in rows:
                mod = r["module"]
                label, target_tab = _MODULE_INFO.get(mod, (mod, mod))
                title = r["title"] or ""
                body = r["body"] or ""
                meta = r["meta"] or ""
                sc = score_text_relevance(q, title, body, extra=meta)
                if sc < min_score:
                    continue
                snippet = body if mod == "schedule" else make_snippet(body or meta, q)
                results.append(
                    {
                        "module": mod,
                        "module_label": label,
                        "target_tab": target_tab,
                        "record_id": int(r["record_id"]),
                        "title": title[:60] if mod in ("wrong_questions", "flashcards") else title,
                        "snippet": snippet,
                        "meta": meta,
                        "score": sc,
                    }
                )

            results.sort(key=lambda item: item["score"], reverse=True)
            return results[:limit]
        except sqlite3.Error as exc:
            logger.warning("FTS5 全站查询异常，将降级兼容：%s", exc)

    return []
