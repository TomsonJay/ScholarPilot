"""
ScholarPilot 阶段 4 统一 API 路由模块
包含 4 大核心升级接口：
1. /api/search：全站 Ctrl+K 跨模块聪明搜索（笔记/错题/闪卡/暂存箱/雷达/大事/课表）
2. /api/coach/*：每周 AI 学业体检报告 & 考前急救箱
3. /api/skills/*：乐高自定义 API 技能插槽（增删改查 + 一键在线试运行）
4. /api/backup/*：数据保险箱 2.0（本地自动/手动快照、安全 ZIP 还原、闪卡 CSV 导出）
"""

import csv
from datetime import datetime
import io
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from typing import Any, Literal
import zipfile

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import BACKUPS_DIR, DATA_DIR, DB_PATH, NOTES_DIR
from app.database import db_session, init_db, now_iso
from app.notifier import dispatch_notification
from app.search_engine import global_search, rebuild_search_index
from app.security import sanitize_sqlite_backup
from app.skill_runner import execute_api_skill
from app.study_coach import (
    _serialize_report_row,
    build_exam_rescue_pack,
    collect_weekly_metrics,
    generate_weekly_report,
)

router = APIRouter(prefix="/api", tags=["phase4"])


# ========================
# 一、全站 Ctrl+K 聪明搜索
# ========================


@router.get("/search")
def search_everything(
    q: str = Query(default="", max_length=120),
    scope: str = Query(default="all", max_length=30),
    limit: int = Query(default=24, ge=1, le=50),
):
    """一次搜索贯穿 7 大模块，返回按相关度排序的直达跳转条目。"""
    clean_q = q.strip()
    if not clean_q:
        return {"query": "", "results": []}
    with db_session() as conn:
        results = global_search(conn, query=clean_q, scope=scope, limit=limit)
    return {"query": clean_q, "results": results}


@router.post("/search/rebuild")
def rebuild_full_search_index():
    """手动触发全站 FTS5 全文检索索引全量重建（覆盖笔记/错题/闪卡/暂存箱/雷达/大事/课表）。"""
    with db_session() as conn:
        counts = rebuild_search_index(conn)
    return {"ok": True, "indexed": counts}


# ========================
# 二、每周 AI 学业体检 & 考前急救
# ========================


class WeeklyGenerateBody(BaseModel):
    """生成每周学业体检报告请求体。"""

    push_now: bool = False


@router.get("/coach/weekly-reports")
def list_weekly_reports():
    """获取最近 8 份学业体检周报及本周实时学习指标。"""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM weekly_reports ORDER BY id DESC LIMIT 8"
        ).fetchall()
        current_metrics = collect_weekly_metrics(conn)
    return {
        "reports": [_serialize_report_row(r) for r in rows],
        "current_metrics": current_metrics,
    }


@router.post("/coach/weekly-reports/generate")
async def create_weekly_report(body: WeeklyGenerateBody | None = None):
    """立即生成一份最新学业体检周报，并支持顺手推送到已启用的手机通道。"""
    push_now = bool(body.push_now) if body else False
    with db_session() as conn:
        report = await generate_weekly_report(conn, save=True)

    push_result = None
    if push_now:
        push_result = await dispatch_notification(
            scene="digest",
            title=f"🩺 ScholarPilot 学业周报（{report['week_label']}）",
            content=report["markdown_report"],
            bypass_dnd=True,
        )
        if push_result.get("sent", 0) > 0:
            with db_session() as conn:
                conn.execute("UPDATE weekly_reports SET pushed = 1 WHERE id = ?", (report["id"],))
            report["pushed"] = True

    return {"ok": True, "report": report, "push_result": push_result}


@router.get("/coach/exam-rescue")
def get_exam_rescue_pack(subject: str = Query(default="", max_length=40)):
    """打包最容易忘的闪卡 + 待复盘错题 + 红灯知识点 + 近期考试，用于考前集中突击。"""
    with db_session() as conn:
        return build_exam_rescue_pack(conn, subject=subject)


