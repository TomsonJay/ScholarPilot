"""
ScholarPilot 万能动态学习画布 2.0 API 路由
包含：
1. /api/studio/usage：真实 LLM Token 消费明细账单；
2. /api/studio/templates：全真模拟考蓝图模板库；
3. /api/studio/tools/*：学习工具列表、模板建卷、真题导入、现场编译、配方编辑、模考交卷、重考与批量入错题本；
4. /api/studio/items/*：单题作答保存、拍照批步骤分、AI 文本主观题阅卷、加入错题本；
5. /api/studio/syllabi/*：无电子版教材目录树（报书名 / 上传考纲文档 / 拍目录 / 拍重点 / 拍习题 / 圈定范围生成模拟卷）。
"""

from datetime import date
import json
from pathlib import Path
import re
import secrets
import sqlite3
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from app.answer_rules import answer_known
from app.config import EXPORTS_DIR
from app.database import db_session, now_iso, record_daily_activity
from app.doc_parser import DocParseError, extract_text_from_file
from app.exam_docx import build_exam_docx_bytes
from app.llm_client import LLMError
from app.studio_engine import (
    ATOM_TYPES,
    BATCH_SIZE,
    STUDIO_BLUEPRINT_TEMPLATES,
    _build_batch_specs,
    _insert_materialized_items,
    analyze_sample_paper_to_blueprint,
    compile_new_studio_tool,
    compile_studio_tool_from_import,
    compile_studio_tool_from_template,
    compute_subtitle,
    create_tool_from_blueprint,
    evaluate_and_submit_exam,
    export_tool_exam_pack,
    generate_batch_items_with_llm,
    generate_syllabus_from_book,
    generate_syllabus_from_text,
    grade_handwritten_photo,
    grade_subjective_text_item,
    import_tool_exam_pack,
    load_studio_batch,
    parse_sections_from_text,
    plan_exam_blueprint,
    rebuild_tool_items_from_sections,
    scan_syllabus_photo,
    seed_default_studio_data,
    serialize_syllabus,
    serialize_tool_detail,
    serialize_tool_summary,
)
from app.study_coach import sync_weakness_to_knowledge_nodes

router = APIRouter(prefix="/api/studio", tags=["studio"])

AtomLiteral = Literal[
    "choice",
    "multi_choice",
    "judge",
    "blank",
    "listening",
    "reading",
    "cloze",
    "code",
    "essay",
    "flashcard",
]


class CompileToolBody(BaseModel):
    """现场编译新学习工具请求体。"""

    prompt: str = Field(..., min_length=2, max_length=400)


class PlanBlueprintBody(BaseModel):
    """AI 规划任意考试蓝图请求体（显式控制是否联网搜寻考试样式）。"""

    exam_name: str = Field(..., min_length=1, max_length=80)
    allow_web_search: bool = False
    extra_requirements: str = Field(default="", max_length=400)


class FromBlueprintBody(BaseModel):
    """按确认/微调后的蓝图正式生成试卷请求体。"""

    title: str = Field(..., min_length=1, max_length=40)
    nav_label: str = Field(default="", max_length=20)
    style_summary: str = Field(default="", max_length=600)
    features: dict[str, Any] = Field(default_factory=dict)
    sections: list[dict[str, Any]] = Field(..., min_length=1)


class SectionItem(BaseModel):
    """组卷大题配方字段。"""

    id: str = Field(default="", max_length=60)
    name: str = Field(..., min_length=1, max_length=40)
    atomType: AtomLiteral
    count: int = Field(..., ge=1, le=100)
    pointsEach: int = Field(..., ge=1, le=50)


class FromTemplateBody(BaseModel):
    """从蓝图模板创建新模拟考或刷题工具请求体。"""

    template_key: str = Field(..., min_length=1, max_length=60)
    custom_title: str = Field(default="", max_length=40)
    sections: list[SectionItem] | None = None
    timer_minutes: int | None = Field(default=None, ge=0, le=300)
    exam_mode: Literal["practice", "exam"] | None = None


class UpdateRecipeBody(BaseModel):
    """更新「📋 题量」配方请求体。"""

    sections: list[SectionItem] = Field(default_factory=list)
    quick_text: str = Field(default="", max_length=300)


class UpdateFeaturesBody(BaseModel):
    """0 Token 开关与考场规则调整。"""

    timerSeconds: int | None = Field(default=None, ge=0, le=18000)
    tts: bool | None = None
    hint: bool | None = None
    photoUpload: bool | None = None
    sympyVerified: bool | None = None
    examMode: Literal["practice", "exam"] | None = None
    passScore: int | None = Field(default=None, ge=0, le=1000)
    autoNext: bool | None = None
    strictListening: bool | None = None
    scoreScale: int | None = Field(default=None, ge=0, le=1000)


class MutateBody(BaseModel):
    """一句话调整当前工具界面、时长与考场规则。"""

    instruction: str = Field(..., min_length=1, max_length=200)


class LoadBatchBody(BaseModel):
    """按需懒加载指定起始下标的 10 题批次。"""

    start_index: int = Field(..., ge=0)


class SubmitExamBody(BaseModel):
    """整卷交卷判分请求体。"""

    elapsed_seconds: int = Field(default=0, ge=0)
    grade_subjective: bool = True


