"""
ScholarPilot 专业 A4 打印排版 Word (.docx) 模拟卷与答案生成器
核心能力：
1. 生成学生打印考卷版（paper）：标准考场抬头、分大题编号、阅读共用材料不重复、作文/大题自动预留手写横线；
2. 生成标准答案与解析版（answers）：顶部 5 列「客观题答案速查表」+ 逐题采分点/解析 + 听力原文；
3. 生成合订版（combined）：试卷 + 分页符 + 答案解析，一份文件直接打印；
4. 所有导出的 .docx 均保存在 D 盘 data/exports/ 目录下，绝不占用 C 盘。
"""

from datetime import datetime
from io import BytesIO
import re
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from app.config import EXPORTS_DIR

# 内置交通标志代码的可读文字说明（用于打印版 Word 图示提示）
SIGN_CODE_LABELS: dict[str, str] = {
    "no_entry": "禁止驶入（红底白横杠）",
    "no_left_turn": "禁止左转弯（红圈斜杠左箭头）",
    "speed_limit_60": "最高限速 60 km/h（红圈白底黑字 60）",
    "yield": "减速让行（红边白底倒三角「让」）",
    "stop": "停车让行（红底白字八角形「停」）",
    "school_zone": "注意儿童（黄底黑边三角两人奔跑）",
    "sharp_turn": "急转弯/连续弯路（黄底黑边三角弯道箭头）",
    "no_overtaking": "禁止超车（红圈斜杠双车）",
    "roundabout": "环岛行驶（蓝底白箭头环绕）",
    "crosswalk": "人行横道（蓝底白三角行人）",
}


