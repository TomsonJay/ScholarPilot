"""
ScholarPilot 主动推送通道、早晚报规则、快捷投喂（带 SSRF 防护）与全量/脱敏备份导出路由
"""

from datetime import datetime
import io
import json
import os
from pathlib import Path
import secrets
import sqlite3
import zipfile

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.config import DATA_DIR, DB_PATH, NOTES_DIR
from app.database import db_session, now_iso
from app.llm_client import LLMError, has_active_profile
from app.notifier import build_daily_digest, dispatch_notification, send_to_channel
from app.radar_engine import extract_clean_article, fetch_html
from app.routers.bot_routes.common import (
    _SENSITIVE_CHANNEL_KEYS,
    DigestPreviewBody,
    NotificationRulesUpdate,
    PushChannelCreate,
    PushChannelUpdate,
    _ensure_tokens,
    _save_settings,
    _serialize_channel,
)
from app.scheduler import background_scheduler
from app.search_engine import upsert_search_doc
from app.security import sanitize_sqlite_backup, validate_external_url
from app.utils import get_app_settings_map

router = APIRouter()


@router.get("/notifications/overview")
def get_notifications_overview():
    """汇总返回全部推送通道、调度规则、调度器实时状态与最近 40 条推送日志。"""
    with db_session() as conn:
        channels = conn.execute("SELECT * FROM push_channels ORDER BY id ASC").fetchall()
        logs = conn.execute("SELECT * FROM notification_logs ORDER BY id DESC LIMIT 40").fetchall()
        settings = get_app_settings_map(conn)

    return {
        "channels": [_serialize_channel(r) for r in channels],
        "logs": [dict(r) for r in logs],
        "rules": {
            "dnd_enabled": settings.get("dnd_enabled", "1") == "1",
            "dnd_start": settings.get("dnd_start", "23:00"),
            "dnd_end": settings.get("dnd_end", "07:30"),
            "course_push_enabled": settings.get("course_push_enabled", "1") == "1",
            "ddl_alert_days": settings.get("ddl_alert_days", "3,1,0"),
            "digest_morning_enabled": settings.get("digest_morning_enabled", "1") == "1",
            "digest_morning_time": settings.get("digest_morning_time", "07:50"),
            "digest_evening_enabled": settings.get("digest_evening_enabled", "1") == "1",
            "digest_evening_time": settings.get("digest_evening_time", "21:30"),
            "digest_catchup_enabled": settings.get("digest_catchup_enabled", "1") == "1",
        },
        "scheduler": background_scheduler.get_status(),
    }


@router.post("/notifications/channels")
def create_push_channel(body: PushChannelCreate):
    """新增一条主动推送通道。"""
    ts = now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO push_channels (name, channel_type, config_json, scenes_json, is_enabled, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                body.name.strip(),
                body.channel_type,
                json.dumps(body.config or {}, ensure_ascii=False),
                json.dumps(body.scenes or ["course", "ddl", "radar", "digest"], ensure_ascii=False),
                int(body.is_enabled and body.channel_type == "windows_toast"),
                ts,
                ts,
            ),
        )
        row = conn.execute("SELECT * FROM push_channels WHERE id = ?", (cur.lastrowid,)).fetchone()
    return {"channel": _serialize_channel(row)}


@router.put("/notifications/channels/{channel_id}")
def update_push_channel(channel_id: int, body: PushChannelUpdate):
    """更新推送通道（提交脱敏掩码的密钥字段自动保留库中原值）。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM push_channels WHERE id = ?", (channel_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该推送通道")

        fields: list[str] = []
        values: list = []
        if body.name is not None:
            fields.append("name = ?")
            values.append(body.name.strip())
        if body.scenes is not None:
            fields.append("scenes_json = ?")
            values.append(json.dumps(body.scenes, ensure_ascii=False))
        if body.is_enabled and row["channel_type"] != "windows_toast" and not row["confirmed_at"]:
            raise HTTPException(409, "请先测试通道并在本机确认收到")
        if body.is_enabled is not None:
            fields.append("is_enabled = ?")
            values.append(int(body.is_enabled))
        if body.config is not None:
            try:
                old_cfg = json.loads(row["config_json"] or "{}")
            except json.JSONDecodeError:
                old_cfg = {}
            merged = dict(old_cfg)
            for k, v in body.config.items():
                s = str(v or "").strip()
                if k in _SENSITIVE_CHANNEL_KEYS and (not s or "••" in s or "****" in s):
                    continue
                merged[k] = v
            if old_cfg != merged:
                fields.extend(["is_enabled=0", "confirmed_at=''", "last_test_ok=0","last_tested_at=''"])
            fields.append("config_json = ?")
            values.append(json.dumps(merged, ensure_ascii=False))

        if fields:
            fields.append("updated_at = ?")
            values.append(now_iso())
            values.append(channel_id)
            conn.execute(f"UPDATE push_channels SET {', '.join(fields)} WHERE id = ?", values)

        updated = conn.execute("SELECT * FROM push_channels WHERE id = ?", (channel_id,)).fetchone()
    return {"channel": _serialize_channel(updated)}


@router.delete("/notifications/channels/{channel_id}")
def delete_push_channel(channel_id: int):
    """删除推送通道。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM push_channels WHERE id = ?", (channel_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该推送通道")
    return {"ok": True}