class SaveItemStateBody(BaseModel):
    """持久化单题作答状态，切题或刷新页面不丢失。"""

    user_state: dict[str, Any] = Field(default_factory=dict)
    record_activity_kind: Literal["", "quiz", "flashcard"] = ""


class GradePhotoBody(BaseModel):
    """手写草稿拍照批步骤分请求体。"""

    image_base64: str = Field(..., min_length=20, max_length=6000000)
    image_mime: str = Field(default="image/png", max_length=60)


class GradeTextBody(BaseModel):
    """主观文本题（作文/翻译/案例分析）AI 阅卷请求体。"""

    answer_text: str = Field(..., max_length=10000)


class BookSyllabusBody(BaseModel):
    """路径 A：报书名生成教材目录树。"""

    book_title: str = Field(..., min_length=1, max_length=80)


class ScanSyllabusPhotoBody(BaseModel):
    """路径 B：无电子版教材时拍目录/重点/习题照片。"""

    scan_kind: Literal["catalog", "teacher_key", "homework"]
    image_base64: str = Field(..., min_length=20, max_length=6000000)
    image_mime: str = Field(default="image/png", max_length=60)


class UpdateSyllabusBody(BaseModel):
    """保存目录树章节「必考/了解/不考」切换状态（0 Token）。"""

    book_title: str | None = Field(default=None, max_length=80)
    chapters: list[dict[str, Any]]


class GenerateExamFromSyllabusBody(BaseModel):
    """根据自由圈定的教材范围生成模拟卷。"""

    sections: list[SectionItem] | None = None
    timer_minutes: int = Field(default=90, ge=0, le=300)
    include_know: bool = False
    exam_mode: Literal["practice", "exam"] = "exam"
    pass_score: int = Field(default=60, ge=0, le=1000)


@router.get("/usage")
def get_llm_usage():
    """读取真实大模型 Token 消耗统计（按今日与累计汇总）。"""
    today_prefix = date.today().isoformat()
    with db_session() as conn:
        today_tokens = conn.execute(
            "SELECT COALESCE(SUM(total_tokens), 0) FROM llm_usage_logs WHERE created_at LIKE ?",
            (f"{today_prefix}%",),
        ).fetchone()[0]
        total_tokens = conn.execute(
            "SELECT COALESCE(SUM(total_tokens), 0) FROM llm_usage_logs"
        ).fetchone()[0]
    est_cost = round((int(total_tokens) / 1_000_000) * 1.5, 4)
    return {
        "today_tokens": int(today_tokens),
        "total_tokens": int(total_tokens),
        "estimated_cost_yuan": est_cost,
    }


def _legacy_only(conn, tool_id=None, item_id=None):
    if item_id is not None:
        row = conn.execute("SELECT tool_id FROM studio_items WHERE id=?", (item_id,)).fetchone()
        tool_id = row[0] if row else None
    if conn.execute("SELECT 1 FROM paper_versions WHERE tool_id=?", (tool_id,)).fetchone():
        raise HTTPException(409, "已定稿，请从备卷页打开或重做")


@router.get("/templates")
def list_studio_templates():
    """获取内置全真模拟考蓝图模板列表。"""
    return {"templates": STUDIO_BLUEPRINT_TEMPLATES}


@router.get("/tools")
def list_studio_tools():
    """列出全部学习工具（自动幂等补齐科目一/四级等预设工具）。"""
    with db_session() as conn:
        seed_default_studio_data(conn)
        rows = conn.execute(
            "SELECT * FROM studio_tools WHERE id NOT IN (SELECT tool_id FROM paper_versions) ORDER BY is_preset DESC, id ASC"
        ).fetchall()
        tools = [serialize_tool_summary(r) for r in rows]
    return {"tools": tools, "atom_types": ATOM_TYPES}


@router.get("/tools/{tool_id}")
def get_studio_tool_detail(tool_id: int):
    """获取单个学习工具的完整配方、全部题号槽位与用户作答存档。"""
    with db_session() as conn:
        _legacy_only(conn, tool_id=tool_id)
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该学习工具")
        return serialize_tool_detail(conn, row)


@router.post("/tools/compile")
async def compile_studio_tool(body: CompileToolBody):
    """根据用户输入的一句话现场编译全新学习工具并生成首批 10 题。"""
    with db_session() as conn:
        new_id = await compile_new_studio_tool(conn, body.prompt)
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (new_id,)).fetchone()
        return serialize_tool_detail(conn, row)


@router.post("/tools/from-template")
async def create_tool_from_template(body: FromTemplateBody):
    """从精选模拟考模板克隆创建一份独立可考的新试卷。"""
    with db_session() as conn:
        try:
            custom_secs = [s.model_dump() for s in body.sections] if body.sections else None
            new_id = await compile_studio_tool_from_template(
                conn,
                body.template_key,
                custom_title=body.custom_title,
                custom_sections=custom_secs,
                timer_minutes=body.timer_minutes,
                exam_mode=body.exam_mode,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (new_id,)).fetchone()
        return serialize_tool_detail(conn, row)


