"""
ScholarPilot 万能动态学习画布 2.0：试卷编译器、按批懒加载、蓝图规划与题库包导入导出
"""

import json
import re
import secrets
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
from app.studio.atoms import (
    ATOM_TYPES,
    BATCH_SIZE,
    SIGN_CODES,
    build_fallback_item_content,
    compute_subtitle,
    infer_atom_type,
    parse_sections_from_text,
)

logger = get_logger("studio.compiler")


async def generate_batch_items_with_llm(
    conn: sqlite3.Connection,
    tool_title: str,
    batch_specs: list[dict[str, Any]],
    syllabus_context: str = "",
    existing_prompts: list[str] | None = None,
) -> list[dict[str, Any]]:
    """
    批量向大模型请求生成最多 10 道题（极简切片上下文，绝不整本教材全塞进去）；
    若未配置 API Key 或大模型返回异常，自动降级为本地兜底题目，保证界面 100% 可用。
    """
    if not batch_specs:
        return []

    if not has_active_profile(conn):
        return [
            build_fallback_item_content(
                spec["sectionName"], spec["atomType"], spec["indexInSection"], tool_title
            )
            for spec in batch_specs
        ]

    try:
        profiles = select_candidate_profiles(conn, preferred_role="fast", require_vision=False)
        # 发起外网请求前主动提交事务，释放写锁防止与 Token 记账或并发请求冲突
        conn.commit()
        specs_desc = [
            {
                "idx": idx,
                "section": s["sectionName"],
                "atomType": s["atomType"],
                "indexInSection": s.get("indexInSection", idx),
            }
            for idx, s in enumerate(batch_specs)
        ]
        diet_ctx = f"\n严格限定出题范围（不得超纲）：\n{syllabus_context[:1500]}" if syllabus_context.strip() else ""
        dedup_ctx = ""
        if existing_prompts:
            samples = [p.replace("\n", " ").strip()[:40] for p in existing_prompts if p and p.strip()][:30]
            if samples:
                dedup_ctx = "\n以下为本卷已出题干摘要，新题严禁与它们重复或高度雷同：\n- " + "\n- ".join(samples)

        system_prompt = (
            "你是 ScholarPilot 全真模拟考智能出题编译器。请严格按指定的 10 种 atomType 生成高质量原题。"
            "英语考试（四六级/考研英语等）的题目、听力对话、阅读文章与选项保持地道英文；驾照科目一可标注 sign_code 交通标志。"
            "只输出合法 JSON 数组，不要多余解释。"
        )
        user_prompt = f"""主题：{tool_title}{diet_ctx}{dedup_ctx}

请为下面 {len(specs_desc)} 个槽位逐一生成对应内容，返回长度严格为 {len(specs_desc)} 的 JSON 数组：
{json.dumps(specs_desc, ensure_ascii=False)}

每个元素必须按其 atomType 返回对应字段：
- choice：prompt, options(4个如"A. ..."), correct_index(0-3整数), hint, answer；若涉及交通标志可附 sign_code（只能选：{', '.join(SIGN_CODES)}）与 visual_caption
- multi_choice：prompt, options(4~5个如"A. ..."), correct_indices(升序整数数组如[0,1,3]), hint, answer
- judge：prompt, correct_judge(true或false), hint, answer
- blank：prompt(含括号空位), blank_answer(精确简短答案), hint, answer
- listening：group_id(同段对话共2题可共用如"listen_1"), audio_title, audio_script(含"M: ...\\nW: ..."对话或独白), max_plays(1), prompt, options(4个), correct_index(0-3), hint, answer
- reading：group_id(同篇阅读可共用如"read_1"), passage_title, passage(150~280词完整文章), prompt, options(4个), correct_index(0-3), hint, answer
- cloze：passage_title, passage(含[1][2][3][4][5]空位的短文), word_bank(8个词如"A. word"), blanks([{{"index":1,"correct_key":"A","explanation":"..."}}]), hint, answer
- code：prompt, starter_code(JavaScript 函数 stub，优先命名为 solve), rubric(字符串数组), hint, answer
- essay：prompt, sections(1~3个作答栏标题数组), word_target({{"min":120,"max":180,"unit":"words或chars"}}), rubric(字符串数组), hint, answer
- flashcard：prompt, tts_text, hint, answer"""

        raw = await call_llm_with_fallback(
            profiles,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.35,
            scene="studio_batch",
        )
        parsed = extract_json_from_text(raw)
        if isinstance(parsed, dict) and "items" in parsed:
            parsed = parsed["items"]
        if not isinstance(parsed, list):
            raise LLMError("格式非数组")

        results: list[dict[str, Any]] = []
        for idx, spec in enumerate(batch_specs):
            cand = parsed[idx] if idx < len(parsed) and isinstance(parsed[idx], dict) else None
            if cand and (cand.get("prompt") or cand.get("passage")):
                results.append(cand)
            else:
                results.append(
                    build_fallback_item_content(
                        spec["sectionName"], spec["atomType"], spec["indexInSection"], tool_title
                    )
                )
        return results
    except Exception as exc:
        logger.warning("批量生成题目失败，已回退本地题目：%s", exc)
        return [
            build_fallback_item_content(
                spec["sectionName"], spec["atomType"], spec["indexInSection"], tool_title
            )
            for spec in batch_specs
        ]