@router.post("/notifications/channels/{channel_id}/test")
async def test_push_channel(channel_id: int):
    """向指定通道发送一条测试通知，立刻验证配置是否打通。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM push_channels WHERE id = ?", (channel_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该推送通道")
        ch = dict(row)
        try:
            cfg = json.loads(ch["config_json"] or "{}")
        except json.JSONDecodeError:
            cfg = {}
        bot_name = get_app_settings_map(conn).get("bot_name", "AI 助手") or "AI 助手"

    import secrets
    title = "ScholarPilot 通道测试"
    content = "本次测试编号 " + secrets.token_hex(4)
    ok, err_msg = await send_to_channel(ch["channel_type"], cfg, title, content)

    ts = now_iso()
    with db_session() as conn:
        conn.execute(
            "UPDATE push_channels SET last_tested_at = ?, last_test_ok = ?, last_error = ?, updated_at = ? WHERE id = ? AND config_json=?",
            (ts, int(ok), err_msg[:300], ts, channel_id, ch["config_json"]),
        )
        conn.execute(
            """
            INSERT INTO notification_logs (dedup_key, scene, channel_id, channel_name, title, content, status, error_msg, created_at)
            VALUES ('', 'test', ?, ?, ?, ?, ?, ?, ?)
            """,
            (channel_id, ch["name"], title, content, "sent" if ok else "failed", err_msg[:300], ts),
        )
    return {"ok": ok, "error": err_msg or None}


@router.put("/notifications/rules")
def update_notification_rules(body: NotificationRulesUpdate):
    """保存勿扰时段、课前推送、DDL 预警天数、每日早晚报与补发开关设置。"""
    updates: dict[str, str] = {}
    if body.dnd_enabled is not None:
        updates["dnd_enabled"] = "1" if body.dnd_enabled else "0"
    if body.dnd_start is not None:
        updates["dnd_start"] = body.dnd_start
    if body.dnd_end is not None:
        updates["dnd_end"] = body.dnd_end
    if body.course_push_enabled is not None:
        updates["course_push_enabled"] = "1" if body.course_push_enabled else "0"
    if body.ddl_alert_days is not None:
        updates["ddl_alert_days"] = body.ddl_alert_days.strip()
    if body.digest_morning_enabled is not None:
        updates["digest_morning_enabled"] = "1" if body.digest_morning_enabled else "0"
    if body.digest_morning_time is not None:
        updates["digest_morning_time"] = body.digest_morning_time
    if body.digest_evening_enabled is not None:
        updates["digest_evening_enabled"] = "1" if body.digest_evening_enabled else "0"
    if body.digest_evening_time is not None:
        updates["digest_evening_time"] = body.digest_evening_time
    if body.digest_catchup_enabled is not None:
        updates["digest_catchup_enabled"] = "1" if body.digest_catchup_enabled else "0"

    if updates:
        with db_session() as conn:
            _save_settings(conn, updates)
    return {"ok": True}


@router.post("/notifications/digest/preview")
async def preview_daily_digest(body: DigestPreviewBody):
    """实时生成早报或晚报预览内容（不实际推送）。"""
    with db_session() as conn:
        title, content = await build_daily_digest(conn, body.mode)
    return {"title": title, "content": content}


@router.post("/notifications/digest/send")
async def send_daily_digest_now(body: DigestPreviewBody):
    """立即手动向已启用的通道发送一次早报或晚报（不受勿扰拦截）。"""
    with db_session() as conn:
        title, content = await build_daily_digest(conn, body.mode)
    res = await dispatch_notification(scene="digest", title=title, content=content, bypass_dnd=True)
    return {"title": title, "content": content, **res}


@router.post("/webhook/ingest")
async def webhook_ingest(
    request: Request,
    token: str = Query(default=""),
    x_ingest_token: str | None = Header(default=None),
):
    """
    外部任意门快捷投喂接口：
    配合手机 HTTP Shortcuts 或浏览器书签脚本，1 秒把文本或网址甩进收集箱并可选 AI 提炼（含防 SSRF 校验）。
    """
    with db_session() as conn:
        _, ing_tok = _ensure_tokens(conn)

    supplied = (x_ingest_token or token or "").strip()
    if not supplied or not secrets.compare_digest(supplied, ing_tok):
        raise HTTPException(status_code=401, detail="快捷投喂 Token 无效")

    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="请发送合法 JSON 请求体") from exc

    title = str(body.get("title") or "").strip()
    text = str(body.get("text") or body.get("raw_content") or "").strip()
    url = str(body.get("url") or "").strip()
    auto_analyze = bool(body.get("auto_analyze", True))

    if not text and not url:
        raise HTTPException(status_code=400, detail="text 或 url 至少要传一项")

    if url:
        try:
            safe_url = validate_external_url(url)
            raw_html, _ = await fetch_html(safe_url, engine="auto")
            art = extract_clean_article(raw_html, safe_url)
            title = title or art["title"]
            text = f"来源链接：{safe_url}\n\n{art['text']}" + (f"\n\n补充备注：{text}" if text else "")
        except Exception as exc:
            text = f"来源链接：{url}\n（正文抓取未成功：{exc}）\n\n{text}".strip()

    from app.routers.inbox import _run_ai_analysis_for_item, serialize_inbox_row

    ts = now_iso()
    init_title = title[:140] or (text.splitlines()[0][:36] if text else "外部快捷投喂")
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO inbox_items (title, raw_content, source_type, ai_status, created_at, updated_at)
            VALUES (?, ?, 'url', 'pending', ?, ?)
            """,
            (init_title, text, ts, ts),
        )
        item_id = cur.lastrowid
        upsert_search_doc(conn, "inbox", int(item_id), init_title, text, meta="url")

    notice = ""
    if auto_analyze and item_id is not None:
        with db_session() as conn:
            ready = has_active_profile(conn)
        if ready:
            try:
                await _run_ai_analysis_for_item(int(item_id))
            except LLMError as exc:
                notice = f"已存入暂存箱，但 AI 提炼失败：{exc}"

    with db_session() as conn:
        row = conn.execute("SELECT * FROM inbox_items WHERE id = ?", (item_id,)).fetchone()
    return {"ok": True, "item": serialize_inbox_row(row), "notice": notice}