@router.post("/tools/plan-blueprint")
async def plan_studio_blueprint(body: PlanBlueprintBody):
    """根据任意考试名称（可选经用户授权联网检索真实试卷样式）生成可预览微调的试卷蓝图。"""
    with db_session() as conn:
        bp = await plan_exam_blueprint(
            conn,
            exam_name=body.exam_name,
            allow_web_search=body.allow_web_search,
            extra_requirements=body.extra_requirements,
        )
        return {"ok": True, "blueprint": bp}


@router.post("/tools/from-blueprint")
async def create_studio_tool_from_blueprint(body: FromBlueprintBody):
    """根据用户确认或修改后的蓝图正式创建工具并生成首批题目。"""
    with db_session() as conn:
        new_id = await create_tool_from_blueprint(conn, body.model_dump())
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (new_id,)).fetchone()
        return serialize_tool_detail(conn, row)


@router.post("/tools/analyze-sample")
async def analyze_sample_paper(
    title: str = Form("上传样卷"),
    raw_text: str = Form(""),
    file: UploadFile | None = File(default=None),
):
    """用户上传模拟样卷（样式克隆通道）：解析样卷结构与命题风格，输出可微调蓝图用于出全新模拟卷。"""
    combined_text = raw_text.strip()
    images: list[dict[str, str]] = []
    if file is not None and file.filename:
        raw_bytes = await file.read()
        if len(raw_bytes) > 15 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="上传文件不能超过 15MB")
        try:
            parsed_doc = extract_text_from_file(file.filename, raw_bytes)
        except DocParseError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if parsed_doc.get("kind") == "image":
            images = parsed_doc.get("images") or []
        doc_text = str(parsed_doc.get("text") or "").strip()
        if doc_text:
            combined_text = f"{combined_text}\n{doc_text}".strip()
        if not title or title == "上传样卷":
            title = Path(file.filename).stem[:40] or title

    if len(combined_text) < 8 and not images:
        raise HTTPException(status_code=400, detail="请粘贴样卷内容或上传试卷文件")

    with db_session() as conn:
        try:
            bp = await analyze_sample_paper_to_blueprint(
                conn,
                title=title,
                raw_text=combined_text,
                images=images or None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "blueprint": bp}


@router.post("/tools/import-pack")
async def import_studio_exam_pack(file: UploadFile = File(...)):
    """0 Token 导入 .spexam.json 离线题库包。"""
    raw_bytes = await file.read()
    if len(raw_bytes) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="题库包文件不能超过 15MB")
    try:
        pack = json.loads(raw_bytes.decode("utf-8-sig"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"题库包 JSON 解析失败：{exc}") from exc

    with db_session() as conn:
        try:
            new_id = import_tool_exam_pack(conn, pack)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (new_id,)).fetchone()
        return serialize_tool_detail(conn, row)


@router.post("/tools/from-import")
async def create_tool_from_import(
    title: str = Form("导入真题模拟卷"),
    raw_text: str = Form(""),
    exam_mode: str = Form("exam"),
    timer_minutes: int = Form(45),
    allow_vision: bool = Form(False),
    file: UploadFile | None = File(default=None),
):
    """接收用户粘贴文本或上传真题文档/图片（.txt/.md/.docx/.pdf/.png/.jpg），解析生成独立模拟卷。"""
    combined_text = raw_text.strip()
    images: list[dict[str, str]] = []
    if file is not None and file.filename:
        raw_bytes = await file.read()
        if len(raw_bytes) > 15 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="上传文件不能超过 15MB")
        if file.filename.lower().endswith((".pdf",".docx")):
            from app.study_bank import parse_material
            from starlette.concurrency import run_in_threadpool
            try:
                parsed = await run_in_threadpool(parse_material,file.filename,raw_bytes,combined_text)
            except Exception as exc:
                raise HTTPException(400, "无法完整读取该文档，请检查文件或在本地备卷中预览") from exc
            if parsed["issues"] or not parsed["items"]:
                raise HTTPException(400, "文档有图片、缺页或未识别项，请从本地备卷入口逐项核对")
            from app.studio.compiler import materialize_import
            with db_session() as conn:
                key=materialize_import(conn,(title or Path(file.filename).stem)[:40],parsed["items"],exam_mode,timer_minutes)
                return serialize_tool_detail(conn,conn.execute("SELECT * FROM studio_tools WHERE id=?",(key,)).fetchone())
        try:
            parsed_doc = extract_text_from_file(file.filename, raw_bytes)
        except DocParseError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if parsed_doc.get("kind") == "image":
            if not allow_vision:
                raise HTTPException(status_code=400, detail="识图前请明确允许向所选模型发送图片。")
            images = parsed_doc.get("images") or []
            if int(parsed_doc.get("page_count", 0)) > len(images):
                raise HTTPException(status_code=400, detail="扫描卷未完整读取，请按页上传。")
        elif int(parsed_doc.get("page_count", 0)) > 60 and file.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="PDF 超过 60 页，请拆分后再导入")
        doc_text = str(parsed_doc.get("text") or "").strip()
        if doc_text:
            combined_text = f"{combined_text}\n{doc_text}".strip()
        if not title or title == "导入真题模拟卷":
            title = Path(file.filename).stem[:40] or title

    if len(combined_text) < 8 and not images:
        raise HTTPException(status_code=400, detail="请粘贴真题文本或上传包含题目的文件/截图")

    with db_session() as conn:
        try:
            new_id = await compile_studio_tool_from_import(
                conn,
                title=title,
                raw_text=combined_text,
                exam_mode=exam_mode,
                timer_minutes=timer_minutes,
                images=images or None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (new_id,)).fetchone()
        return serialize_tool_detail(conn, row)