def _insert_materialized_items(
    conn: sqlite3.Connection,
    tool_id: int,
    sections: list[dict[str, Any]],
    first_batch_contents: list[dict[str, Any]],
    batch_limit: int = BATCH_SIZE,
) -> None:
    """将 sections[] 展开为所有答题卡槽位写入 studio_items，超出首批的标记 loaded=0。"""
    conn.execute("DELETE FROM studio_items WHERE tool_id = ?", (tool_id,))
    ts = now_iso()
    global_idx = 0
    batch_cursor = 0
    for sec in sections:
        count = max(1, min(100, int(sec.get("count") or 1)))
        points = max(1, min(50, int(sec.get("pointsEach") or 5)))
        presets = sec.get("sampleItems") or []
        for i in range(count):
            if i < len(presets) and isinstance(presets[i], dict):
                loaded = 1
                content = presets[i]
            elif global_idx < batch_limit and batch_cursor < len(first_batch_contents):
                loaded = 1
                content = first_batch_contents[batch_cursor]
                batch_cursor += 1
            else:
                loaded = 0
                content = {}

            conn.execute(
                """
                INSERT INTO studio_items (
                    tool_id, global_index, section_id, section_name, atom_type,
                    points, loaded, content_json, user_state_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?)
                """,
                (
                    tool_id,
                    global_idx,
                    sec["id"],
                    sec["name"],
                    sec["atomType"],
                    points,
                    loaded,
                    json.dumps(content, ensure_ascii=False),
                    ts,
                    ts,
                ),
            )
            global_idx += 1


def _build_batch_specs(sections: list[dict[str, Any]], title: str, limit: int = BATCH_SIZE) -> list[dict[str, Any]]:
    """构造首批需要生成的题目规格清单（跳过已自带 sampleItems 的题槽）。"""
    specs: list[dict[str, Any]] = []
    global_seen = 0
    for sec in sections:
        count = max(1, min(100, int(sec.get("count") or 1)))
        presets = sec.get("sampleItems") or []
        for i in range(count):
            if global_seen >= limit:
                return specs
            global_seen += 1
            if i < len(presets) and isinstance(presets[i], dict):
                continue
            specs.append(
                {
                    "sectionId": sec["id"],
                    "sectionName": sec["name"],
                    "atomType": sec["atomType"],
                    "indexInSection": i,
                    "title": title,
                }
            )
    return specs


async def compile_new_studio_tool(
    conn: sqlite3.Connection,
    prompt_text: str,
    syllabus_context: str = "",
) -> int:
    """根据用户一句话需求现场编译新工具：拆出 sections[] 并只生成首批 10 题。"""
    q = (prompt_text or "").strip()
    colon_match = re.search(r"[:：]", q)
    raw_title = q[: colon_match.start()].strip() if colon_match else q
    parsed = parse_sections_from_text(q)

    sections = parsed["sections"]
    timer_seconds = parsed["timerSeconds"]
    if timer_seconds == 0 and re.search(r"倒计时|限时|模考|考试", q):
        timer_seconds = 2700 if re.search(r"科目一|驾照", q) else 600

    if not sections:
        fallback_atom = infer_atom_type(q)
        sections = [
            {
                "id": f"sec_{secrets.token_hex(3)}_0",
                "name": f"{ATOM_TYPES[fallback_atom]['label']}练习",
                "atomType": fallback_atom,
                "count": 5,
                "pointsEach": 20,
            }
        ]

    short_title = (raw_title[:16] + "…") if len(raw_title) > 16 else (raw_title or "自定义练习")
    is_cet_or_lang = bool(re.search(r"朗读|听写|发音|单词|英语|四级|六级|听力|日语|假名", q, re.IGNORECASE))
    features = {
        "timerSeconds": timer_seconds,
        "tts": is_cet_or_lang,
        "hint": True,
        "photoUpload": bool(re.search(r"拍照|手写|草稿|计算", q)),
        "sympyVerified": bool(re.search(r"高数|数学|微积分|积分|求导", q)),
        "examMode": parsed["examMode"],
        "passScore": parsed["passScore"] or (90 if re.search(r"科目一", q) else (60 if parsed["examMode"] == "exam" else 0)),
        "autoNext": bool(re.search(r"自动跳题|科目一", q)),
        "strictListening": bool(re.search(r"四级|六级|听力", q)),
        "scoreScale": parsed["scoreScale"],
    }
    subtitle = compute_subtitle(sections, features)
    tool_key = f"custom_{secrets.token_hex(4)}"
    ts = now_iso()

    specs = _build_batch_specs(sections, short_title, BATCH_SIZE)
    batch_contents = await generate_batch_items_with_llm(conn, short_title, specs, syllabus_context)

    cur = conn.execute(
        """
        INSERT INTO studio_tools (
            tool_key, nav_label, title, subtitle, features_json,
            sections_json, syllabus_context, exam_state_json, is_preset, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, '{}', 0, ?, ?)
        """,
        (
            tool_key,
            f"✨ {short_title[:10]}",
            short_title,
            subtitle,
            json.dumps(features, ensure_ascii=False),
            json.dumps(sections, ensure_ascii=False),
            syllabus_context[:1500],
            ts,
            ts,
        ),
    )
    tool_id = int(cur.lastrowid)
    _insert_materialized_items(conn, tool_id, sections, batch_contents, BATCH_SIZE)
    return tool_id