def _safe_filename_stem(title: str) -> str:
    """将试卷标题清洗为安全的 Windows 文件名。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (title or "模拟卷").strip()).strip(" ._")
    return cleaned[:40] or "模拟卷"


def _set_run_font(run, size_pt: float = 10.5, bold: bool = False, color: RGBColor | None = None) -> None:
    """统一设置中英混排字体（微软雅黑），确保 Word 与 WPS 打开排版整齐不乱码。"""
    run.font.name = "Microsoft YaHei"
    run.font.size = Pt(size_pt)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:eastAsia"), "微软雅黑")


def _shade_paragraph(paragraph, fill_hex: str = "F1F5F9") -> None:
    """给段落添加浅灰底纹，用于突出阅读材料或考纲范围框。"""
    ppr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    ppr.append(shd)


def _add_styled_p(
    doc: Document,
    text: str = "",
    size_pt: float = 10.5,
    bold: bool = False,
    color: RGBColor | None = None,
    align: WD_ALIGN_PARAGRAPH | None = None,
    space_before: float = 0,
    space_after: float = 4,
    left_indent_cm: float = 0,
    shade_hex: str | None = None,
):
    """创建并格式化一个段落。"""
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    pf = p.paragraph_format
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    pf.line_spacing = 1.25
    if left_indent_cm > 0:
        pf.left_indent = Cm(left_indent_cm)
    if shade_hex:
        _shade_paragraph(p, shade_hex)
    if text:
        run = p.add_run(text)
        _set_run_font(run, size_pt=size_pt, bold=bold, color=color)
    return p


def _configure_a4_document() -> Document:
    """初始化标准 A4 页面（上下左右 2cm 边距）的 Word 文档对象。"""
    doc = Document()
    for sec in doc.sections:
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.top_margin = Cm(2.0)
        sec.bottom_margin = Cm(2.0)
        sec.left_margin = Cm(2.0)
        sec.right_margin = Cm(2.0)
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal.font.size = Pt(10.5)
    return doc


def _extract_short_answer(item: dict[str, Any]) -> str:
    """提取客观题简短标准答案，用于速查表和逐题答案头部。"""
    atom = item.get("atom_type")
    c = item.get("content") or {}
    from app.answer_rules import answer_known
    if not answer_known(atom, c):
        return "待核对"
    if atom in ("choice", "reading", "listening"):
        idx = int(c.get("correct_index") or 0)
        return chr(65 + idx) if 0 <= idx < 26 else "A"
    if atom == "multi_choice":
        inds = c.get("correct_indices") or []
        return "".join(chr(65 + int(i)) for i in inds if 0 <= int(i) < 26) or "多选"
    if atom == "judge":
        return "✓ 正确" if c.get("correct_judge") else "✕ 错误"
    if atom == "blank":
        return str(c.get("blank_answer") or "见解析")
    if atom == "cloze":
        blanks = c.get("blanks") or []
        return " ".join(f"{b.get('index')}-{b.get('correct_key')}" for b in blanks) or "见解析"
    return "见下文解析"


def _append_paper_body(doc: Document, tool_detail: dict[str, Any]) -> None:
    """向 Word 文档追加「学生打印考卷版」正文。"""
    title = str(tool_detail.get("title") or "模拟试卷")
    subtitle = str(tool_detail.get("subtitle") or "")
    syl_ctx = str(tool_detail.get("syllabus_context") or "").strip()
    sections = tool_detail.get("sections") or []
    items = tool_detail.get("items") or []

    # 1. 居中的标准试卷主副标题
    _add_styled_p(
        doc,
        title,
        size_pt=16,
        bold=True,
        color=RGBColor(0x0F, 0x17, 0x2A),
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=2,
    )
    if subtitle:
        _add_styled_p(
            doc,
            subtitle,
            size_pt=10,
            color=RGBColor(0x47, 0x55, 0x69),
            align=WD_ALIGN_PARAGRAPH.CENTER,
            space_after=8,
        )

    # 2. 考场信息栏表格（姓名/学号/用时/得分）
    header_tbl = doc.add_table(rows=1, cols=4)
    header_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    header_tbl.style = "Table Grid"
    headers = ["姓名：____________", "班级/学号：_________", "实际用时：______ 分", "得分：________"]
    for idx, label in enumerate(headers):
        cell = header_tbl.cell(0, idx)
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(2)
        run = p.add_run(label)
        _set_run_font(run, size_pt=9.5, color=RGBColor(0x33, 0x41, 0x55))

    if syl_ctx:
        _add_styled_p(
            doc,
            f"【命题依据与考查范围】{syl_ctx[:300]}",
            size_pt=9,
            color=RGBColor(0x47, 0x55, 0x69),
            space_before=6,
            space_after=6,
            shade_hex="F8FAFC",
        )

    # 按 section_id 分组组织题目
    items_by_sec: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        items_by_sec.setdefault(str(it.get("section_id") or ""), []).append(it)

    printed_reading_groups: set[str] = set()
    printed_listening_groups: set[str] = set()

    for sec in sections:
        sec_id = str(sec.get("id") or "")
        sec_items = items_by_sec.get(sec_id, [])
        cnt = int(sec.get("count") or len(sec_items) or 0)
        pts = int(sec.get("pointsEach") or 0)
        sec_header = f"{sec.get('name', '部分')}（共 {cnt} 题，每题 {pts} 分，小计 {cnt * pts} 分）"
        _add_styled_p(
            doc,
            sec_header,
            size_pt=12,
            bold=True,
            color=RGBColor(0x1E, 0x29, 0x3B),
            space_before=10,
            space_after=4,
        )

        for it in sec_items:
            q_num = int(it.get("global_index", 0)) + 1
            atom = str(it.get("atom_type") or "choice")
            loaded = bool(it.get("loaded"))
            c = it.get("content") or {}

            if not loaded:
                _add_styled_p(
                    doc,
                    f"{q_num}. （本题尚未在线加载内容；如需完整打印，请在导出时勾选「自动补齐未加载题」）",
                    size_pt=9.5,
                    color=RGBColor(0x94, 0xA3, 0xB8),
                    space_after=4,
                )
                continue

            # 同篇阅读材料仅印一次
            if atom == "reading":
                gid = str(c.get("group_id") or f"r_{q_num}")
                if gid not in printed_reading_groups:
                    printed_reading_groups.add(gid)
                    p_title = str(c.get("passage_title") or "阅读材料")
                    passage = str(c.get("passage") or "")
                    _add_styled_p(
                        doc,
                        f"【{p_title}】\n{passage}",
                        size_pt=10,
                        color=RGBColor(0x1E, 0x29, 0x3B),
                        space_before=4,
                        space_after=6,
                        shade_hex="F1F5F9",
                    )

            # 听力提示（不提前泄露原文）
            if atom == "listening":
                gid = str(c.get("group_id") or f"l_{q_num}")
                if gid not in printed_listening_groups:
                    printed_listening_groups.add(gid)
                    a_title = str(c.get("audio_title") or "听力录音")
                    _add_styled_p(
                        doc,
                        f"🎧 [{a_title}]（请在画布播放听力音频作答，听力原文附于答案册）",
                        size_pt=9.5,
                        bold=True,
                        color=RGBColor(0x43, 0x38, 0xCA),
                        space_before=3,
                        space_after=4,
                    )

            # 选词填空：打印短文与 4 列词库表
            if atom == "cloze":
                p_title = str(c.get("passage_title") or "选词填空")
                passage = str(c.get("passage") or "")
                word_bank = c.get("word_bank") or []
                _add_styled_p(
                    doc,
                    f"{q_num}. 【{p_title}】\n{passage}",
                    size_pt=10.5,
                    space_after=4,
                )
                if word_bank:
                    cols = 4
                    rows = (len(word_bank) + cols - 1) // cols
                    tbl = doc.add_table(rows=rows, cols=cols)
                    tbl.style = "Table Grid"
                    for wi, word in enumerate(word_bank):
                        cell = tbl.cell(wi // cols, wi % cols)
                        cp = cell.paragraphs[0]
                        cp.paragraph_format.space_before = Pt(2)
                        cp.paragraph_format.space_after = Pt(2)
                        _set_run_font(cp.add_run(str(word)), size_pt=9.5)
                    _add_styled_p(doc, "", space_after=4)
                continue

            # 交通标志/图示提示
            sign_code = str(c.get("sign_code") or "").strip()
            vis_cap = str(c.get("visual_caption") or "").strip()
            if sign_code or vis_cap:
                sign_label = SIGN_CODE_LABELS.get(sign_code, vis_cap or sign_code)
                _add_styled_p(
                    doc,
                    f"    [图示：{sign_label}]",
                    size_pt=9.5,
                    bold=True,
                    color=RGBColor(0xB4, 0x53, 0x09),
                    space_after=2,
                )

            prompt = str(c.get("prompt") or "")
            if atom == "judge":
                _add_styled_p(doc, f"{q_num}. （      ）{prompt}", size_pt=10.5, space_after=4)
            else:
                _add_styled_p(doc, f"{q_num}. {prompt}", size_pt=10.5, space_after=3)

            if c.get("figure"):
                from app.study_bank import check_figure
                doc.add_picture(BytesIO(check_figure(c["figure"])),width=Cm(10))
            if c.get("math"):
                _add_styled_p(
                    doc,
                    f"    {c['math']}",
                    size_pt=10,
                    color=RGBColor(0x33, 0x41, 0x55),
                    space_after=3,
                )

            # 选择题 / 多选题 / 阅读 / 听力列出选项
            if atom in ("choice", "multi_choice", "reading", "listening"):
                opts = c.get("options") or []
                for opt in opts:
                    _add_styled_p(doc, str(opt), size_pt=10, left_indent_cm=0.6, space_after=2)

            # 主观大题 / 写作 / 代码预留手写答题横线
            if atom in ("essay", "code"):
                wt = c.get("word_target")
                if isinstance(wt, dict) and wt.get("min"):
                    unit_lbl = "words" if wt.get("unit") == "words" else "字"
                    _add_styled_p(
                        doc,
                        f"    （建议作答篇幅：{wt['min']}–{wt.get('max', '')} {unit_lbl}）",
                        size_pt=9,
                        color=RGBColor(0x64, 0x74, 0x8B),
                        space_after=2,
                    )
                if atom == "code" and c.get("starter_code"):
                    _add_styled_p(
                        doc,
                        str(c["starter_code"]),
                        size_pt=9,
                        left_indent_cm=0.6,
                        space_after=4,
                        shade_hex="F8FAFC",
                    )
                line_count = 8 if atom == "essay" else 5
                for _ in range(line_count):
                    _add_styled_p(
                        doc,
                        "_" * 76,
                        size_pt=9.5,
                        color=RGBColor(0xCB, 0xD5, 0xE1),
                        left_indent_cm=0.4,
                        space_after=4,
                    )


def _append_answers_body(doc: Document, tool_detail: dict[str, Any]) -> None:
    """向 Word 文档追加「标准答案与逐题解析版」正文。"""
    title = str(tool_detail.get("title") or "模拟试卷")
    items = [it for it in (tool_detail.get("items") or []) if it.get("loaded")]

    _add_styled_p(
        doc,
        f"《{title}》参考答案与逐题解析",
        size_pt=15,
        bold=True,
        color=RGBColor(0x0F, 0x17, 0x2A),
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=8,
    )

    # 1. 客观题 5 列标准答案速查表
    obj_items = [
        it
        for it in items
        if it.get("atom_type") in ("choice", "multi_choice", "judge", "blank", "reading", "listening", "cloze")
    ]
    if obj_items:
        _add_styled_p(doc, "一、客观题标准答案速查表", size_pt=11.5, bold=True, space_after=4)
        cols = 5
        rows = (len(obj_items) + cols - 1) // cols
        tbl = doc.add_table(rows=rows, cols=cols)
        tbl.style = "Table Grid"
        for idx, it in enumerate(obj_items):
            q_num = int(it.get("global_index", 0)) + 1
            ans_short = _extract_short_answer(it)
            cell = tbl.cell(idx // cols, idx % cols)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            _set_run_font(p.add_run(f"{q_num}. {ans_short}"), size_pt=9.5)

    # 2. 逐题详尽解析 + 采分点 + 听力原文
    _add_styled_p(doc, "二、逐题详细解析与采分点", size_pt=11.5, bold=True, space_before=10, space_after=4)
    printed_scripts: set[str] = set()

    for it in items:
        q_num = int(it.get("global_index", 0)) + 1
        atom = str(it.get("atom_type") or "choice")
        c = it.get("content") or {}

        if atom == "listening" and c.get("audio_script"):
            gid = str(c.get("group_id") or f"l_{q_num}")
            if gid not in printed_scripts:
                printed_scripts.add(gid)
                _add_styled_p(
                    doc,
                    f"🎧 【听力原文 · {c.get('audio_title', '')}】\n{c['audio_script']}",
                    size_pt=9.5,
                    color=RGBColor(0x33, 0x41, 0x55),
                    space_before=4,
                    space_after=4,
                    shade_hex="F1F5F9",
                )

        short_ans = _extract_short_answer(it)
        _add_styled_p(
            doc,
            f"{q_num}. 【参考答案】{short_ans}",
            size_pt=10.5,
            bold=True,
            color=RGBColor(0x04, 0x78, 0x57),
            space_before=4,
            space_after=2,
        )

        if short_ans == "待核对":
            continue
        if atom == "cloze" and c.get("blanks"):
            for b in c["blanks"]:
                _add_styled_p(
                    doc,
                    f"    [{b.get('index')}] {b.get('correct_key')}：{b.get('explanation', '')}",
                    size_pt=9.5,
                    space_after=1.5,
                )

        if c.get("rubric"):
            rubric_str = "；".join(str(r) for r in (c.get("rubric") or []))
            _add_styled_p(doc, f"    【采分点】{rubric_str}", size_pt=9.5, color=RGBColor(0x47, 0x55, 0x69), space_after=2)

        ans_text = str(c.get("answer") or c.get("hint") or "").strip()
        if ans_text:
            _add_styled_p(doc, f"    【解析】{ans_text}", size_pt=9.5, color=RGBColor(0x33, 0x41, 0x55), space_after=4)


def build_exam_docx_bytes(tool_detail: dict[str, Any], variant: str = "paper") -> tuple[bytes, str]:
    """
    将学习工具详情渲染为可直接打印的 Word (.docx) 字节流：
    - variant='paper'：学生打印考卷版；
    - variant='answers'：标准答案与解析版；
    - variant='combined'：试卷 + 分页符 + 答案合订版。
    """
    doc = _configure_a4_document()
    stem = _safe_filename_stem(str(tool_detail.get("title") or "模拟卷"))

    if variant == "answers":
        _append_answers_body(doc, tool_detail)
        suffix = "标准答案与解析"
    elif variant == "combined":
        _append_paper_body(doc, tool_detail)
        doc.add_page_break()
        _append_answers_body(doc, tool_detail)
        suffix = "试卷与答案合订版"
    else:
        _append_paper_body(doc, tool_detail)
        suffix = "模拟试卷"

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue(), f"{stem}_{suffix}.docx"


def save_exam_docx_pair(tool_detail: dict[str, Any]) -> dict[str, str]:
    """
    同时在 D 盘 data/exports/ 目录下生成学生考卷版与答案解析版两个 .docx 文件，
    供 AI 助手出卷或存档备份使用。
    """
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    stem = _safe_filename_stem(str(tool_detail.get("title") or "模拟卷"))

    paper_bytes, _ = build_exam_docx_bytes(tool_detail, variant="paper")
    ans_bytes, _ = build_exam_docx_bytes(tool_detail, variant="answers")

    paper_name = f"{stem}_{ts_tag}_试卷.docx"
    ans_name = f"{stem}_{ts_tag}_答案解析.docx"
    paper_path = EXPORTS_DIR / paper_name
    ans_path = EXPORTS_DIR / ans_name

    paper_path.write_bytes(paper_bytes)
    ans_path.write_bytes(ans_bytes)

    return {
        "paper_filename": paper_name,
        "answers_filename": ans_name,
        "paper_path": str(paper_path),
        "answers_path": str(ans_path),
    }