@router.get("/tools/{tool_id}/export-docx")
async def export_tool_docx(
    tool_id: int,
    variant: Literal["paper", "answers", "combined"] = Query(default="paper"),
    fill_all: bool = Query(default=False),
):
    """导出可打印的 A4 Word (.docx) 试卷 / 答案解析 / 合订版，并留档到 D 盘 data/exports/。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该学习工具")

        if variant!="paper" and conn.execute(
            "SELECT 1 FROM paper_versions WHERE tool_id=? AND kind='exam' AND state!='submitted'", (tool_id,)
        ).fetchone():
            raise HTTPException(409, "请在交卷后下载模考答案")
        # 若勾选自动补齐，最多连续补齐 2 批（20 题）未加载槽位，避免百题卷一次爆 Token
        if fill_all:
            for _ in range(2):
                unloaded = conn.execute(
                    "SELECT global_index FROM studio_items WHERE tool_id = ? AND loaded = 0 ORDER BY global_index ASC LIMIT 1",
                    (tool_id,),
                ).fetchone()
                if not unloaded:
                    break
                await load_studio_batch(conn, tool_id, int(unloaded["global_index"]))

        detail = serialize_tool_detail(conn, row)

    if any(not item["loaded"] for item in detail["items"]):
        raise HTTPException(409, "仍有未加载题目，请补齐后再导出")
    docx_bytes, filename = build_exam_docx_bytes(detail, variant=variant)
    # 同步在 D 盘导出目录留档
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (EXPORTS_DIR / filename).write_bytes(docx_bytes)

    encoded_name = quote(filename)
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f"attachment; filename=\"exam.docx\"; filename*=UTF-8''{encoded_name}"
        },
    )


@router.get("/tools/{tool_id}/export-pack")
def export_studio_exam_pack(tool_id: int):
    """导出可分享的 .spexam.json 离线题库包。"""
    with db_session() as conn:
        try:
            if conn.execute("SELECT 1 FROM paper_versions WHERE tool_id=? AND kind='exam' AND state!='submitted'",(tool_id,)).fetchone():
                raise HTTPException(409, "试卷包包含答案，请在交卷后导出")
            pack = export_tool_exam_pack(conn, tool_id)
            if any(not i["loaded"] for i in pack["items"]):
                raise HTTPException(409, "试卷尚有空题，无法导出")
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    raw_json = json.dumps(pack, ensure_ascii=False, indent=2).encode("utf-8")
    safe_name = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", pack["title"]).strip(" ._")[:30] or "exam_pack"
    encoded_name = quote(f"{safe_name}.spexam.json")
    return Response(
        content=raw_json,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename=\"exam_pack.spexam.json\"; filename*=UTF-8''{encoded_name}"
        },
    )


@router.delete("/tools/{tool_id}")
def delete_studio_tool(tool_id: int):
    """删除一个自定义学习工具。"""
    with db_session() as conn:
        _legacy_only(conn, tool_id=tool_id)
        cur = conn.execute("DELETE FROM studio_tools WHERE id = ?", (tool_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该学习工具")
    return {"ok": True}


@router.put("/tools/{tool_id}/recipe")
async def update_tool_recipe(tool_id: int, body: UpdateRecipeBody):
    """更新大题题量与题型配方（校验每大题 1–100、总题量 1–200）。"""
    with db_session() as conn:
        _legacy_only(conn, tool_id=tool_id)
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该学习工具")

        sections_payload: list[dict[str, Any]]
        if body.quick_text.strip():
            parsed = parse_sections_from_text(body.quick_text)
            if not parsed["sections"]:
                raise HTTPException(status_code=400, detail="未识别到有效题量，请写如：5道选择，2道代码题")
            sections_payload = parsed["sections"]
            if parsed["timerSeconds"] > 0:
                features = json.loads(row["features_json"] or "{}")
                features["timerSeconds"] = parsed["timerSeconds"]
                conn.execute(
                    "UPDATE studio_tools SET features_json = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(features, ensure_ascii=False), now_iso(), tool_id),
                )
        else:
            sections_payload = [s.model_dump() for s in body.sections]

        if not sections_payload:
            raise HTTPException(status_code=400, detail="至少保留 1 个大题")

        total_q = sum(int(s["count"]) for s in sections_payload)
        if total_q < 1 or total_q > 200:
            raise HTTPException(status_code=400, detail="整卷总题量须控制在 1–200 题之间")

        await rebuild_tool_items_from_sections(conn, tool_id, sections_payload)
        updated = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        return serialize_tool_detail(conn, updated)


@router.put("/tools/{tool_id}/features")
def update_tool_features(tool_id: int, body: UpdateFeaturesBody):
    """切换计时时长、考试模式、及格线或积木开关（纯本地配置更新，0 Token）。"""
    with db_session() as conn:
        _legacy_only(conn, tool_id=tool_id)
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该学习工具")
        features = json.loads(row["features_json"] or "{}")
        sections = json.loads(row["sections_json"] or "[]")

        # 逐项按需更新考场规则与界面积木字段
        patch_data = body.model_dump(exclude_none=True)
        features.update(patch_data)

        subtitle = compute_subtitle(sections, features)
        conn.execute(
            "UPDATE studio_tools SET features_json = ?, subtitle = ?, updated_at = ? WHERE id = ?",
            (json.dumps(features, ensure_ascii=False), subtitle, now_iso(), tool_id),
        )
        updated = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        return serialize_tool_summary(updated)


@router.post("/tools/{tool_id}/mutate")
def mutate_tool_features(tool_id: int, body: MutateBody):
    """一句话调整当前工具的积木开关、考试模式与时长（保留全部做题进度）。"""
    cmd = body.instruction.strip()
    with db_session() as conn:
        _legacy_only(conn, tool_id=tool_id)
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该学习工具")
        features = json.loads(row["features_json"] or "{}")
        sections = json.loads(row["sections_json"] or "[]")

        if re.search(r"去掉.*计时|不要.*倒计时|关.*计时", cmd):
            features["timerSeconds"] = 0
        else:
            mm = re.search(r"(\d+)\s*分钟", cmd)
            if re.search(r"倒计时|计时|限时", cmd) or mm:
                mins = max(1, min(300, int(mm.group(1)))) if mm else 10
                features["timerSeconds"] = mins * 60

        if re.search(r"刷题|练习模式|即时判分", cmd):
            features["examMode"] = "practice"
        elif re.search(r"模拟考|模考|交卷模式", cmd):
            features["examMode"] = "exam"

        if re.search(r"自动跳|自动下一题", cmd):
            features["autoNext"] = not bool(re.search(r"取消|关闭|不要", cmd))
        if re.search(r"严格听力|限播", cmd):
            features["strictListening"] = not bool(re.search(r"取消|关闭|不要", cmd))

        pm = re.search(r"(\d+)\s*分\s*(?:及格|过线|合格)", cmd)
        if pm:
            features["passScore"] = max(1, min(1000, int(pm.group(1))))
        if re.search(r"710\s*分制?", cmd):
            features["scoreScale"] = 710

        if re.search(r"朗读|发音|听", cmd):
            features["tts"] = True
        if re.search(r"提示|法条|口诀", cmd):
            features["hint"] = True
        if re.search(r"拍照|手写", cmd):
            features["photoUpload"] = True

        subtitle = compute_subtitle(sections, features)
        conn.execute(
            "UPDATE studio_tools SET features_json = ?, subtitle = ?, updated_at = ? WHERE id = ?",
            (json.dumps(features, ensure_ascii=False), subtitle, now_iso(), tool_id),
        )
        updated = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        return serialize_tool_summary(updated)


@router.post("/tools/{tool_id}/load-batch")
async def load_tool_batch(tool_id: int, body: LoadBatchBody):
    """按需懒加载指定题号所在的 10 题批次。"""
    with db_session() as conn:
        _legacy_only(conn, tool_id=tool_id)
        res = await load_studio_batch(conn, tool_id, body.start_index)
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该学习工具")
        return {"ok": True, **res, "tool": serialize_tool_detail(conn, row)}


@router.post("/tools/{tool_id}/submit-exam")
async def submit_studio_exam(tool_id: int, body: SubmitExamBody):
    """整卷交卷判分：统计总分、710折算分、及格线判定并生成成绩单。"""
    with db_session() as conn:
        _legacy_only(conn, tool_id=tool_id)
        try:
            report = await evaluate_and_submit_exam(
                conn,
                tool_id,
                elapsed_seconds=body.elapsed_seconds,
                grade_subjective=body.grade_subjective,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        return {"ok": True, "report": report, "tool": serialize_tool_detail(conn, row)}


@router.post("/tools/{tool_id}/reset")
def reset_studio_tool(tool_id: int):
    """清空全卷作答状态与成绩单，0 Token 重新开始模拟考。"""
    with db_session() as conn:
        _legacy_only(conn, tool_id=tool_id)
        row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该学习工具")
        ts = now_iso()
        conn.execute(
            "UPDATE studio_items SET user_state_json = '{}', updated_at = ? WHERE tool_id = ?",
            (ts, tool_id),
        )
        conn.execute(
            "UPDATE studio_tools SET exam_state_json = '{}', updated_at = ? WHERE id = ?",
            (ts, tool_id),
        )
        updated = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        return {"ok": True, "tool": serialize_tool_detail(conn, updated)}


def _extract_correct_answer_text(item_row: sqlite3.Row, content: dict[str, Any]) -> str:
    """从题目结构中提取可读的正确答案字符串，供写入错题本。"""
    if not answer_known(item_row["atom_type"], content):
        return "待核对"
    options = content.get("options") or []
    atom = item_row["atom_type"]
    if atom in ("choice", "reading", "listening") and isinstance(options, list) and options:
        c_idx = int(content.get("correct_index") or 0)
        return str(options[c_idx])[:40] if 0 <= c_idx < len(options) else "A"
    if atom == "multi_choice" and isinstance(options, list) and options:
        c_list = content.get("correct_indices") or []
        return "、".join(chr(65 + int(i)) for i in c_list if 0 <= int(i) < len(options)) or "多选"
    if atom == "judge":
        return "正确" if content.get("correct_judge") else "错误"
    if atom == "blank":
        return str(content.get("blank_answer") or "见解析")[:40]
    if atom == "cloze":
        blanks = content.get("blanks") or []
        return " ".join(f"{b.get('index')}-{b.get('correct_key')}" for b in blanks)[:60] or "见解析"
    return "见解析"


@router.post("/tools/{tool_id}/wrongs-to-book")
def batch_send_wrongs_to_book(tool_id: int, attempt_id: int | None = None):
    """把本套试卷中所有错题一键批量收入 ScholarPilot 错题本（自动按题干去重）。"""
    with db_session() as conn:
        tool = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        if not tool:
            raise HTTPException(status_code=404, detail="找不到该学习工具")

        attempt = None
        if attempt_id is not None:
            saved = conn.execute("SELECT snapshot FROM exam_attempts WHERE id=? AND tool_id=? AND report IS NOT NULL",
                                 (attempt_id,tool_id)).fetchone()
            if not saved:
                raise HTTPException(404,"作答记录不存在或未提交")
            attempt = json.loads(saved["snapshot"])

        subject = str(tool["title"] or "综合")[:40]
        rows = conn.execute(
            "SELECT * FROM studio_items WHERE tool_id = ? AND loaded = 1 ORDER BY global_index ASC",
            (tool_id,),
        ).fetchall()

        added_count = 0
        skipped_count = 0
        ts = now_iso()

        for ir in rows:
            state = attempt[str(ir["id"])] if attempt is not None else json.loads(ir["user_state_json"] or "{}")
            if state.get("gradeStatus") != "wrong":
                continue

            content = json.loads(ir["content_json"] or "{}")
            if not answer_known(ir["atom_type"], content) or (tool["tool_key"].startswith(("imp_", "pack_")) and not content.get("answer_status")):
                skipped_count += 1
                continue
            question = str(content.get("prompt") or content.get("passage_title") or ir["section_name"]).strip()
            exists = conn.execute(
                "SELECT 1 FROM wrong_questions WHERE subject = ? AND question = ? LIMIT 1",
                (subject, question),
            ).fetchone()
            if exists:
                skipped_count += 1
                continue

            options = content.get("options") or content.get("word_bank") or []
            correct_ans = _extract_correct_answer_text(ir, content)
            user_answer = ""
            if "selectedIdx" in state and state["selectedIdx"] in range(len(options)):
                user_answer = str(options[state["selectedIdx"]])
            elif state.get("selectedIndices"):
                user_answer = "".join(chr(65+i) for i in state["selectedIndices"] if i in range(len(options)))
            elif "judgePicked" in state:
                user_answer = "正确" if state["judgePicked"] else "错误"
            explanation = str(content.get("answer") or content.get("hint") or "").strip()

            conn.execute(
                """
                INSERT INTO wrong_questions (
                    subject, question, options_json, correct_answer, user_answer, explanation, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'todo', ?)
                """,
                (subject, question, json.dumps(options, ensure_ascii=False), correct_ans, user_answer, explanation, ts),
            )
            added_count += 1

        if added_count > 0:
            sync_weakness_to_knowledge_nodes(conn, subject, delta=-8)

        return {"ok": True, "added_count": added_count, "skipped_count": skipped_count}


@router.post("/items/{item_id}/state")
def save_studio_item_state(item_id: int, body: SaveItemStateBody):
    """保存单题作答与自评状态，并在首次完成时记录到今日学习打卡。"""
    with db_session() as conn:
        _legacy_only(conn, item_id=item_id)
        row = conn.execute("SELECT * FROM studio_items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该题目")
        prev_state = json.loads(row["user_state_json"] or "{}")
        conn.execute(
            "UPDATE studio_items SET user_state_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(body.user_state, ensure_ascii=False), now_iso(), item_id),
        )
        # 首次完成某题判分或闪卡复习时计入今日热力图打卡
        if body.record_activity_kind == "flashcard":
            record_daily_activity(conn, cards_reviewed=1)
        elif body.record_activity_kind == "quiz" and not prev_state.get("gradeStatus"):
            record_daily_activity(conn, quizzes_done=1)
    return {"ok": True}


@router.post("/items/{item_id}/grade-photo")
async def grade_studio_item_photo(item_id: int, body: GradePhotoBody):
    """上传手写草稿照片，调识图大模型批改步骤分。"""
    with db_session() as conn:
        _legacy_only(conn, item_id=item_id)
        row = conn.execute("SELECT * FROM studio_items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该题目")
        try:
            res = await grade_handwritten_photo(conn, row, body.image_base64, body.image_mime)
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        state = json.loads(row["user_state_json"] or "{}")
        state["photoGraded"] = True
        state["photoResult"] = res
        state["gradeStatus"] = "done"
        conn.execute(
            "UPDATE studio_items SET user_state_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(state, ensure_ascii=False), now_iso(), item_id),
        )
    return {"ok": True, "result": res, "user_state": state}


@router.post("/items/{item_id}/grade-text")
async def grade_studio_item_text(item_id: int, body: GradeTextBody):
    """对主观文本题（四级作文/翻译/法考案例等）调大模型按采分点批改。"""
    with db_session() as conn:
        _legacy_only(conn, item_id=item_id)
        row = conn.execute("SELECT * FROM studio_items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该题目")
        try:
            res = await grade_subjective_text_item(conn, row, body.answer_text)
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        max_pts = int(row["points"] or 15)
        score_val = float(res.get("score") or 0)
        state = json.loads(row["user_state_json"] or "{}")
        state["textGradeResult"] = res
        state["earnedPoints"] = score_val
        state["gradeStatus"] = "correct" if score_val >= max_pts * 0.6 else "wrong"
        conn.execute(
            "UPDATE studio_items SET user_state_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(state, ensure_ascii=False), now_iso(), item_id),
        )
    return {"ok": True, "result": res, "user_state": state}


@router.post("/items/{item_id}/to-wrong")
def send_studio_item_to_wrong_book(item_id: int):
    """将万能画布里的错题直接写入 ScholarPilot 错题复盘本，并联动知识地图预警。"""
    with db_session() as conn:
        _legacy_only(conn, item_id=item_id)
        row = conn.execute(
            """
            SELECT i.*, t.title AS tool_title, t.tool_key
            FROM studio_items i
            JOIN studio_tools t ON t.id = i.tool_id
            WHERE i.id = ?
            """,
            (item_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该题目")

        content = json.loads(row["content_json"] or "{}")
        if not answer_known(row["atom_type"], content) or (row["tool_key"].startswith(("imp_", "pack_")) and not content.get("answer_status")):
            raise HTTPException(409, "答案待核对，暂不能加入错题本")
        question = str(content.get("prompt") or content.get("passage_title") or row["section_name"]).strip()
        options = content.get("options") or content.get("word_bank") or []
        correct_ans = _extract_correct_answer_text(row, content)
        explanation = str(content.get("answer") or content.get("hint") or "").strip()
        subject = str(row["tool_title"] or "综合")[:40]

        exists = conn.execute(
            "SELECT 1 FROM wrong_questions WHERE subject = ? AND question = ? LIMIT 1",
            (subject, question),
        ).fetchone()
        if not exists:
            conn.execute(
                """
                INSERT INTO wrong_questions (
                    subject, question, options_json, correct_answer, user_answer, explanation, status, created_at
                ) VALUES (?, ?, ?, ?, '', ?, 'todo', ?)
                """,
                (subject, question, json.dumps(options, ensure_ascii=False), correct_ans, explanation, now_iso()),
            )
            sync_weakness_to_knowledge_nodes(conn, subject, delta=-8)

        state = json.loads(row["user_state_json"] or "{}")
        state["gradeStatus"] = "wrong"
        conn.execute(
            "UPDATE studio_items SET user_state_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(state, ensure_ascii=False), now_iso(), item_id),
        )
    return {"ok": True, "message": "已加入错题本并同步点亮预警"}


@router.get("/syllabi")
def list_syllabi():
    """获取全部动态教材目录树。"""
    with db_session() as conn:
        seed_default_studio_data(conn)
        rows = conn.execute("SELECT * FROM textbook_syllabi ORDER BY id DESC").fetchall()
        return {"syllabi": [serialize_syllabus(r) for r in rows]}


@router.post("/syllabi/from-book")
async def create_syllabus_from_book(body: BookSyllabusBody):
    """路径 A：报书名快速建出完整教材目录树。"""
    with db_session() as conn:
        syl = await generate_syllabus_from_book(conn, body.book_title)
        return {"ok": True, "syllabus": syl}


@router.post("/syllabi/from-file")
async def create_syllabus_from_file(
    book_title: str = Form(""),
    file: UploadFile = File(...),
):
    """路径 C：上传 PDF/DOCX/TXT/MD 考纲或教材目录文档，自动解析为目录树。"""
    if not file.filename:
        raise HTTPException(status_code=400, detail="请选择要上传的考纲或目录文件")
    raw_bytes = await file.read()
    if len(raw_bytes) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="上传文件不能超过 15MB")

    try:
        parsed_doc = extract_text_from_file(file.filename, raw_bytes)
    except DocParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    clean_title = book_title.strip() or Path(file.filename).stem[:80] or "上传教材目录"

    with db_session() as conn:
        if parsed_doc.get("kind") == "image":
            # 扫描版 PDF 或图片，先建档再调视觉识图抽取目录
            ts = now_iso()
            cur = conn.execute(
                "INSERT INTO textbook_syllabi (book_title, chapters_json, style_notes, created_at, updated_at) VALUES (?, '[]', '', ?, ?)",
                (clean_title, ts, ts),
            )
            syl_id = int(cur.lastrowid)
            img = (parsed_doc.get("images") or [{}])[0]
            try:
                syl = await scan_syllabus_photo(
                    conn,
                    syl_id,
                    "catalog",
                    img.get("image_base64", ""),
                    img.get("image_mime", "image/png"),
                )
            except LLMError as exc:
                conn.execute("DELETE FROM textbook_syllabi WHERE id = ?", (syl_id,))
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return {"ok": True, "syllabus": syl}

        syl = await generate_syllabus_from_text(conn, clean_title, str(parsed_doc.get("text") or ""))
        return {"ok": True, "syllabus": syl}


@router.delete("/syllabi/{syllabus_id}")
def delete_syllabus(syllabus_id: int):
    """删除一份不再需要的教材目录树。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM textbook_syllabi WHERE id = ?", (syllabus_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该教材目录")
    return {"ok": True}


