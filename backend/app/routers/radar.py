"""
ScholarPilot 阶段 3：情报雷达路由（/api/radar/*）
提供：
1. 开箱预设列表与本机透视引擎就绪检测
2. 监控源的增删改查、自主抓取周期配置、手动立即巡检
3. 添加前实时试抓预览（含 A 股实时行情）与 AI 一句话智能寻源
4. 命中动态流查询、标记已读与一键转入消息暂存箱
"""

import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.database import db_session, now_iso
from app.radar_engine import (
    RADAR_PRESETS,
    calc_next_check_at,
    discover_sources_with_ai,
    find_duplicate_radar_source,
    is_scrapling_available,
    preview_radar_target,
    run_radar_check,
)

router = APIRouter(prefix="/api/radar", tags=["radar"])


class RadarSourceCreate(BaseModel):
    """新建情报雷达监控源请求体。"""

    name: str = Field(..., min_length=1, max_length=100)
    url: str = Field(..., min_length=1, max_length=1000)
    monitor_type: Literal["list", "page", "rss", "stock"] = "list"
    fetch_engine: Literal["auto", "fast", "browser"] = "auto"
    css_selector: str = Field(default="", max_length=240)
    keywords_include: str = Field(default="", max_length=500)
    keywords_exclude: str = Field(default="", max_length=500)
    schedule_type: Literal["interval", "daily_times"] = "interval"
    interval_minutes: int = Field(default=1440, ge=5, le=129600)
    daily_times: list[str] = Field(default_factory=lambda: ["08:30", "18:00"])
    stock_alert_pct: float = Field(default=0.0, ge=0.0, le=20.0)
    auto_to_inbox: bool = True
    auto_push: bool = True
    use_ai_filter: bool = True
    is_enabled: bool = True
    check_now: bool = True


class RadarSourceUpdate(BaseModel):
    """更新情报雷达监控源（支持随时自主调整抓取周期、引擎与关键词）。"""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    url: str | None = Field(default=None, min_length=1, max_length=1000)
    monitor_type: Literal["list", "page", "rss", "stock"] | None = None
    fetch_engine: Literal["auto", "fast", "browser"] | None = None
    css_selector: str | None = Field(default=None, max_length=240)
    keywords_include: str | None = Field(default=None, max_length=500)
    keywords_exclude: str | None = Field(default=None, max_length=500)
    schedule_type: Literal["interval", "daily_times"] | None = None
    interval_minutes: int | None = Field(default=None, ge=5, le=129600)
    daily_times: list[str] | None = None
    stock_alert_pct: float | None = Field(default=None, ge=0.0, le=20.0)
    auto_to_inbox: bool | None = None
    auto_push: bool | None = None
    use_ai_filter: bool | None = None
    is_enabled: bool | None = None


class RadarPreviewBody(BaseModel):
    """添加前试抓预览请求体。"""

    url: str = Field(..., min_length=1, max_length=1000)
    monitor_type: Literal["list", "page", "rss", "stock"] = "list"
    fetch_engine: Literal["auto", "fast", "browser"] = "auto"
    css_selector: str = Field(default="", max_length=240)


class RadarDiscoverBody(BaseModel):
    """AI 一句话智能寻源请求体。"""

    query: str = Field(..., min_length=1, max_length=200)


def _serialize_source(row) -> dict:
    """将数据库监控源记录格式化为前端友好 JSON。"""
    d = dict(row)
    try:
        d["daily_times"] = json.loads(d.pop("daily_times_json", "[]") or "[]")
    except json.JSONDecodeError:
        d["daily_times"] = ["08:30", "18:00"]
    for bool_col in ("auto_to_inbox", "auto_push", "use_ai_filter", "is_enabled"):
        d[bool_col] = bool(d.get(bool_col))
    return d


@router.get("/presets")
def get_radar_presets():
    """返回内置高校/行情/游戏监控预设以及本机 Scrapling 透视引擎就绪状态。"""
    return {
        "presets": RADAR_PRESETS,
        "scrapling_available": is_scrapling_available(),
    }