async def compile_studio_tool_from_template(
    conn: sqlite3.Connection,
    template_key: str,
    custom_title: str = "",
    custom_sections: list[dict[str, Any]] | None = None,
    timer_minutes: int | None = None,
    exam_mode: str | None = None,
) -> int:
    """从内置蓝图模板一键创建新模拟考或刷题工具，并生成首批题目。"""
    from app.studio.presets import STUDIO_BLUEPRINT_TEMPLATES

    tpl = next((t for t in STUDIO_BLUEPRINT_TEMPLATES if t["key"] == template_key), None)
    if not tpl:
        raise ValueError("找不到指定的蓝图模板")

    title = (custom_title or tpl["title"]).strip()[:40]
    features = dict(tpl["features"])
    if timer_minutes is not None:
        features["timerSeconds"] = max(0, min(300, int(timer_minutes))) * 60
    if exam_mode in ("practice", "exam"):
        features["examMode"] = exam_mode

    raw_secs = custom_sections if custom_sections else tpl["sections"]
    clean_sections = [
        {
            "id": f"sec_{secrets.token_hex(3)}_{idx}",
            "name": str(s.get("name") or f"第{idx+1}部分")[:40],
            "atomType": s["atomType"] if s.get("atomType") in ATOM_TYPES else "choice",
            "count": max(1, min(100, int(s.get("count") or 1))),
            "pointsEach": max(1, min(50, int(s.get("pointsEach") or 5))),
        }
        for idx, s in enumerate(raw_secs)
    ]

    subtitle = compute_subtitle(clean_sections, features)
    specs = _build_batch_specs(clean_sections, title, BATCH_SIZE)
    batch_contents = await generate_batch_items_with_llm(conn, title, specs, "")
    ts = now_iso()

    cur = conn.execute(
        """
        INSERT INTO studio_tools (
            tool_key, nav_label, title, subtitle, features_json,
            sections_json, syllabus_context, exam_state_json, is_preset, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, '', '{}', 0, ?, ?)
        """,
        (
            f"tpl_{secrets.token_hex(4)}",
            tpl["nav_label"],
            title,
            subtitle,
            json.dumps(features, ensure_ascii=False),
            json.dumps(clean_sections, ensure_ascii=False),
            ts,
            ts,
        ),
    )
    tool_id = int(cur.lastrowid)
    _insert_materialized_items(conn, tool_id, clean_sections, batch_contents, BATCH_SIZE)
    return tool_id


def _parse_raw_import_fallback(raw_text: str) -> list[dict[str, Any]]:
    """无大模型 Key 时，基于编号规则将粘贴的真题/题库文本本地解析为结构化题目。"""
    blocks = re.split(r"\n\s*(?=(?:\d+[\.、\)）]|第\s*\d+\s*题))", raw_text.strip())
    parsed_items: list[dict[str, Any]] = []
    for blk in blocks:
        text = blk.strip()
        if len(text) < 4:
            continue
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        opts = [ln for ln in lines if re.match(r"^[A-Ea-e][\.、\)\s]", ln)]
        ans_line = next((ln for ln in lines if re.search(r"^(?:答案|参考答案|Answer)\s*[:：]", ln, re.IGNORECASE)), "")
        prompt_lines = [ln for ln in lines if ln not in opts and ln != ans_line]
        prompt = "\n".join(prompt_lines).strip() or lines[0]

        if len(opts) >= 2:
            letters = re.findall(r"[A-E]", ans_line.upper()) if ans_line else ["A"]
            indices = sorted({ord(ch) - ord("A") for ch in letters if 0 <= ord(ch) - ord("A") < len(opts)})
            if len(indices) > 1:
                parsed_items.append(
                    {
                        "atomType": "multi_choice",
                        "content": {
                            "prompt": prompt,
                            "options": opts[:5],
                            "correct_indices": indices,
                            "hint": "注意核对所有符合题意的选项。",
                            "answer": f"参考答案：{''.join(letters)}",
                        },
                    }
                )
            else:
                c_idx = indices[0] if indices else 0
                parsed_items.append(
                    {
                        "atomType": "choice",
                        "content": {
                            "prompt": prompt,
                            "options": opts[:4],
                            "correct_index": c_idx,
                            "hint": "逐项比对题干关键限制条件。",
                            "answer": f"参考答案：{chr(65 + c_idx)}",
                        },
                    }
                )
        elif re.search(r"对|错|正确|错误|√|×|true|false", ans_line, re.IGNORECASE) or re.search(r"判断|对错", prompt):
            is_true = not bool(re.search(r"错|×|false", ans_line, re.IGNORECASE))
            parsed_items.append(
                {
                    "atomType": "judge",
                    "content": {
                        "prompt": prompt,
                        "correct_judge": is_true,
                        "hint": "先排查是否有以偏概全或违反禁令的表述。",
                        "answer": "正确" if is_true else "错误",
                    },
                }
            )
        else:
            parsed_items.append(
                {
                    "atomType": "essay",
                    "content": {
                        "prompt": prompt,
                        "sections": ["作答区"],
                        "rubric": ["要点完整 (+50%)", "表达准确 (+50%)"],
                        "hint": "结合题干关键词分点作答。",
                        "answer": ans_line or "按步骤分点作答即可。",
                    },
                }
            )
        if len(parsed_items) >= 30:
            break
    return parsed_items


