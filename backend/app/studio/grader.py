"""
ScholarPilot 万能动态学习画布 2.0：客观 0-Token 秒判与 AI 主观阅卷/拍照批改引擎
"""

import json
import re
import sqlite3
from typing import Any

from app.answer_rules import answer_known
from app.database import now_iso, record_daily_activity
from app.llm_client import (
    LLMError,
    call_llm_with_fallback,
    extract_json_from_text,
    has_active_profile,
    select_candidate_profiles,
)
from app.logger import get_logger
from app.studio.atoms import _normalize_blank

logger = get_logger("studio.grader")


async def grade_handwritten_photo(
    conn: sqlite3.Connection,
    item_row: sqlite3.Row,
    image_base64: str,
    image_mime: str = "image/png",
) -> dict[str, str]:
    """用识图大模型批改手写大题草稿，按采分点给出大白话步骤分和易错提醒。"""
    content = json.loads(item_row["content_json"] or "{}")
    prompt_q = content.get("prompt", "")
    rubric = content.get("rubric") or []

    if not has_active_profile(conn):
        raise LLMError("尚未配置支持识图的大模型 API Key，请先到【AI 引擎与设置】填写 Gemini 或 DeepSeek Key。")

    profiles = select_candidate_profiles(conn, preferred_role="strong", require_vision=True)
    # 发起外网大模型调用前主动提交/释放事务，防止与 Token 记账锁冲突
    conn.commit()

    system_prompt = (
        "你是耐心的阅卷老师。请仔细看学生上传的手写解题草稿图片，对照原题和采分点批改步骤分。"
        "用 ELI12 大白话指出哪一步对了、哪一步写错或漏写。严格输出合法 JSON。"
    )
    user_prompt = f"""原题：{prompt_q}
参考采分点：{json.dumps(rubric, ensure_ascii=False)}

请返回 JSON：
{{
  "score_text": "例如：4 / 5 分（或 85%）",
  "feedback": "分步点评学生草稿哪里写对、哪里扣分、下回怎么避坑"
}}"""

    raw = await call_llm_with_fallback(
        profiles,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        image_base64=image_base64,
        image_mime=image_mime,
        temperature=0.2,
        scene="studio_photo_grade",
    )
    try:
        parsed = extract_json_from_text(raw)
        if isinstance(parsed, dict) and parsed.get("feedback"):
            return {
                "score_text": str(parsed.get("score_text") or "已批改").strip()[:40],
                "feedback": str(parsed.get("feedback")).strip(),
            }
    except LLMError:
        pass
    return {"score_text": "已批改", "feedback": raw.strip()}