@router.get("/sources")
def list_radar_sources():
    """列出全部雷达监控源，并统计每个源的未读条数。"""
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT rs.*,
                   (SELECT COUNT(*) FROM radar_items ri WHERE ri.source_id = rs.id AND ri.is_read = 0) AS unread_count
            FROM radar_sources rs
            ORDER BY rs.is_enabled DESC, rs.id DESC
            """
        ).fetchall()
    return {"sources": [_serialize_source(r) for r in rows]}


@router.post("/sources")
async def create_radar_source(body: RadarSourceCreate):
    """新增监控源；先按规范化 URL 查重拦截，若 check_now=True 则创建后立即建立基线。"""
    ts = now_iso()
    daily_json = json.dumps(body.daily_times or ["08:30", "18:00"], ensure_ascii=False)
    next_at = calc_next_check_at(body.schedule_type, body.interval_minutes, daily_json)

    with db_session() as conn:
        dup = find_duplicate_radar_source(conn, body.url, body.monitor_type)
        if dup:
            raise HTTPException(
                status_code=409,
                detail=f"《{dup['name']}》已经在监控这个地址啦，不用重复添加！",
            )
        cur = conn.execute(
            """
            INSERT INTO radar_sources (
                name, url, monitor_type, fetch_engine, css_selector,
                keywords_include, keywords_exclude, schedule_type, interval_minutes,
                daily_times_json, stock_alert_pct, auto_to_inbox, auto_push,
                use_ai_filter, is_enabled, next_check_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                body.name.strip(),
                body.url.strip(),
                body.monitor_type,
                body.fetch_engine,
                body.css_selector.strip(),
                body.keywords_include.strip(),
                body.keywords_exclude.strip(),
                body.schedule_type,
                body.interval_minutes,
                daily_json,
                body.stock_alert_pct,
                int(body.auto_to_inbox),
                int(body.auto_push),
                int(body.use_ai_filter),
                int(body.is_enabled),
                next_at,
                ts,
                ts,
            ),
        )
        source_id = cur.lastrowid

    check_result = None
    if body.check_now and source_id is not None:
        check_result = await run_radar_check(int(source_id), manual=True)

    with db_session() as conn:
        row = conn.execute(
            """
            SELECT rs.*,
                   (SELECT COUNT(*) FROM radar_items ri WHERE ri.source_id = rs.id AND ri.is_read = 0) AS unread_count
            FROM radar_sources rs WHERE rs.id = ?
            """,
            (source_id,),
        ).fetchone()
    return {"source": _serialize_source(row), "check_result": check_result}


@router.put("/sources/{source_id}")
def update_radar_source(source_id: int, body: RadarSourceUpdate):
    """更新监控源配置与抓取周期，并重新计算下一次调度时间。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM radar_sources WHERE id = ?", (source_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该情报监控源")

        updates = body.model_dump(exclude_unset=True)
        if not updates:
            return {"source": _serialize_source(row)}

        # 若修改了监控地址或类型，校验不与其他已有监控源冲突
        if "url" in updates or "monitor_type" in updates:
            next_url = str(updates.get("url") if "url" in updates else row["url"])
            next_type = str(updates.get("monitor_type") if "monitor_type" in updates else row["monitor_type"])
            dup = find_duplicate_radar_source(conn, next_url, next_type, exclude_id=source_id)
            if dup:
                raise HTTPException(
                    status_code=409,
                    detail=f"该地址已被监控源《{dup['name']}》占用，不能重复配置！",
                )

        current = dict(row)
        fields: list[str] = []
        values: list = []
        for k, v in updates.items():
            if k == "daily_times":
                fields.append("daily_times_json = ?")
                val_json = json.dumps(v or ["08:30", "18:00"], ensure_ascii=False)
                values.append(val_json)
                current["daily_times_json"] = val_json
            elif k in ("auto_to_inbox", "auto_push", "use_ai_filter", "is_enabled"):
                fields.append(f"{k} = ?")
                values.append(int(bool(v)))
                current[k] = int(bool(v))
            else:
                clean_v = v.strip() if isinstance(v, str) else v
                fields.append(f"{k} = ?")
                values.append(clean_v)
                current[k] = clean_v

        next_at = calc_next_check_at(
            current["schedule_type"], int(current["interval_minutes"]), current["daily_times_json"]
        )
        fields.append("next_check_at = ?")
        values.append(next_at)
        fields.append("updated_at = ?")
        values.append(now_iso())
        values.append(source_id)

        conn.execute(f"UPDATE radar_sources SET {', '.join(fields)} WHERE id = ?", values)
        updated = conn.execute(
            """
            SELECT rs.*,
                   (SELECT COUNT(*) FROM radar_items ri WHERE ri.source_id = rs.id AND ri.is_read = 0) AS unread_count
            FROM radar_sources rs WHERE rs.id = ?
            """,
            (source_id,),
        ).fetchone()
    return {"source": _serialize_source(updated)}


@router.delete("/sources/{source_id}")
def delete_radar_source(source_id: int):
    """删除监控源及其关联情报条目。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM radar_sources WHERE id = ?", (source_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该情报监控源")
    return {"ok": True}