# ========================
# 三、乐高自定义 API 技能插槽
# ========================


class SkillParamField(BaseModel):
    """技能参数定义字段。"""

    name: str = Field(..., min_length=1, max_length=40)
    label: str = Field(default="", max_length=60)
    default: str = Field(default="", max_length=120)
    required: bool = True


class SkillCreateBody(BaseModel):
    """新建自定义 API 技能请求体。"""

    skill_key: str = Field(default="", max_length=50)
    name: str = Field(..., min_length=1, max_length=60)
    description: str = Field(default="", max_length=300)
    method: Literal["GET", "POST"] = "GET"
    url_template: str = Field(..., min_length=8, max_length=500)
    headers: dict[str, str] = Field(default_factory=dict)
    body_template: str = Field(default="", max_length=2000)
    params_schema: list[SkillParamField] = Field(default_factory=list)
    response_hint: str = Field(default="", max_length=200)
    is_enabled: bool = True


class SkillUpdateBody(BaseModel):
    """编辑自定义 API 技能请求体。"""

    name: str | None = Field(default=None, min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=300)
    method: Literal["GET", "POST"] | None = None
    url_template: str | None = Field(default=None, min_length=8, max_length=500)
    headers: dict[str, str] | None = None
    body_template: str | None = Field(default=None, max_length=2000)
    params_schema: list[SkillParamField] | None = None
    response_hint: str | None = Field(default=None, max_length=200)
    is_enabled: bool | None = None


class SkillTestBody(BaseModel):
    """试运行一条 API 技能。"""

    params: dict[str, Any] = Field(default_factory=dict)


def _serialize_skill(row) -> dict[str, Any]:
    """将 custom_api_skills 表行转成前端易读对象。"""
    d = dict(row)
    try:
        d["headers"] = json.loads(d.pop("headers_json") or "{}")
    except json.JSONDecodeError:
        d["headers"] = {}
    try:
        d["params_schema"] = json.loads(d.pop("params_schema_json") or "[]")
    except json.JSONDecodeError:
        d["params_schema"] = []
    d["is_enabled"] = bool(d.get("is_enabled"))
    d["is_preset"] = bool(d.get("is_preset"))
    return d


@router.get("/skills")
def list_api_skills():
    """列出全部内置与用户自定义的乐高 API 技能。"""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM custom_api_skills ORDER BY is_preset DESC, id ASC"
        ).fetchall()
    return {"skills": [_serialize_skill(r) for r in rows]}