@router.get("/backup/export")
def export_full_backup(sanitize: bool = Query(default=False)):
    """
    一键打包备份全部 D 盘数据：
    - 使用 SQLite 原生 .backup() 生成一致性的临时库快照（在 D 盘 data 目录），避免读写冲突损坏；
    - 支持 ?sanitize=true 导出脱敏版分享包（自动清除所有 API Key、平台密钥与访问口令）；
    - 连同 data/notes/ 下的所有 Markdown 笔记打包成 ZIP 下载。
    """
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    tmp_db_snapshot = DATA_DIR / f"_backup_tmp_{stamp}.db"
    zip_buffer = io.BytesIO()

    try:
        src_conn = sqlite3.connect(str(DB_PATH))
        dst_conn = sqlite3.connect(str(tmp_db_snapshot))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        if sanitize:
            sanitize_sqlite_backup(tmp_db_snapshot)

        with zipfile.ZipFile(zip_buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db_snapshot, arcname="scholarpilot.db")
            if NOTES_DIR.exists():
                for note_file in NOTES_DIR.rglob("*"):
                    if note_file.is_file():
                        rel = Path("notes") / note_file.relative_to(NOTES_DIR)
                        zf.write(note_file, arcname=str(rel).replace("\\", "/"))
    finally:
        if tmp_db_snapshot.exists():
            try:
                os.remove(tmp_db_snapshot)
            except OSError:
                pass

    zip_buffer.seek(0)
    prefix = "ScholarPilot_CleanBackup" if sanitize else "ScholarPilot_Backup"
    filename = f"{prefix}_{stamp}.zip"
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
