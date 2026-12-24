"""Independent local question bank, scoped to this installation's single profile."""

import base64
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

from app.answer_rules import answer_known, extract_questions
from app.database import now_iso


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def digest(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()


def migrate(db):
    # Execute separately so the migration participates in the caller's transaction.
    statements = [
        """CREATE TABLE study_goals(
            id INTEGER PRIMARY KEY, space_id INTEGER NOT NULL, syllabus_id INTEGER, node_id INTEGER,
            chapter TEXT NOT NULL, enabled INTEGER DEFAULT 0, spec TEXT NOT NULL,
            revision INTEGER DEFAULT 1, updated_at TEXT NOT NULL,
            UNIQUE(space_id,chapter))""",
        """CREATE TABLE question_sources(
            id INTEGER PRIMARY KEY, goal_id INTEGER NOT NULL REFERENCES study_goals(id),
            filename TEXT, fingerprint TEXT, report TEXT, created_at TEXT, UNIQUE(goal_id,fingerprint))""",
        """CREATE TABLE questions(
            id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, payload TEXT NOT NULL,
            revision INTEGER DEFAULT 1, updated_at TEXT NOT NULL)""",
        """CREATE TABLE question_topics(
            goal_id INTEGER NOT NULL REFERENCES study_goals(id), question_id INTEGER NOT NULL REFERENCES questions(id),
            source_id INTEGER NOT NULL REFERENCES question_sources(id), position INTEGER, original TEXT NOT NULL,
            PRIMARY KEY(source_id,position))""",
        "CREATE INDEX idx_topics ON question_topics(goal_id,question_id)",
        """CREATE TABLE preparation_jobs(
            id INTEGER PRIMARY KEY, goal_id INTEGER NOT NULL REFERENCES study_goals(id),
            revision INTEGER, kind TEXT, cycle INTEGER, state TEXT, progress INTEGER DEFAULT 0,
            lease REAL DEFAULT 0, retries INTEGER DEFAULT 0, message TEXT DEFAULT '', updated_at TEXT,
            UNIQUE(goal_id,revision,kind,cycle))""",
        """CREATE TABLE paper_versions(
            tool_id INTEGER PRIMARY KEY REFERENCES studio_tools(id), job_id INTEGER UNIQUE REFERENCES preparation_jobs(id),
            goal_id INTEGER, kind TEXT, revision INTEGER, state TEXT, created_at TEXT)""",
        """CREATE TABLE exam_attempts(
            id INTEGER PRIMARY KEY AUTOINCREMENT, tool_id INTEGER REFERENCES paper_versions(tool_id),
            version INTEGER DEFAULT 0, started_at TEXT, report TEXT, snapshot TEXT, updated_at TEXT)""",
        "CREATE UNIQUE INDEX active_attempt ON exam_attempts(tool_id) WHERE report IS NULL",
        """CREATE TABLE answer_operations(
            attempt_id INTEGER REFERENCES exam_attempts(id), op_id TEXT, payload TEXT,
            PRIMARY KEY(attempt_id,op_id))""",
    ]
    for sql in statements:
        db.execute(sql)


def check_figure(value):
    """Only accept small local PNG/JPEG data URLs. Never dereference remote resources."""
    from docx.image.image import Image

    if not isinstance(value, str) or not value.startswith(
        ("data:image/png;base64,", "data:image/jpeg;base64,")
    ):
        raise ValueError("请提供本地 PNG 或 JPEG 题图")
    raw = base64.b64decode(value.split(",", 1)[1], validate=True)
    if len(raw) > 600_000:
        raise ValueError("单张题图请控制在 600 KB 以内")
    try:
        image = Image.from_blob(raw)
        if (
            image.content_type not in ("image/png", "image/jpeg")
            or image.px_width * image.px_height > 12_000_000
        ):
            raise ValueError()
    except Exception as exc:
        raise ValueError("题图无法读取，请检查格式和尺寸") from exc
    return raw


def parse_pack(raw):
    pack = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(pack, dict) or pack.get("schema") != "scholarpilot_exam_pack_v1":
        raise ValueError("不支持此试卷包版本")
    items, issues = [], []
    for i, entry in enumerate(pack.get("items", []), 1):
        atom = entry.get("atom_type")
        c = entry.get("content")
        if not entry.get("loaded") or not isinstance(c, dict) or not c.get("prompt"):
            issues.append(f"第 {i} 题尚无完整题干")
            continue
        if c.get("figure"):
            check_figure(c["figure"])
        if (
            not isinstance(c.get("prompt"), str)
            or not isinstance(c.get("options", []), list)
            or not all(isinstance(x, str) for x in c.get("options", []))
        ):
            raise ValueError(f"第 {i} 题选项格式无效")
        supported = atom in {"choice", "multi_choice", "judge"}
        valid = (
            supported and c.get("answer_status") == "verified" and answer_known(atom, c)
        )
        c.update(source_line=i, source_number=c.get("source_number", i), origin="pack")
        if not valid:
            c.update(
                answer_status="pending",
                review_reason="历史答案未核验",
                structural_error=not supported,
            )
        elif atom == "judge":
            c["answer"] = "正确" if c["correct_judge"] else "错误"
        else:
            indices = (
                c["correct_indices"] if atom == "multi_choice" else [c["correct_index"]]
            )
            c["answer"] = "".join(chr(65 + i) for i in sorted(indices))
        items.append({"atomType": atom, "content": c})
    return items, issues


def parse_material(filename, raw, text, keys=""):
    """Parse text in a worker thread. No external model or temporary file is involved."""
    suffix = Path(filename).suffix.lower()
    pages = 0
    skipped, issues, figures = [], [], set()
    parts = [text]
    if raw and suffix == ".pdf":
        import pymupdf

        with pymupdf.open(stream=raw, filetype="pdf") as doc:
            pages = len(doc)
            if pages > 200:
                raise ValueError("单份 PDF 最多 200 页，请拆分文件")
            for i, page in enumerate(doc, 1):
                try:
                    body = page.get_text("text", sort=True).strip()
                    if page.get_images():
                        figures.add(i)
                except (RuntimeError, ValueError, TypeError):
                    body = ""
                if not body:
                    skipped.append(i)
                parts.extend([f"[第 {i} 页]", body])
    elif raw and suffix == ".docx":
        from docx import Document
        from docx.table import Table

        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(f.file_size for f in z.infolist()) > 64_000_000:
                raise ValueError("文档展开后过大")
            if any(f.startswith("word/media/") for f in z.namelist()):
                figures.add(0)
        doc = Document(io.BytesIO(raw))
        for block in doc.iter_inner_content():
            if isinstance(block, Table):
                for row in block.rows:
                    parts.append(" ".join(c.text for c in row.cells))
            else:
                parts.append(block.text)
    elif raw and suffix in {".txt", ".md"}:
        parts.append(raw.decode("utf-8-sig"))
    elif raw and suffix != ".json":
        raise ValueError("请使用 UTF-8 文本、文本 PDF、DOCX 或 .spexam.json")
    if skipped:
        issues.append("下列页未读到文字，请补传：" + "、".join(map(str, skipped)))
    if figures:
        issues.append("检测到图片，涉及的题先待核。请参照原件补齐图示信息。")
    if raw and suffix == ".json":
        if text.strip() or keys.strip():
            raise ValueError("请单独导入试卷包")
        items, warnings = parse_pack(raw)
    else:
        if keys.strip():
            parts.extend(["答案汇总", keys])
        full = "\n".join(parts)
        if len(full) > 2_000_000:
            raise ValueError("文本过长，请拆成多份试卷")
        items, warnings = extract_questions(full)
    if len(items) > 2000:
        raise ValueError("单次最多整理 2000 题")
    for idx, item in enumerate(items):
        c = item["content"]
        end = (
            items[idx + 1]["content"].get("source_page")
            if idx + 1 < len(items)
            else pages
        )
        start = c.get("source_page") or 0
        if (
            not c.get("structural_error")
            and not c.get("figure")
            and (
                0 in figures
                or any(start <= p <= (end or start) for p in figures.union(skipped))
                or re.search("如图|见图|下图|图示", c["prompt"])
            )
        ):
            c.update(
                answer_status="pending",
                review_reason="需参照原图或补齐缺页",
                needs_figure=True,
            )
        if c.get("structural_error") or c.get("needs_figure") or c.get("figure"):
            c["source_identity"] = digest([hashlib.sha256(raw).hexdigest(), text, idx])
    return {
        "filename": filename or "粘贴文本",
        "fingerprint": digest([hashlib.sha256(raw).hexdigest(), text, keys]),
        "pages": pages,
        "skipped": skipped,
        "issues": issues + warnings,
        "items": items,
    }


def fingerprint(item):
    c = item["content"]
    # Never erase negatives, symbols, numbers or case. Re-ordered options share a key.
    return digest(
        [
            c["prompt"].strip(),
            sorted(c.get("options") or []),
            c.get("passage", ""),
            c.get("structural_error", False),
            c.get("image", ""),
            c.get("source_identity", ""),
        ]
    )


def answer_text(item):
    c = item["content"]
    if not answer_known(item["atomType"], c):
        return None
    if item["atomType"] == "judge":
        return c["correct_judge"]
    return sorted(
        c["options"][i] for i in c.get("correct_indices", [c.get("correct_index")])
    )


def compare(old, new):
    a, b = answer_text(old), answer_text(new)
    return a is not None and b is not None and a != b


def preview(db, goal_id, material):
    seen = {}
    duplicate = 0
    existing = db.execute(
        "SELECT id FROM question_sources WHERE goal_id=? AND fingerprint=?",
        (goal_id, material["fingerprint"]),
    ).fetchone()
    for item in material["items"]:
        key = fingerprint(item)
        old = db.execute(
            "SELECT payload FROM questions WHERE fingerprint=?", (key,)
        ).fetchone()
        prior = json.loads(old[0]) if old else seen.get(key)
        if prior:
            duplicate += 1
            item["duplicate"] = True
            if compare(prior, item):
                item["conflict"] = True
                if key in seen:
                    seen[key]["conflict"] = True
        seen[key] = item
    pending = sum(
        bool(it.get("conflict") or it["content"]["answer_status"] != "verified")
        for it in material["items"]
    )
    material.update(
        duplicates=duplicate,
        existing=bool(existing),
        pending=pending,
        verified=len(material["items"]) - pending,
    )
    return material


def commit_material(db, goal, material):
    from app.preparation import revise

    gid, ts = goal["id"], now_iso()
    if not material["items"]:
        raise ValueError("没有可导入的题目，请检查材料")
    if material["existing"]:
        return {"added": 0, "duplicates": len(material["items"]), "existing": True}
    report = {k: v for k, v in material.items() if k != "items"}
    src = db.execute(
        "INSERT INTO question_sources(goal_id,filename,fingerprint,report,created_at) VALUES(?,?,?,?,?)",
        (gid, material["filename"], material["fingerprint"], dump(report), ts),
    ).lastrowid
    affected = {gid}
    added = 0
    for n, entry in enumerate(material["items"], 1):
        key = fingerprint(entry)
        original = {"atomType": entry["atomType"], "content": entry["content"]}
        row = db.execute(
            "SELECT * FROM questions WHERE fingerprint=?", (key,)
        ).fetchone()
        if row:
            qid = row["id"]
            prior = json.loads(row["payload"])
            if compare(prior, original):
                prior["content"].update(
                    answer_status="pending", review_reason="多个出处的答案冲突"
                )
                db.execute(
                    "UPDATE questions SET payload=?,revision=revision+1,updated_at=? WHERE id=?",
                    (dump(prior), ts, qid),
                )
                affected.update(
                    r[0]
                    for r in db.execute(
                        "SELECT DISTINCT goal_id FROM question_topics WHERE question_id=?",
                        (qid,),
                    )
                )
        else:
            qid = db.execute(
                "INSERT INTO questions(fingerprint,payload,updated_at) VALUES(?,?,?)",
                (key, dump(original), ts),
            ).lastrowid
            added += 1
        db.execute(
            "INSERT INTO question_topics VALUES(?,?,?,?,?)",
            (gid, qid, src, n, dump(original)),
        )
    for goal_id in affected:
        revise(db, goal_id)
    return {
        "source_id": src,
        "added": added,
        "duplicates": len(material["items"]) - added,
    }


def bank(db, gid):
    rows = db.execute(
        """SELECT q.id,q.payload,q.revision,t.original,s.id AS source_id,s.filename
                         FROM question_topics t JOIN questions q ON q.id=t.question_id
                         JOIN question_sources s ON s.id=t.source_id WHERE t.goal_id=?
                         ORDER BY s.id,t.position""",
        (gid,),
    )
    result = {}
    for r in rows:
        if r["id"] not in result:
            value = json.loads(r["payload"])
            value["content"].update(bank_id=r["id"], revision=r["revision"], sources=[])
            result[r["id"]] = value
        c = json.loads(r["original"])["content"]
        result[r["id"]]["content"]["sources"].append(
            {
                "id": r["source_id"],
                "name": r["filename"],
                "page": c.get("source_page"),
                "number": c.get("source_number"),
                "line": c.get("source_line"),
                "keys": c.get("source_answers", []),
                "options": c.get("options", []),
            }
        )
    return list(result.values())