@router.post("/skills")
def create_api_skill(body: SkillCreateBody):
    """新增一条自定义乐高 API 技能（自动校验 http/https 协议）。"""
    url = body.url_template.strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(status_code=400, detail="接口地址必须以 http:// 或 https:// 开头")

    # 生成合法稳定的英数字 skill_key，便于大模型精准调用
    raw_key = re.sub(r"[^a-zA-Z0-9_]+", "_", body.skill_key.strip()).strip("_").lower()
    skill_key = raw_key or f"skill_{secrets.token_hex(4)}"
    ts = now_iso()

    with db_session() as conn:
        exists = conn.execute(
            "SELECT 1 FROM custom_api_skills WHERE skill_key = ?", (skill_key,)
        ).fetchone()
        if exists:
            skill_key = f"{skill_key}_{secrets.token_hex(2)}"

        cur = conn.execute(
            """
            INSERT INTO custom_api_skills (
                skill_key, name, description, method, url_template, headers_json,
                body_template, params_schema_json, response_hint, is_enabled, is_preset,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                skill_key,
                body.name.strip(),
                body.description.strip(),
                body.method,
                url,
                json.dumps(body.headers, ensure_ascii=False),
                body.body_template,
                json.dumps([p.model_dump() for p in body.params_schema], ensure_ascii=False),
                body.response_hint.strip(),
                1 if body.is_enabled else 0,
                ts,
                ts,
            ),
        )
        row = conn.execute("SELECT * FROM custom_api_skills WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _serialize_skill(row)


@router.put("/skills/{skill_id}")
def update_api_skill(skill_id: int, body: SkillUpdateBody):
    """启用/停用或修改一条乐高 API 技能。"""
    with db_session() as conn:
        existing = conn.execute("SELECT * FROM custom_api_skills WHERE id = ?", (skill_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到该技能")

        if body.url_template is not None:
            u = body.url_template.strip()
            if not (u.startswith("http://") or u.startswith("https://")):
                raise HTTPException(status_code=400, detail="接口地址必须以 http:// 或 https:// 开头")

        conn.execute(
            """
            UPDATE custom_api_skills SET
                name = ?,
                description = ?,
                method = ?,
                url_template = ?,
                headers_json = ?,
                body_template = ?,
                params_schema_json = ?,
                response_hint = ?,
                is_enabled = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                body.name.strip() if body.name is not None else existing["name"],
                body.description.strip() if body.description is not None else existing["description"],
                body.method if body.method is not None else existing["method"],
                body.url_template.strip() if body.url_template is not None else existing["url_template"],
                json.dumps(body.headers, ensure_ascii=False)
                if body.headers is not None
                else existing["headers_json"],
                body.body_template if body.body_template is not None else existing["body_template"],
                json.dumps([p.model_dump() for p in body.params_schema], ensure_ascii=False)
                if body.params_schema is not None
                else existing["params_schema_json"],
                body.response_hint.strip() if body.response_hint is not None else existing["response_hint"],
                (1 if body.is_enabled else 0) if body.is_enabled is not None else existing["is_enabled"],
                now_iso(),
                skill_id,
            ),
        )
        updated = conn.execute("SELECT * FROM custom_api_skills WHERE id = ?", (skill_id,)).fetchone()
    return _serialize_skill(updated)


@router.delete("/skills/{skill_id}")
def delete_api_skill(skill_id: int):
    """删除一条自定义技能（内置示例建议停用，但如用户想删也允许）。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM custom_api_skills WHERE id = ?", (skill_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该技能")
    return {"ok": True}


@router.post("/skills/{skill_id}/test")
async def test_api_skill(skill_id: int, body: SkillTestBody | None = None):
    """在线一键试运行指定 API 技能，查看真实返回摘要与耗时。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM custom_api_skills WHERE id = ?", (skill_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该技能")
        result = await execute_api_skill(conn, dict(row), body.params if body else {})
    return result


# ========================
# 四、数据保险箱 2.0（本地快照、安全 ZIP 还原、闪卡 CSV）
# ========================