async def compile_studio_tool_from_import(
    conn: sqlite3.Connection,
    title: str,
    raw_text: str,
    exam_mode: str = "exam",
    timer_minutes: int = 45,
    images: list[dict[str, str]] | None = None,
) -> int:
    """将用户粘贴或上传文件（支持文本与试卷图片/扫描件）解析为独立可考工具。"""
    clean_title = (title or "导入真题模拟卷").strip()[:40]
    body_text = (raw_text or "").strip()
    has_images = bool(images)
    if len(body_text) < 8 and not has_images:
        raise ValueError("导入的题目内容过短，请粘贴完整题目或上传清晰试卷文件。")

    extracted: list[dict[str, Any]] = []
    if has_active_profile(conn):
        try:
            profiles = select_candidate_profiles(
                conn,
                preferred_role="strong" if has_images else "fast",
                require_vision=has_images,
            )
            conn.commit()
            system_prompt = (
                "你是真题结构化解析器。请把用户提供的题库/真题文本或试卷图片解析为结构化题目数组，最多抽取 20 题。"
                "只输出合法 JSON 数组，不要多余解释。"
            )
            user_prompt = f"""请解析以下试卷中的题目，返回 JSON 数组，每个元素格式为：
{{"atomType": "choice|multi_choice|judge|blank|reading|cloze|essay", "content": {{对应字段}}}}
- choice: prompt, options(4个), correct_index(0-3), hint, answer
- multi_choice: prompt, options(4~5个), correct_indices(数组), hint, answer
- judge: prompt, correct_judge(true/false), hint, answer
- blank: prompt, blank_answer, hint, answer
- reading: passage, prompt, options(4个), correct_index, hint, answer
- essay: prompt, sections(["作答区"]), rubric(数组), hint, answer

原文（截断前 8000 字）：
{body_text[:8000] if body_text else "（见附带试卷图片）"}"""
            first_img = images[0] if images else {}
            raw = await call_llm_with_fallback(
                profiles,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                image_base64=first_img.get("image_base64") if has_images else None,
                image_mime=first_img.get("image_mime") if has_images else None,
                temperature=0.15,
                scene="studio_import",
            )
            parsed = extract_json_from_text(raw)
            if isinstance(parsed, dict) and "items" in parsed:
                parsed = parsed["items"]
            if isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, dict) and item.get("atomType") in ATOM_TYPES and isinstance(item.get("content"), dict):
                        extracted.append(item)
        except Exception as exc:
            logger.warning("AI 解析真题导入失败，尝试本地正则解析：%s", exc)
            extracted = []

    if not extracted and body_text:
        extracted = _parse_raw_import_fallback(body_text)

    if not extracted:
        raise ValueError("未能从上传内容中解析出有效题目，请确认文本清晰或已配置支持识图的模型 Key。")

    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in extracted:
        at = item["atomType"]
        grouped.setdefault(at, []).append(item["content"])

    sections: list[dict[str, Any]] = []
    for idx, (at, sample_list) in enumerate(grouped.items()):
        pts = 15 if at in ("essay", "code") else (10 if at in ("reading", "cloze") else 2)
        sections.append(
            {
                "id": f"imp_{secrets.token_hex(2)}_{idx}",
                "name": f"{ATOM_TYPES[at]['label']}部分",
                "atomType": at,
                "count": len(sample_list),
                "pointsEach": pts,
                "sampleItems": sample_list,
            }
        )

    clean_secs = [{k: v for k, v in s.items() if k != "sampleItems"} for s in sections]
    features = {
        "timerSeconds": max(0, min(300, int(timer_minutes))) * 60,
        "tts": bool(re.search(r"四级|六级|英语|听力|listening", f"{clean_title} {body_text[:200]}", re.IGNORECASE)),
        "hint": True,
        "photoUpload": False,
        "sympyVerified": False,
        "examMode": exam_mode if exam_mode in ("practice", "exam") else "exam",
        "passScore": 60,
        "autoNext": False,
        "strictListening": False,
        "scoreScale": 0,
    }
    subtitle = compute_subtitle(clean_secs, features)
    ts = now_iso()

    cur = conn.execute(
        """
        INSERT INTO studio_tools (
            tool_key, nav_label, title, subtitle, features_json,
            sections_json, syllabus_context, exam_state_json, is_preset, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, '', '{}', 0, ?, ?)
        """,
        (
            f"imp_{secrets.token_hex(4)}",
            f"📥 {clean_title[:9]}",
            clean_title,
            subtitle,
            json.dumps(features, ensure_ascii=False),
            json.dumps(clean_secs, ensure_ascii=False),
            ts,
            ts,
        ),
    )
    tool_id = int(cur.lastrowid)
    _insert_materialized_items(conn, tool_id, sections, [], len(extracted))
    return tool_id