@router.post("/syllabi/{syllabus_id}/scan-photo")
async def scan_syllabus_by_photo(syllabus_id: int, body: ScanSyllabusPhotoBody):
    """路径 B：无电子版教材时，拍目录/黑板重点/课后习题自动识别并更新目录树。"""
    with db_session() as conn:
        try:
            syl = await scan_syllabus_photo(
                conn, syllabus_id, body.scan_kind, body.image_base64, body.image_mime
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "syllabus": syl}


@router.put("/syllabi/{syllabus_id}")
def update_syllabus(syllabus_id: int, body: UpdateSyllabusBody):
    """保存目录树章节「必考 / 了解 / 不考」勾选状态（0 Token）。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM textbook_syllabi WHERE id = ?", (syllabus_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该教材目录")
        new_title = body.book_title.strip() if body.book_title else row["book_title"]
        conn.execute(
            "UPDATE textbook_syllabi SET book_title = ?, chapters_json = ?, updated_at = ? WHERE id = ?",
            (new_title, json.dumps(body.chapters, ensure_ascii=False), now_iso(), syllabus_id),
        )
        updated = conn.execute("SELECT * FROM textbook_syllabi WHERE id = ?", (syllabus_id,)).fetchone()
        return {"ok": True, "syllabus": serialize_syllabus(updated)}


@router.post("/syllabi/{syllabus_id}/generate-exam")
async def generate_exam_from_syllabus(syllabus_id: int, body: GenerateExamFromSyllabusBody | None = None):
    """仅抽取用户选定的「必考」（以及可选「了解」）小节范围喂给大模型，生成专属不超纲模拟卷工具。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM textbook_syllabi WHERE id = ?", (syllabus_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该教材目录")

        include_know = bool(body.include_know) if body else False
        chapters = json.loads(row["chapters_json"] or "[]")
        must_titles: list[str] = []
        know_titles: list[str] = []
        for ch in chapters:
            ch_name = str(ch.get("name") or "").strip()
            for sec in ch.get("sections") or []:
                st = sec.get("status")
                sec_title = str(sec.get("title") or "").strip()
                if not sec_title:
                    continue
                if st == "must":
                    must_titles.append(f"[{ch_name}] {sec_title}" if ch_name else sec_title)
                elif st == "know" and include_know:
                    know_titles.append(f"[{ch_name}] {sec_title}" if ch_name else sec_title)

        if not must_titles and not know_titles:
            raise HTTPException(status_code=400, detail="请至少勾选 1 个「必考」小节再来出卷")

        style_notes = (row["style_notes"] or "").strip()
        parts = [f"教材：{row['book_title']}"]
        if must_titles:
            parts.append(f"必考核心范围（占主权重）：{'；'.join(must_titles)}")
        if know_titles:
            parts.append(f"了解抽考范围（适量基础题）：{'；'.join(know_titles)}")
        if style_notes:
            parts.append(f"题风：{style_notes}")
        diet_context = "\n".join(parts)[:1500]

        sections = (
            [s.model_dump() for s in body.sections]
            if (body and body.sections)
            else [
                {"id": f"syl_{secrets.token_hex(2)}_1", "name": "一、范围单选", "atomType": "choice", "count": 5, "pointsEach": 6},
                {"id": f"syl_{secrets.token_hex(2)}_2", "name": "二、范围填空", "atomType": "blank", "count": 4, "pointsEach": 10},
                {"id": f"syl_{secrets.token_hex(2)}_3", "name": "三、综合大题", "atomType": "essay", "count": 2, "pointsEach": 15},
            ]
        )
        for s in sections:
            if not s.get("id"):
                s["id"] = f"syl_{secrets.token_hex(3)}"

        timer_mins = body.timer_minutes if body else 90
        exam_mode = body.exam_mode if body else "exam"
        pass_score = body.pass_score if body else 60
        features = {
            "timerSeconds": timer_mins * 60,
            "tts": False,
            "hint": True,
            "photoUpload": True,
            "sympyVerified": True,
            "examMode": exam_mode,
            "passScore": pass_score,
            "autoNext": False,
            "strictListening": False,
            "scoreScale": 0,
        }
        scope_count = len(must_titles) + len(know_titles)
        title = f"{row['book_title'][:10]}·选定{scope_count}节模拟"
        subtitle = compute_subtitle(sections, features)
        ts = now_iso()

        specs = _build_batch_specs(sections, title, BATCH_SIZE)
        batch_contents = await generate_batch_items_with_llm(conn, title, specs, diet_context)
        cur = conn.execute(
            """
            INSERT INTO studio_tools (
                tool_key, nav_label, title, subtitle, features_json,
                sections_json, syllabus_context, exam_state_json, is_preset, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, '{}', 0, ?, ?)
            """,
            (
                f"syl_{secrets.token_hex(4)}",
                f"📘 {row['book_title'][:8]}",
                title,
                subtitle,
                json.dumps(features, ensure_ascii=False),
                json.dumps(sections, ensure_ascii=False),
                diet_context,
                ts,
                ts,
            ),
        )
        tool_id = int(cur.lastrowid)
        _insert_materialized_items(conn, tool_id, sections, batch_contents, BATCH_SIZE)
        tool_row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
        return {"ok": True, "tool": serialize_tool_detail(conn, tool_row)}