@router.post("/sources/{source_id}/check")
async def check_radar_source_now(source_id: int):
    """手动立即对指定监控源执行一次抓取巡检。"""
    with db_session() as conn:
        exists = conn.execute("SELECT 1 FROM radar_sources WHERE id = ?", (source_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="找不到该情报监控源")

    result = await run_radar_check(source_id, manual=True)
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT rs.*,
                   (SELECT COUNT(*) FROM radar_items ri WHERE ri.source_id = rs.id AND ri.is_read = 0) AS unread_count
            FROM radar_sources rs WHERE rs.id = ?
            """,
            (source_id,),
        ).fetchone()
    return {"result": result, "source": _serialize_source(row)}


@router.post("/preview")
async def preview_radar(body: RadarPreviewBody):
    """实时试抓测试接口，方便用户核对选择器和抓取引擎是否生效。"""
    try:
        return await preview_radar_target(
            url=body.url.strip(),
            monitor_type=body.monitor_type,
            fetch_engine=body.fetch_engine,
            css_selector=body.css_selector.strip(),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"试抓失败：{exc}") from exc


@router.post("/discover")
async def discover_radar(body: RadarDiscoverBody):
    """AI 一句话寻源：输入学校、股市或游戏更新主题，自动找网址/行情并返回推荐配置。"""
    try:
        with db_session() as conn:
            return await discover_sources_with_ai(conn, body.query)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/items")
def list_radar_items(
    source_id: int | None = Query(default=None),
    unread_only: bool = Query(default=False),
    read_state: Literal["all", "unread", "read"] = Query(default="all"),
    limit: int = Query(default=80, ge=1, le=200),
):
    """查询捕获到的雷达情报列表（支持全部 / 仅未读 / 已读保留，绝不自动删除已读记录）。"""
    effective_state = "unread" if unread_only else read_state
    clauses = []
    params: list = []
    if source_id is not None:
        clauses.append("ri.source_id = ?")
        params.append(source_id)
    if effective_state == "unread":
        clauses.append("ri.is_read = 0")
    elif effective_state == "read":
        clauses.append("ri.is_read = 1")

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)
    with db_session() as conn:
        rows = conn.execute(
            f"""
            SELECT ri.*, rs.name AS source_name, rs.monitor_type AS source_type
            FROM radar_items ri
            JOIN radar_sources rs ON ri.source_id = rs.id
            {where_sql}
            ORDER BY ri.id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["pushed"] = bool(d.get("pushed"))
        d["is_read"] = bool(d.get("is_read"))
        items.append(d)
    return {"items": items}


@router.post("/items/{item_id}/read")
def mark_radar_item_read(item_id: int):
    """将单条情报标为已读（保留在列表中，由用户自行决定是否删除）。"""
    with db_session() as conn:
        conn.execute("UPDATE radar_items SET is_read = 1 WHERE id = ?", (item_id,))
    return {"ok": True}


@router.post("/items/{item_id}/unread")
def mark_radar_item_unread(item_id: int):
    """将已读情报恢复为未读状态。"""
    with db_session() as conn:
        conn.execute("UPDATE radar_items SET is_read = 0 WHERE id = ?", (item_id,))
    return {"ok": True}


@router.post("/items/read-all")
def mark_all_radar_items_read(source_id: int | None = Query(default=None)):
    """一键将当前（或全部）雷达情报标为已读（保留记录不删除）。"""
    with db_session() as conn:
        if source_id is not None:
            conn.execute("UPDATE radar_items SET is_read = 1 WHERE source_id = ?", (source_id,))
        else:
            conn.execute("UPDATE radar_items SET is_read = 1")
    return {"ok": True}


@router.delete("/items/read")
def delete_read_radar_items(source_id: int | None = Query(default=None)):
    """由用户主动一键清空已读情报（静态路由放于 {item_id} 之前，防止路径冲突）。"""
    with db_session() as conn:
        if source_id is not None:
            cur = conn.execute("DELETE FROM radar_items WHERE is_read = 1 AND source_id = ?", (source_id,))
        else:
            cur = conn.execute("DELETE FROM radar_items WHERE is_read = 1")
    return {"ok": True, "deleted": cur.rowcount}


@router.delete("/items/{item_id}")
def delete_radar_item(item_id: int):
    """由用户主动删除单条雷达情报。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM radar_items WHERE id = ?", (item_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该情报条目")
    return {"ok": True}


@router.post("/items/{item_id}/to-inbox")
def promote_radar_item_to_inbox(item_id: int):
    """手动将一条雷达情报转存进「消息暂存箱」，便于进一步沉淀笔记或提炼 DDL。"""
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT ri.*, rs.name AS source_name
            FROM radar_items ri
            JOIN radar_sources rs ON ri.source_id = rs.id
            WHERE ri.id = ?
            """,
            (item_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该情报条目")
        item = dict(row)
        if item.get("inbox_item_id"):
            return {"ok": True, "inbox_item_id": item["inbox_item_id"], "already_exists": True}

        ts = now_iso()
        cur = conn.execute(
            """
            INSERT INTO inbox_items (
                title, raw_content, source_type, ai_status, ai_summary,
                ai_category, tags_json, created_at, updated_at
            ) VALUES (?, ?, 'radar', 'done', ?, '日程通知', ?, ?, ?)
            """,
            (
                item["title"][:140],
                f"【情报雷达手动转存 · {item['source_name']}】\n原文链接：{item['item_url']}\n\n{item['raw_snippet']}",
                item["summary"] or item["title"],
                json.dumps(["情报雷达", item["source_name"]], ensure_ascii=False),
                ts,
                ts,
            ),
        )
        inbox_id = cur.lastrowid
        conn.execute("UPDATE radar_items SET inbox_item_id = ?, is_read = 1 WHERE id = ?", (inbox_id, item_id))
    return {"ok": True, "inbox_item_id": inbox_id, "already_exists": False}