async def rebuild_tool_items_from_sections(
    conn: sqlite3.Connection,
    tool_id: int,
    new_sections: list[dict[str, Any]],
) -> None:
    """用户修改「📋 题量」配方后，更新 sections_json 并重建题目槽位（首批 10 题自动生成）。"""
    row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
    if not row:
        raise ValueError("找不到该学习工具")
    features = json.loads(row["features_json"] or "{}")
    subtitle = compute_subtitle(new_sections, features)

    clean_sections = [
        {
            "id": str(s.get("id") or f"sec_{secrets.token_hex(3)}"),
            "name": str(s["name"]).strip()[:40],
            "atomType": s["atomType"] if s["atomType"] in ATOM_TYPES else "choice",
            "count": max(1, min(100, int(s["count"]))),
            "pointsEach": max(1, min(50, int(s["pointsEach"]))),
        }
        for s in new_sections
    ]

    specs = _build_batch_specs(clean_sections, row["title"], BATCH_SIZE)
    batch_contents = await generate_batch_items_with_llm(
        conn, row["title"], specs, row["syllabus_context"] or ""
    )

    conn.execute(
        """
        UPDATE studio_tools
        SET sections_json = ?, subtitle = ?, exam_state_json = '{}', updated_at = ?
        WHERE id = ?
        """,
        (json.dumps(clean_sections, ensure_ascii=False), subtitle, now_iso(), tool_id),
    )
    _insert_materialized_items(conn, tool_id, clean_sections, batch_contents, BATCH_SIZE)