def create_local_snapshot(prefix: str = "manual", max_keep: int = 5, sanitize: bool = False) -> dict[str, Any]:
    """
    在 D 盘 data/backups/ 下生成一份一致性热备份 ZIP，并自动清理超额的旧快照（默认最多保留 5 份）。
    若 sanitize=True，则自动抹除临时副本里的 API Key、平台密钥与访问口令后再打包，方便分享交流。
    """
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    tmp_db = DATA_DIR / f"_snap_tmp_{stamp}.db"
    tag = f"{prefix}_clean" if sanitize else prefix
    zip_path = BACKUPS_DIR / f"{tag}_{stamp}.zip"

    try:
        # 1. 使用 SQLite 原生 .backup() 生成一致性热快照，防止文件占用冲突
        src_conn = sqlite3.connect(str(DB_PATH))
        dst_conn = sqlite3.connect(str(tmp_db))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        # 1.5 按需对临时快照副本执行脱敏清洗，绝不影响线上真实数据库
        if sanitize:
            sanitize_sqlite_backup(tmp_db)

        # 2. 将数据库快照和全部 Markdown 笔记打包写入 D 盘 backups 目录
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, arcname="scholarpilot.db")
            if NOTES_DIR.exists():
                for note_file in NOTES_DIR.rglob("*"):
                    if note_file.is_file():
                        rel = Path("notes") / note_file.relative_to(NOTES_DIR)
                        zf.write(note_file, arcname=str(rel).replace("\\", "/"))
    finally:
        if tmp_db.exists():
            try:
                os.remove(tmp_db)
            except OSError:
                pass

    # 3. 滚动清理同前缀旧快照，避免长期占用 D 盘空间
    same_prefix = sorted(
        BACKUPS_DIR.glob(f"{tag}_*.zip"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old_zip in same_prefix[max_keep:]:
        try:
            old_zip.unlink(missing_ok=True)
        except OSError:
            pass

    st = zip_path.stat()
    return {
        "filename": zip_path.name,
        "size_kb": round(st.st_size / 1024, 1),
        "created_at": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        "kind": tag,
        "sanitized": sanitize,
    }


@router.get("/backup/snapshots")
def list_backup_snapshots():
    """列出 D 盘 data/backups/ 下所有本地备份快照。"""
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(BACKUPS_DIR.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    snapshots = []
    for p in files[:20]:
        st = p.stat()
        kind = "auto" if p.name.startswith("auto_") else ("pre_restore" if p.name.startswith("pre_restore_") else "manual")
        snapshots.append(
            {
                "filename": p.name,
                "size_kb": round(st.st_size / 1024, 1),
                "created_at": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "kind": kind,
            }
        )
    return {"snapshots": snapshots, "backups_dir": str(BACKUPS_DIR)}


@router.post("/backup/snapshot")
def create_snapshot_now(sanitize: bool = Query(default=False)):
    """手动立即拍一份本地快照保存到 D 盘 data/backups/（传 sanitize=true 可导出脱敏分享包）。"""
    snap = create_local_snapshot(prefix="manual", max_keep=5, sanitize=sanitize)
    return {"ok": True, "snapshot": snap}


@router.post("/backup/restore")
async def restore_from_backup_zip(file: UploadFile = File(...)):
    """
    从之前导出的 ScholarPilot_Backup_*.zip 一键安全还原全部数据：
    1. 严格校验 ZIP 格式与 SQLite 完整性（PRAGMA integrity_check）；
    2. 覆盖前先在 D 盘留一份 pre_restore_ 防呆后悔快照；
    3. 使用 SQLite 原生 .backup() 热还原数据库，彻底避开 Windows 文件占用锁死报错。
    """
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="请上传有效的 .zip 备份文件")

    raw_bytes = await file.read()
    if len(raw_bytes) > 100 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="备份文件过大（超过 100MB）")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    tmp_db = DATA_DIR / f"_restore_tmp_{stamp}.db"
    restored_notes = 0

    try:
        try:
            zf = zipfile.ZipFile(io.BytesIO(raw_bytes), "r")
        except zipfile.BadZipFile as exc:
            raise HTTPException(status_code=400, detail="文件不是合法的 ZIP 压缩包，无法还原") from exc

        with zf:
            names = zf.namelist()
            if "scholarpilot.db" not in names:
                raise HTTPException(status_code=400, detail="备份包内缺少 scholarpilot.db，不是 ScholarPilot 备份包")

            # 1. 先提取待还原数据库到 D 盘临时文件并做完整性体检
            tmp_db.write_bytes(zf.read("scholarpilot.db"))
            check_conn = sqlite3.connect(str(tmp_db))
            try:
                chk = check_conn.execute("PRAGMA integrity_check").fetchone()
                if not chk or str(chk[0]).lower() != "ok":
                    raise HTTPException(status_code=400, detail="备份包里的数据库文件已损坏，已终止还原")
                # 在快照副本中先检查兼容性并重定位笔记，验证失败时不触碰当前数据库。
                for table in ("notes", "app_settings", "studio_tools", "studio_items", "learning_spaces", "push_channels"):
                    if not check_conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                        raise HTTPException(status_code=400, detail="备份缺少必要的数据表")
                for row_id, old in check_conn.execute("SELECT id,file_path FROM notes").fetchall():
                    leaf = Path(old.replace(chr(92), "/")).name
                    if not leaf or leaf in {".", ".."} or f"notes/{leaf}" not in names:
                        raise HTTPException(status_code=400, detail="快照缺少笔记文件，已取消恢复")
                    check_conn.execute("UPDATE notes SET file_path=? WHERE id=?", (leaf, row_id))
                # A snapshot must not silently reinstate a previously revoked recipient.
                if check_conn.execute("SELECT 1 FROM sqlite_master WHERE name='private_bindings'").fetchone():
                    check_conn.execute("DELETE FROM private_bindings")
                    check_conn.execute("""UPDATE push_channels SET is_enabled=0,confirmed_at='',last_test_ok=0,last_tested_at=''
                                          WHERE channel_type!='windows_toast'""")
                check_conn.execute("""UPDATE app_settings SET value='' WHERE key IN
                    ('remote_session_secret','feishu_enabled','dingtalk_enabled','bot_webhook_token','ingest_webhook_token')""")
                check_conn.commit()
            except sqlite3.DatabaseError as exc:
                raise HTTPException(status_code=400, detail="备份包里的数据库文件无效或已损坏，已终止还原") from exc
            finally:
                check_conn.close()

            # 2. 确认新包没问题后，先给当前现有数据留一份防呆快照
            safety_snap = create_local_snapshot(prefix="pre_restore", max_keep=3)

            # 3. 用 SQLite .backup() 安全覆写当前数据库（避免 Windows 删改文件锁冲突）
            src_conn = sqlite3.connect(str(tmp_db))
            dst_conn = sqlite3.connect(str(DB_PATH))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()

            # 4. 安全还原 notes/*.md 文件（严格防目录穿越）
            notes_root = NOTES_DIR.resolve()
            for member in names:
                norm_name = member.replace("\\", "/")
                if not norm_name.startswith("notes/") or norm_name.endswith("/"):
                    continue
                rel_part = norm_name[len("notes/") :]
                target_path = (notes_root / rel_part).resolve()
                if not target_path.is_relative_to(notes_root):
                    continue
                target_path.parent.mkdir(parents=True, exist_ok=True)
                target_path.write_bytes(zf.read(member))
                restored_notes += 1

        # 5. 确保旧版本备份包还原后也补齐最新阶段的数据表结构，并全量重建 FTS5 全文搜索索引
        init_db()
        with db_session() as conn:
            rebuild_search_index(conn)
    finally:
        if tmp_db.exists():
            try:
                os.remove(tmp_db)
            except OSError:
                pass

    return {
        "ok": True,
        "message": f"数据已成功还原（含 {restored_notes} 篇笔记），并已自动为你备份还原前快照 {safety_snap['filename']}！",
        "safety_snapshot": safety_snap,
    }


@router.get("/backup/flashcards.csv")
def export_flashcards_csv():
    """导出通用 UTF-8 BOM CSV 闪卡清单，方便用 Excel 打开或导入 Anki 等第三方工具。"""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT subject, front, back, tip, due_date FROM flashcards ORDER BY subject ASC, id ASC"
        ).fetchall()

    buf = io.StringIO()
    # 写入 UTF-8 BOM，确保 Windows Excel 双击直接不乱码
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(["科目", "正面问题", "背面答案", "记忆口诀", "下次复习日"])
    for r in rows:
        writer.writerow([r["subject"], r["front"], r["back"], r["tip"], r["due_date"]])

    stamp = datetime.now().strftime("%Y%m%d")
    return StreamingResponse(
        iter([buf.getvalue().encode("utf-8")]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="ScholarPilot_Flashcards_{stamp}.csv"'},
    )