async def grade_subjective_text_item(
    conn: sqlite3.Connection,
    item_row: sqlite3.Row,
    answer_text: str,
) -> dict[str, Any]:
    """用大模型对英语作文、翻译、案例分析等主观文本作答进行按点阅卷打分。"""
    content = json.loads(item_row["content_json"] or "{}")
    prompt_q = str(content.get("prompt") or "")
    rubric = content.get("rubric") or ["内容切题 (+50%)", "表达准确流畅 (+50%)"]
    ref_answer = str(content.get("answer") or "")
    max_score = int(item_row["points"] or 15)

    if not answer_text.strip():
        return {
            "score": 0,
            "max_score": max_score,
            "score_text": f"0 / {max_score} 分",
            "dimensions": ["尚未输入作答内容"],
            "feedback": "本题未作答，得 0 分。",
            "improved_sample": ref_answer,
        }

    if not has_active_profile(conn):
        raise LLMError("尚未配置大模型 API Key，请先到【模型与设置】填写 Key 后再使用 AI 文本阅卷。")

    profiles = select_candidate_profiles(conn, preferred_role="strong", require_vision=False)
    conn.commit()

    system_prompt = (
        "你是严格且友好的专业阅卷老师。请根据原题、采分点和参考答案，给学生的文本作答按满分制打分。"
        "严格输出合法 JSON 对象，不要输出多余 Markdown。"
    )
    user_prompt = f"""题目：{prompt_q}
满分：{max_score} 分
采分点：{json.dumps(rubric, ensure_ascii=False)}
参考答案：{ref_answer}
学生作答：
{answer_text[:3000]}

请返回 JSON：
{{
  "score": 0到{max_score}之间的数字,
  "dimensions": ["内容切题：...", "语言/逻辑：..."],
  "feedback": "具体的亮点、语法或推导扣分点、改进建议（150字内）",
  "improved_sample": "给出一句或一段可直接背诵的升格改写"
}}"""

    raw = await call_llm_with_fallback(
        profiles,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=0.2,
        scene="studio_text_grade",
    )
    try:
        parsed = extract_json_from_text(raw)
        if isinstance(parsed, dict) and parsed.get("feedback"):
            score_val = float(parsed.get("score") or 0)
            score_val = round(max(0.0, min(float(max_score), score_val)), 1)
            dims = parsed.get("dimensions") if isinstance(parsed.get("dimensions"), list) else []
            return {
                "score": score_val,
                "max_score": max_score,
                "score_text": f"{score_val:g} / {max_score} 分",
                "dimensions": [str(d) for d in dims[:4]],
                "feedback": str(parsed.get("feedback")).strip(),
                "improved_sample": str(parsed.get("improved_sample") or ref_answer).strip(),
            }
    except Exception as exc:
        logger.warning("解析主观题批改 JSON 失败，使用兜底评分：%s", exc)

    return {
        "score": round(max_score * 0.7, 1),
        "max_score": max_score,
        "score_text": f"{round(max_score * 0.7, 1):g} / {max_score} 分",
        "dimensions": [],
        "feedback": raw.strip()[:500],
        "improved_sample": ref_answer,
    }


def _grade_objective_item(item_row: sqlite3.Row) -> tuple[float, int, str]:
    """
    纯本地 0 Token 精确判分（覆盖单选、多选、判断、填空、选词填空、听力、阅读、代码）。
    返回 (earned_points, max_points, grade_status)。
    """
    atom = item_row["atom_type"]
    max_pts = int(item_row["points"] or 0)
    content = json.loads(item_row["content_json"] or "{}")
    state = json.loads(item_row["user_state_json"] or "{}")

    if not answer_known(atom, content):
        return (0.0, 0, "pending")

    if atom in ("choice", "reading", "listening"):
        picked = state.get("selectedIdx")
        if picked is None:
            return (0.0, max_pts, "unanswered")
        ok = int(picked) == int(content["correct_index"])
        return (float(max_pts) if ok else 0.0, max_pts, "correct" if ok else "wrong")

    if atom == "multi_choice":
        picked_list = state.get("selectedIndices")
        if not isinstance(picked_list, list) or len(picked_list) == 0:
            return (0.0, max_pts, "unanswered")
        expected = sorted({int(x) for x in (content.get("correct_indices") or [])})
        actual = sorted({int(x) for x in picked_list})
        ok = actual == expected
        return (float(max_pts) if ok else 0.0, max_pts, "correct" if ok else "wrong")

    if atom == "judge":
        picked = state.get("judgePicked")
        if picked is None:
            return (0.0, max_pts, "unanswered")
        ok = bool(picked) is bool(content.get("correct_judge"))
        return (float(max_pts) if ok else 0.0, max_pts, "correct" if ok else "wrong")

    if atom == "blank":
        raw_val = state.get("blankInput")
        if raw_val is None and isinstance(state.get("blankResult"), dict):
            raw_val = state["blankResult"].get("inputVal")
        val = _normalize_blank(str(raw_val or ""))
        if not val:
            return (0.0, max_pts, "unanswered")
        expected_raw = str(content.get("blank_answer") or "")
        candidates = [_normalize_blank(c) for c in re.split(r"[;；/｜|]", expected_raw) if _normalize_blank(c)]
        ok = val in candidates or (_normalize_blank(expected_raw) != "" and val == _normalize_blank(expected_raw))
        return (float(max_pts) if ok else 0.0, max_pts, "correct" if ok else "wrong")

    if atom == "cloze":
        blanks = content.get("blanks") or []
        ans_map = state.get("clozeAnswers") or {}
        if not isinstance(ans_map, dict) or not any(str(v).strip() for v in ans_map.values()):
            return (0.0, max_pts, "unanswered")
        if not blanks:
            return (0.0, max_pts, "done")
        hit = 0
        for b in blanks:
            b_idx = str(b.get("index"))
            expected_key = str(b.get("correct_key") or "").strip().upper()
            user_key = str(ans_map.get(b_idx) or "").strip().upper()
            if user_key and user_key == expected_key:
                hit += 1
        earned = round((hit / len(blanks)) * max_pts, 1)
        status = "correct" if hit == len(blanks) else "wrong"
        return (earned, max_pts, status)

    if atom == "code":
        code_res = state.get("codeResult") or {}
        if not code_res and not str(state.get("codeText") or "").strip():
            return (0.0, max_pts, "unanswered")
        ok = bool(code_res.get("passed"))
        return (float(max_pts) if ok else 0.0, max_pts, "correct" if ok else "wrong")

    if atom == "flashcard":
        gs = str(state.get("gradeStatus") or "")
        if not gs:
            return (0.0, max_pts, "unanswered")
        return (float(max_pts) if gs == "correct" else 0.0, max_pts, gs)

    if isinstance(state.get("textGradeResult"), dict):
        sc = float(state["textGradeResult"].get("score") or 0)
        return (sc, max_pts, "correct" if sc >= max_pts * 0.6 else "wrong")

    texts = state.get("essayTexts") or []
    has_text = any(str(t).strip() for t in texts) if isinstance(texts, list) else False
    if state.get("photoGraded") or has_text:
        return (0.0, max_pts, "done")
    return (0.0, max_pts, "unanswered")