async def load_studio_batch(conn: sqlite3.Connection, tool_id: int, start_index: int) -> dict[str, Any]:
    """懒加载指定批次（10 题）的内容并写回 studio_items。"""
    tool = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
    if not tool:
        raise ValueError("找不到该学习工具")

    batch_start = (max(0, int(start_index)) // BATCH_SIZE) * BATCH_SIZE
    batch_end = batch_start + BATCH_SIZE
    rows = conn.execute(
        """
        SELECT * FROM studio_items
        WHERE tool_id = ? AND global_index >= ? AND global_index < ? AND loaded = 0
        ORDER BY global_index ASC
        """,
        (tool_id, batch_start, batch_end),
    ).fetchall()

    if not rows:
        return {"loaded_count": 0, "batch_start": batch_start}

    specs: list[dict[str, Any]] = []
    for r in rows:
        idx_in_sec = conn.execute(
            "SELECT COUNT(*) FROM studio_items WHERE tool_id = ? AND section_id = ? AND global_index < ?",
            (tool_id, r["section_id"], r["global_index"]),
        ).fetchone()[0]
        specs.append(
            {
                "item_id": r["id"],
                "sectionName": r["section_name"],
                "atomType": r["atom_type"],
                "indexInSection": int(idx_in_sec),
            }
        )

    loaded_rows = conn.execute(
        "SELECT content_json FROM studio_items WHERE tool_id = ? AND loaded = 1 ORDER BY global_index ASC",
        (tool_id,),
    ).fetchall()
    existing_prompts: list[str] = []
    for lr in loaded_rows:
        try:
            c = json.loads(lr["content_json"] or "{}")
            p = str(c.get("prompt") or c.get("passage_title") or "").strip()
            if p:
                existing_prompts.append(p)
        except Exception:
            pass

    contents = await generate_batch_items_with_llm(
        conn, tool["title"], specs, tool["syllabus_context"] or "", existing_prompts=existing_prompts
    )
    ts = now_iso()
    for spec, content in zip(specs, contents):
        conn.execute(
            "UPDATE studio_items SET loaded = 1, content_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(content, ensure_ascii=False), ts, spec["item_id"]),
        )
    return {"loaded_count": len(specs), "batch_start": batch_start}


def serialize_tool_summary(row: sqlite3.Row) -> dict[str, Any]:
    """将 studio_tools 行序列化为左侧栏摘要对象。"""
    row_keys = row.keys()
    exam_raw = row["exam_state_json"] if "exam_state_json" in row_keys else "{}"
    exam_obj = json.loads(exam_raw or "{}")
    return {
        "id": row["id"],
        "tool_key": row["tool_key"],
        "nav_label": row["nav_label"],
        "title": row["title"],
        "subtitle": row["subtitle"],
        "features": json.loads(row["features_json"] or "{}"),
        "sections": json.loads(row["sections_json"] or "[]"),
        "syllabus_context": row["syllabus_context"] or "",
        "exam_state": exam_obj if exam_obj else None,
        "is_preset": bool(row["is_preset"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_tool_detail(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    """序列化完整工具对象，包含所有题目槽位与作答存档。"""
    base = serialize_tool_summary(row)
    item_rows = conn.execute(
        "SELECT * FROM studio_items WHERE tool_id = ? ORDER BY global_index ASC",
        (row["id"],),
    ).fetchall()
    items = []
    for ir in item_rows:
        items.append(
            {
                "id": ir["id"],
                "tool_id": ir["tool_id"],
                "global_index": ir["global_index"],
                "section_id": ir["section_id"],
                "section_name": ir["section_name"],
                "atom_type": ir["atom_type"],
                "points": ir["points"],
                "loaded": bool(ir["loaded"]),
                "content": json.loads(ir["content_json"] or "{}"),
                "user_state": json.loads(ir["user_state_json"] or "{}"),
            }
        )
    base["items"] = items
    return base


def _sanitize_blueprint(
    raw_bp: dict[str, Any] | None,
    fallback_title: str,
    extra_requirements: str = "",
) -> dict[str, Any]:
    """清洗与规范化蓝图 JSON，保证题型、题量、分值与时长均处于合法区间。"""
    bp = raw_bp if isinstance(raw_bp, dict) else {}
    title = str(bp.get("title") or fallback_title or "自定义模拟考").strip()[:40]
    nav_label = str(bp.get("nav_label") or f"📝 {title[:8]}").strip()[:16]
    style_summary = str(bp.get("style_summary") or "").strip()[:600]

    raw_features = bp.get("features") if isinstance(bp.get("features"), dict) else {}
    timer_seconds = max(0, min(18000, int(raw_features.get("timerSeconds") or 3600)))
    score_scale = max(0, min(1000, int(raw_features.get("scoreScale") or 0)))
    pass_score = max(0, min(1000, int(raw_features.get("passScore") or 60)))
    exam_mode = "practice" if raw_features.get("examMode") == "practice" else "exam"

    features = {
        "timerSeconds": timer_seconds,
        "tts": bool(raw_features.get("tts", False)),
        "hint": bool(raw_features.get("hint", True)),
        "photoUpload": bool(raw_features.get("photoUpload", False)),
        "sympyVerified": bool(raw_features.get("sympyVerified", False)),
        "examMode": exam_mode,
        "passScore": pass_score,
        "autoNext": bool(raw_features.get("autoNext", False)),
        "strictListening": bool(raw_features.get("strictListening", False)),
        "scoreScale": score_scale,
    }

    raw_secs = bp.get("sections") if isinstance(bp.get("sections"), list) else []
    clean_secs: list[dict[str, Any]] = []
    total_q = 0
    for idx, s in enumerate(raw_secs):
        if not isinstance(s, dict):
            continue
        at = str(s.get("atomType") or "").strip()
        if at not in ATOM_TYPES:
            at = infer_atom_type(str(s.get("name") or ""))
        cnt = max(1, min(100, int(s.get("count") or 5)))
        if total_q + cnt > 200:
            cnt = max(1, 200 - total_q)
        if cnt <= 0 or total_q >= 200:
            break
        total_q += cnt
        pts = max(1, min(50, int(s.get("pointsEach") or 5)))
        clean_secs.append(
            {
                "id": f"bp_{secrets.token_hex(3)}_{idx}",
                "name": str(s.get("name") or f"第 {idx + 1} 大题").strip()[:40],
                "atomType": at,
                "count": cnt,
                "pointsEach": pts,
            }
        )

    if not clean_secs:
        parsed = parse_sections_from_text(f"{fallback_title} {extra_requirements}")
        if parsed["sections"]:
            clean_secs = parsed["sections"]
            if parsed["timerSeconds"] > 0:
                features["timerSeconds"] = parsed["timerSeconds"]
            if parsed["passScore"] > 0:
                features["passScore"] = parsed["passScore"]
            if parsed["scoreScale"] > 0:
                features["scoreScale"] = parsed["scoreScale"]
        else:
            is_lang = bool(re.search(r"英语|四级|六级|雅思|托福|考研英语", f"{title} {extra_requirements}", re.IGNORECASE))
            if is_lang:
                features["tts"] = True
                clean_secs = [
                    {"id": f"bp_{secrets.token_hex(3)}_0", "name": "一、听力理解", "atomType": "listening", "count": 4, "pointsEach": 5},
                    {"id": f"bp_{secrets.token_hex(3)}_1", "name": "二、选词填空", "atomType": "cloze", "count": 1, "pointsEach": 10},
                    {"id": f"bp_{secrets.token_hex(3)}_2", "name": "三、阅读理解", "atomType": "reading", "count": 4, "pointsEach": 10},
                    {"id": f"bp_{secrets.token_hex(3)}_3", "name": "四、写作表达", "atomType": "essay", "count": 1, "pointsEach": 30},
                ]
            else:
                clean_secs = [
                    {"id": f"bp_{secrets.token_hex(3)}_0", "name": "一、单项选择题", "atomType": "choice", "count": 10, "pointsEach": 4},
                    {"id": f"bp_{secrets.token_hex(3)}_1", "name": "二、判断题", "atomType": "judge", "count": 5, "pointsEach": 4},
                    {"id": f"bp_{secrets.token_hex(3)}_2", "name": "三、简答分析题", "atomType": "essay", "count": 2, "pointsEach": 20},
                ]

    return {
        "title": title,
        "nav_label": nav_label,
        "style_summary": style_summary or f"围绕「{title}」真实考试题型与常见考点配置。",
        "features": features,
        "sections": clean_secs,
    }


async def plan_exam_blueprint(
    conn: sqlite3.Connection,
    exam_name: str,
    allow_web_search: bool = False,
    extra_requirements: str = "",
) -> dict[str, Any]:
    """
    通用 LLM 考试蓝图编译器（面向任意客户/任意科目）：
    1. 仅当用户显式勾选 allow_web_search=True 时，才联网检索该考试的真实试卷结构与分值样式；
    2. 调用大模型输出标准试卷蓝图 JSON 供用户预览微调，未出正文题前仅消耗约 300 Token。
    """
    clean_name = (exam_name or "通用模拟考").strip()[:80]
    web_sources: list[dict[str, str]] = []

    if allow_web_search:
        conn.commit()
        try:
            from app.radar_engine import _search_public_web

            hits = await _search_public_web(f"{clean_name} 试卷结构 题型 分值 考试时间")
            if len(hits) < 3:
                more = await _search_public_web(f"{clean_name} 模拟试卷 题型")
                seen = {h["url"] for h in hits}
                for m in more:
                    if m["url"] not in seen:
                        hits.append(m)
                        seen.add(m["url"])
            web_sources = hits[:5]
        except Exception as exc:
            logger.warning("联网检索考试蓝图参考失败：%s", exc)
            web_sources = []

    raw_bp: dict[str, Any] | None = None
    if has_active_profile(conn):
        try:
            profiles = select_candidate_profiles(conn, preferred_role="fast", require_vision=False)
            conn.commit()
            web_ctx = ""
            if web_sources:
                web_ctx = "\n全网检索到的该考试结构参考片段：\n" + "\n".join(
                    f"- {w['title']}：{w['snippet']}" for w in web_sources
                )

            system_prompt = (
                "你是万能考试蓝图架构师。请根据用户想考的考试名称、补充要求和参考资料，"
                "规划一套符合该考试真实风格的可执行试卷蓝图。严格只输出合法 JSON 对象。"
            )
            user_prompt = f"""考试名称：{clean_name}
用户补充要求：{extra_requirements or "无（按该考试主流真题结构配置，总题量建议 10~40 题以便快速生成，长考试如科目一可配 100 题）"}{web_ctx}

允许使用的 10 种 atomType：
choice(单选)、multi_choice(多选)、judge(判断)、blank(填空)、listening(听力)、reading(阅读)、cloze(选词填空)、code(代码)、essay(写作/计算/分析大题)、flashcard(翻卡)

请严格返回以下 JSON 对象：
{{
  "title": "规范试卷名称（20字内）",
  "nav_label": "emoji+短标签（10字内）",
  "style_summary": "一句话说明命题风格、常见考点与难度",
  "features": {{
    "timerSeconds": 秒数(如5400),
    "tts": true或false,
    "hint": true,
    "photoUpload": true或false(理科计算/手写大题建议true),
    "sympyVerified": true或false,
    "examMode": "exam",
    "passScore": 及格分整数,
    "autoNext": false,
    "strictListening": true或false,
    "scoreScale": 0或710
  }},
  "sections": [
    {{"name": "一、大题名", "atomType": "choice", "count": 10, "pointsEach": 2}}
  ]
}}"""
            raw = await call_llm_with_fallback(
                profiles,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=0.25,
                scene="studio_blueprint",
            )
            parsed = extract_json_from_text(raw)
            if isinstance(parsed, dict) and parsed.get("sections"):
                raw_bp = parsed
        except Exception as exc:
            logger.warning("AI 规划考试蓝图失败，将使用规则兜底：%s", exc)
            raw_bp = None

    blueprint = _sanitize_blueprint(raw_bp, clean_name, extra_requirements)
    blueprint["web_sources"] = web_sources
    blueprint["used_web_search"] = bool(allow_web_search)
    return blueprint


async def create_tool_from_blueprint(conn: sqlite3.Connection, blueprint: dict[str, Any]) -> int:
    """根据用户确认或微调后的蓝图正式落库并生成首批 10 题。"""
    clean_bp = _sanitize_blueprint(blueprint, str(blueprint.get("title") or "自定义模拟考"))
    title = clean_bp["title"]
    nav_label = clean_bp["nav_label"]
    features = clean_bp["features"]
    sections = clean_bp["sections"]
    style_ctx = clean_bp["style_summary"]

    subtitle = compute_subtitle(sections, features)
    specs = _build_batch_specs(sections, title, BATCH_SIZE)
    batch_contents = await generate_batch_items_with_llm(conn, title, specs, style_ctx)
    ts = now_iso()

    cur = conn.execute(
        """
        INSERT INTO studio_tools (
            tool_key, nav_label, title, subtitle, features_json,
            sections_json, syllabus_context, exam_state_json, is_preset, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, '{}', 0, ?, ?)
        """,
        (
            f"bp_{secrets.token_hex(4)}",
            nav_label,
            title,
            subtitle,
            json.dumps(features, ensure_ascii=False),
            json.dumps(sections, ensure_ascii=False),
            style_ctx[:1500],
            ts,
            ts,
        ),
    )
    tool_id = int(cur.lastrowid)
    _insert_materialized_items(conn, tool_id, sections, batch_contents, BATCH_SIZE)
    return tool_id


async def analyze_sample_paper_to_blueprint(
    conn: sqlite3.Connection,
    title: str,
    raw_text: str = "",
    images: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """
    用户上传模拟样卷（样式克隆通道）：
    分析用户提供的样卷文本或图片，抽取其大题结构、题型配比、分值、时长与命题风格，
    返回可微调蓝图，供随后一键生成全新不重样的同款模拟卷。
    """
    clean_title = (title or "仿样卷模拟考").strip()[:40]
    body_text = (raw_text or "").strip()
    has_images = bool(images)
    if len(body_text) < 8 and not has_images:
        raise ValueError("样卷内容为空，请粘贴试卷文本或上传清晰样卷文件。")

    raw_bp: dict[str, Any] | None = None
    if has_active_profile(conn):
        try:
            profiles = select_candidate_profiles(
                conn,
                preferred_role="strong" if has_images else "fast",
                require_vision=has_images,
            )
            conn.commit()
            system_prompt = (
                "你是试卷结构逆向分析专家。请分析用户提供的样卷（文本或图片），"
                "抽取出它的试卷结构蓝图和命题风格，不要抄原题。严格只输出合法 JSON 对象。"
            )
            user_prompt = f"""样卷名称：{clean_title}
样卷内容（截断前 7000 字）：
{body_text[:7000] if body_text else "（见附带样卷图片）"}

请返回一个合法 JSON 对象：
{{
  "title": "{clean_title}·同款新编卷",
  "nav_label": "🎯 仿样卷模考",
  "style_summary": "总结该样卷的题型顺序、知识点分布、设问风格与难度（150字内）",
  "features": {{
    "timerSeconds": 3600,
    "tts": false,
    "hint": true,
    "photoUpload": false,
    "sympyVerified": false,
    "examMode": "exam",
    "passScore": 60,
    "autoNext": false,
    "strictListening": false,
    "scoreScale": 0
  }},
  "sections": [
    {{"name": "一、...", "atomType": "choice|multi_choice|judge|blank|listening|reading|cloze|code|essay|flashcard", "count": 5, "pointsEach": 4}}
  ]
}}"""
            first_img = images[0] if images else {}
            raw = await call_llm_with_fallback(
                profiles,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                image_base64=first_img.get("image_base64") if has_images else None,
                image_mime=first_img.get("image_mime") if has_images else None,
                temperature=0.2,
                scene="studio_sample_analyze",
            )
            parsed = extract_json_from_text(raw)
            if isinstance(parsed, dict) and parsed.get("sections"):
                raw_bp = parsed
        except Exception as exc:
            logger.warning("AI 样卷分析失败，将尝试本地规则提取：%s", exc)
            raw_bp = None

    if raw_bp is None and body_text:
        items = _parse_raw_import_fallback(body_text)
        if items:
            counts: dict[str, int] = {}
            for it in items:
                at = it["atomType"]
                counts[at] = counts.get(at, 0) + 1
            secs = [
                {
                    "name": f"{ATOM_TYPES[at]['label']}部分",
                    "atomType": at,
                    "count": cnt,
                    "pointsEach": 15 if at in ("essay", "code") else 5,
                }
                for at, cnt in counts.items()
            ]
            raw_bp = {
                "title": f"{clean_title}·同款新编",
                "nav_label": f"🎯 {clean_title[:7]}",
                "style_summary": f"模仿「{clean_title}」的题型结构生成新题。",
                "sections": secs,
            }

    bp = _sanitize_blueprint(raw_bp, f"{clean_title}·同款新编")
    bp["web_sources"] = []
    bp["used_web_search"] = False
    return bp


def export_tool_exam_pack(conn: sqlite3.Connection, tool_id: int) -> dict[str, Any]:
    """将试卷蓝图与全部已加载题目导出为可分享的 .spexam.json 离线题库包（不含个人作答记录）。"""
    row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
    if not row:
        raise ValueError("找不到该学习工具")
    detail = serialize_tool_detail(conn, row)
    clean_items = [
        {
            "global_index": it["global_index"],
            "section_id": it["section_id"],
            "section_name": it["section_name"],
            "atom_type": it["atom_type"],
            "points": it["points"],
            "loaded": it["loaded"],
            "content": it["content"],
        }
        for it in detail["items"]
    ]
    return {
        "schema": "scholarpilot_exam_pack_v1",
        "exported_at": now_iso(),
        "title": detail["title"],
        "nav_label": detail["nav_label"],
        "features": detail["features"],
        "sections": detail["sections"],
        "syllabus_context": detail.get("syllabus_context") or "",
        "items": clean_items,
    }


def import_tool_exam_pack(conn: sqlite3.Connection, pack: dict[str, Any]) -> int:
    """0 Token 直接导入 .spexam.json 题库包为本地可考工具。"""
    if not isinstance(pack, dict) or not isinstance(pack.get("sections"), list) or not isinstance(pack.get("items"), list):
        raise ValueError("题库包格式无效，缺少 sections 或 items 字段")
    if not pack["sections"] or not pack["items"]:
        raise ValueError("题库包内容为空")

    title = str(pack.get("title") or "导入题库包").strip()[:40]
    nav_label = str(pack.get("nav_label") or f"📦 {title[:8]}").strip()[:16]
    features = pack.get("features") if isinstance(pack.get("features"), dict) else {}
    sections = pack["sections"]
    subtitle = compute_subtitle(sections, features)
    syl_ctx = str(pack.get("syllabus_context") or "")[:1500]
    ts = now_iso()

    cur = conn.execute(
        """
        INSERT INTO studio_tools (
            tool_key, nav_label, title, subtitle, features_json,
            sections_json, syllabus_context, exam_state_json, is_preset, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, '{}', 0, ?, ?)
        """,
        (
            f"pack_{secrets.token_hex(4)}",
            nav_label,
            title,
            subtitle,
            json.dumps(features, ensure_ascii=False),
            json.dumps(sections, ensure_ascii=False),
            syl_ctx,
            ts,
            ts,
        ),
    )
    tool_id = int(cur.lastrowid)

    for idx, it in enumerate(pack["items"]):
        if not isinstance(it, dict):
            continue
        at = str(it.get("atom_type") or "choice")
        if at not in ATOM_TYPES:
            at = "choice"
        conn.execute(
            """
            INSERT INTO studio_items (
                tool_id, global_index, section_id, section_name, atom_type,
                points, loaded, content_json, user_state_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?)
            """,
            (
                tool_id,
                int(it.get("global_index", idx)),
                str(it.get("section_id") or "sec_0"),
                str(it.get("section_name") or "第一部分")[:40],
                at,
                max(1, min(50, int(it.get("points") or 5))),
                1 if it.get("loaded", True) else 0,
                json.dumps(it.get("content") or {}, ensure_ascii=False),
                ts,
                ts,
            ),
        )
    return tool_id
