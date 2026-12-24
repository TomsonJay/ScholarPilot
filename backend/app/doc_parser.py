"""
ScholarPilot 阶段 2（方案 A）本地文档解析器
支持从 PDF、Word (.docx)、PPT (.pptx)、纯文本 (.txt/.md/.csv) 中提取文字；
对于图片 (.png/.jpg/.webp) 或扫描版 PDF，自动转成 Base64 交给 DeepSeek-V4.1-Flash / Gemini 识图。
"""

import base64
from io import BytesIO
from pathlib import Path
from typing import Any


class DocParseError(Exception):
    """文档解析失败时抛出的友好中文异常。"""


def extract_text_from_file(filename: str, content_bytes: bytes) -> dict[str, Any]:
    """
    根据文件扩展名自动选择解析方式，返回统一结构：
    - 文本类：{"kind": "text", "text": "...", "page_count": N}
    - 图片/扫描件类：{"kind": "image", "images": [{"image_base64": "...", "image_mime": "..."}], "text": "..."}
    """
    ext = Path(filename).suffix.lower()

    # 1. 纯图片文件：直接转 Base64 走多模态识图
    if ext in (".png", ".jpg", ".jpeg", ".webp"):
        mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
        b64 = base64.b64encode(content_bytes).decode("ascii")
        return {
            "kind": "image",
            "images": [{"image_base64": b64, "image_mime": mime}],
            "text": "",
            "page_count": 1,
        }

    # 2. 纯文本 / Markdown / CSV
    if ext in (".txt", ".md", ".csv"):
        text = _decode_text_bytes(content_bytes)
        if not text.strip():
            raise DocParseError("这个文本文件里好像是空的。")
        return {"kind": "text", "text": text, "page_count": 1}

    # 3. PDF 文档（用 PyMuPDF 极速提取，若文字极少则按扫描件渲染前 2 页图片）
    if ext == ".pdf":
        import fitz  # PyMuPDF

        try:
            doc = fitz.open(stream=content_bytes, filetype="pdf")
        except Exception as exc:
            raise DocParseError(f"无法打开该 PDF 文件：{exc}") from exc

        total_pages = len(doc)
        max_pages = min(total_pages, 60)  # 限制最多读取前 60 页，防止超大教材阻塞内存
        chunks: list[str] = []
        for idx in range(max_pages):
            page_txt = doc[idx].get_text("text").strip()
            if page_txt:
                chunks.append(f"[第 {idx + 1} 页]\n{page_txt}")

        merged = "\n\n".join(chunks).strip()
        if len(merged) >= 40:
            doc.close()
            return {"kind": "text", "text": merged, "page_count": total_pages}

        # 如果提取不到文字（大概率是拍照扫描版 PDF），将前 2 页渲染成高清 PNG 走 AI 识图
        images: list[dict[str, str]] = []
        for idx in range(min(total_pages, 2)):
            pix = doc[idx].get_pixmap(dpi=150)
            b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
            images.append({"image_base64": b64, "image_mime": "image/png"})
        doc.close()
        if not images:
            raise DocParseError("该 PDF 既没有文字也没有可读取页面。")
        return {"kind": "image", "images": images, "text": merged, "page_count": total_pages}

    # 4. Word (.docx) 文档（同时读取正文段落与表格单元格）
    if ext == ".docx":
        from docx import Document

        try:
            doc = Document(BytesIO(content_bytes))
        except Exception as exc:
            raise DocParseError(f"无法解析 Word 文档（请确认是 .docx 格式）：{exc}") from exc

        parts: list[str] = []
        for p in doc.paragraphs:
            if p.text.strip():
                parts.append(p.text.strip())
        for table in doc.tables:
            for row in table.rows:
                row_vals = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_vals:
                    parts.append(" | ".join(row_vals))

        merged = "\n".join(parts).strip()
        if not merged:
            raise DocParseError("Word 文档里没有提取到可用文字。")
        return {"kind": "text", "text": merged, "page_count": 1}

    # 5. PPT (.pptx) 课件（逐页提取标题与文本框文字）
    if ext == ".pptx":
        from pptx import Presentation

        try:
            prs = Presentation(BytesIO(content_bytes))
        except Exception as exc:
            raise DocParseError(f"无法解析 PPT 课件（请确认是 .pptx 格式）：{exc}") from exc

        slides_text: list[str] = []
        for idx, slide in enumerate(prs.slides, start=1):
            lines: list[str] = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    txt = shape.text_frame.text.strip()
                    if txt:
                        lines.append(txt)
            if lines:
                slides_text.append(f"[幻灯片 {idx}]\n" + "\n".join(lines))

        merged = "\n\n".join(slides_text).strip()
        if not merged:
            raise DocParseError("PPT 课件里没有提取到文字（如果是纯图片 PPT，建议截图后直接上传图片）。")
        return {"kind": "text", "text": merged, "page_count": len(prs.slides)}

    raise DocParseError(
        f"暂不支持 {ext or '未知'} 格式，目前支持 PDF / DOCX / PPTX / TXT / MD / CSV 以及 PNG/JPG 截图。"
    )


def _decode_text_bytes(raw: bytes) -> str:
    """稳健解码文本字节：优先 UTF-8，自动回退 GBK/GB18030，兼容 Windows 老表格与文本文档。"""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")