async def evaluate_and_submit_exam(
    conn: sqlite3.Connection,
    tool_id: int,
    elapsed_seconds: int = 0,
    grade_subjective: bool = True,
) -> dict[str, Any]:
    """
    整卷交卷判分引擎：
    1. 对全部已加载客观题执行 0 Token 精确阅卷，写回每题 gradeStatus 与 earnedPoints；
    2. 对已填写的 essay 文本题按需调用 AI 主观打分（无 Key 时跳过不阻断出分）；
    3. 汇总总分、710 标准分折算、及格线判定、各大题得分率与错题列表，持久化至 exam_state_json。
    """
    tool = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
    if not tool:
        raise ValueError("找不到该学习工具")

    features = json.loads(tool["features_json"] or "{}")
    sections = json.loads(tool["sections_json"] or "[]")
    items = conn.execute(
        "SELECT * FROM studio_items WHERE tool_id = ? ORDER BY global_index ASC",
        (tool_id,),
    ).fetchall()

    can_llm = has_active_profile(conn)
    ts = now_iso()

    sec_map: dict[str, dict[str, Any]] = {}
    for sec in sections:
        sec_map[sec["id"]] = {
            "section_id": sec["id"],
            "name": sec["name"],
            "atom_type": sec["atomType"],
            "total_count": int(sec["count"]),
            "answered_count": 0,
            "correct_count": 0,
            "earned_points": 0.0,
            "full_points": int(sec["count"]) * int(sec["pointsEach"]),
        }

    raw_score = 0.0
    full_score = 0
    pending_count = 0
    answered_count = 0
    correct_count = 0
    wrong_count = 0
    newly_graded_count = 0
    wrong_item_ids: list[int] = []

    for ir in items:
        pts = int(ir["points"] or 0)
        full_score += pts
        sec_id = ir["section_id"]
        if sec_id not in sec_map:
            sec_map[sec_id] = {
                "section_id": sec_id,
                "name": ir["section_name"],
                "atom_type": ir["atom_type"],
                "total_count": 1,
                "answered_count": 0,
                "correct_count": 0,
                "earned_points": 0.0,
                "full_points": pts,
            }

        content = json.loads(ir["content_json"] or "{}")
        old_import = tool["tool_key"].startswith(("imp_", "pack_")) and not content.get("answer_status")
        if not ir["loaded"] or old_import or not answer_known(ir["atom_type"], content):
            pending_count += 1
            full_score -= pts
            sec_map[sec_id]["full_points"] -= pts
            sec_map[sec_id]["total_count"] -= 1
            continue

        state = json.loads(ir["user_state_json"] or "{}")
        prev_status = str(state.get("gradeStatus") or "")

        if ir["atom_type"] == "essay":
            texts = state.get("essayTexts") or []
            joined = "\n\n".join(str(t).strip() for t in texts if str(t).strip()) if isinstance(texts, list) else ""
            if joined and grade_subjective and can_llm and not state.get("textGradeResult"):
                try:
                    t_res = await grade_subjective_text_item(conn, ir, joined)
                    state["textGradeResult"] = t_res
                    earned = float(t_res.get("score") or 0)
                    status = "correct" if earned >= pts * 0.6 else "wrong"
                except Exception as exc:
                    logger.warning("主观题 AI 阅卷失败（回退本地判分）：%s", exc)
                    earned, _, status = _grade_objective_item(ir)
            else:
                earned, _, status = _grade_objective_item(ir)
        else:
            earned, _, status = _grade_objective_item(ir)

        if status != "unanswered":
            answered_count += 1
            sec_map[sec_id]["answered_count"] += 1
            if not prev_status:
                newly_graded_count += 1
        if status == "correct":
            correct_count += 1
            sec_map[sec_id]["correct_count"] += 1
        elif status == "wrong":
            wrong_count += 1
            wrong_item_ids.append(int(ir["id"]))

        raw_score += earned
        sec_map[sec_id]["earned_points"] = round(sec_map[sec_id]["earned_points"] + earned, 1)

        if status != "unanswered" or state.get("gradeStatus"):
            state["gradeStatus"] = status
            state["earnedPoints"] = earned
            conn.execute(
                "UPDATE studio_items SET user_state_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(state, ensure_ascii=False), ts, ir["id"]),
            )

    raw_score = round(raw_score, 1)
    score_scale = int(features.get("scoreScale") or 0)
    scale_max = score_scale if score_scale > 0 else full_score
    if score_scale > 0 and full_score > 0:
        scaled_score = round((raw_score / full_score) * score_scale, 1)
    else:
        scaled_score = raw_score

    pass_score = int(features.get("passScore") or 0)
    if pass_score <= 0 and scale_max > 0:
        pass_score = round(scale_max * 0.6)
    if not full_score:
        scale_max = 0
    if pending_count and not score_scale:
        pass_score = round(full_score * 0.6)
    passed = bool(full_score and scaled_score >= pass_score)

    report = {
        "submitted": True,
        "submitted_at": ts,
        "elapsed_seconds": max(0, int(elapsed_seconds)),
        "raw_score": raw_score,
        "full_score": full_score,
        "scaled_score": scaled_score,
        "scale_max": scale_max,
        "pass_score": pass_score,
        "passed": passed,
        "total_count": len(items),
        "pending_count": pending_count,
        "scored_count": len(items) - pending_count,
        "answered_count": answered_count,
        "correct_count": correct_count,
        "wrong_count": wrong_count,
        "wrong_item_ids": wrong_item_ids,
        "section_stats": list(sec_map.values()),
    }

    conn.execute(
        "UPDATE studio_tools SET exam_state_json = ?, updated_at = ? WHERE id = ?",
        (json.dumps(report, ensure_ascii=False), ts, tool_id),
    )
    if newly_graded_count > 0:
        record_daily_activity(conn, quizzes_done=newly_graded_count)

    return report
