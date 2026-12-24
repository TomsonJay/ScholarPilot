"""
ScholarPilot 阶段 2 AI 核心学习与整理引擎
统一使用 ELI12（12 岁清爽自然、无黑话）表达风格，驱动：
- 方案 A：全能资料消化炉（4 合 1 复习包）+ 新旧文件找不同
- 知识笔记：翻笔记问答（本地 RAG）+ 一键制卡 + 一键出 5 道自测题
- 备考与备赛：AI 模拟评委答辩
- 方案 B：费曼教练 3 维体检评估
- 方案 C：智能学习排期（带无 Key 本地规则兜底）
- 方案 D：成绩单文字/截图识别
"""

from datetime import date
import json
import sqlite3
from typing import Any

from app.llm_client import (
    LLMError,
    call_llm_with_fallback,
    extract_json_from_text,
    has_active_profile,
    select_candidate_profiles,
)
from app.logger import get_logger

logger = get_logger("ai_study")


# ========================
# 1. 方案 A：全能资料消化炉 & 找不同
# ========================


async def digest_material_to_bundle(
    conn: sqlite3.Connection,
    filename: str,
    text: str | None = None,
    image_base64: str | None = None,
    image_mime: str | None = None,
    subject: str = "",
) -> dict[str, Any]:
    """
    将整份 PDF/Word/PPT 或课堂板书截图一次性拆解为：
    1) 知识笔记正文  2) 记忆闪卡  3) 自测选择题  4) 顺手提取的关键截止日
    """
    require_vision = bool(image_base64)
    profiles = select_candidate_profiles(conn, preferred_role="strong", require_vision=require_vision)
    conn.commit()

    today_str = date.today().isoformat()
    truncated_text = (text or "")[:24000]  # 控制单次输入长度，兼顾速度与完整性

    system_prompt = (
        "你是 ScholarPilot 的学习整理助手。"
        "请用 12 岁聪明学生都能一眼看懂的清爽大白话（ELI12）整理资料：逻辑清晰、不要堆晦涩术语。"
        "你必须严格只输出一个合法 JSON 对象。"
    )

    user_prompt = f"""今天日期是 {today_str}。
文件名：{filename}
用户指定科目（可为空）：{subject or "请自动判断所属科目"}

{f'资料提取文本如下：\\n\"\"\"\\n{truncated_text}\\n\"\"\"' if truncated_text else '请仔细阅读附图中的板书/课件/通知内容。'}

请输出严格 JSON，格式如下：
{{
  "title": "10~25字以内的清晰笔记标题",
  "subject": "科目名称，如：高等数学 / 数据结构 / 数学建模 / 大学英语 / 通识",
  "summary": "2~3句大白话摘要：这份资料主要讲什么、哪里最关键",
  "markdown_body": "整理好的 Markdown 笔记正文（分小标题和要点列出，公式和步骤写清楚，保留核心例子）",
  "tags": ["标签1", "标签2", "标签3"],
  "flashcards": [
    {{
      "front": "正面提问（针对最容易考或最容易忘的点）",
      "back": "背面精炼大白话答案",
      "tip": "一句话记忆口诀或防坑提醒"
    }}
  ],
  "quiz": [
    {{
      "question": "四选一自测题干",
      "options": ["A. 选项1", "B. 选项2", "C. 选项3", "D. 选项4"],
      "answer": "B",
      "explanation": "用大白话讲清楚为什么选这个、其它选项错在哪"
    }}
  ],
  "extracted_events": [
    {{
      "title": "重要作业/考试/比赛截止事项",
      "event_date": "YYYY-MM-DD",
      "category": "competition | exam | policy | homework | personal",
      "priority": "high | medium | low",
      "description": "补充要求"
    }}
  ]
}}
要求：flashcards 生成 4~6 张，quiz 生成 3~5 题；若资料里完全没有日期节点，extracted_events 返回 []。"""

    raw = await call_llm_with_fallback(
        profiles,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        image_base64=image_base64,
        image_mime=image_mime,
        temperature=0.25,
        scene="digest_material",
    )
    parsed = extract_json_from_text(raw)
    if not isinstance(parsed, dict):
        raise LLMError("资料消化输出格式异常，请重试一次。")

    return {
        "title": str(parsed.get("title") or filename).strip()[:120],
        "subject": str(subject or parsed.get("subject") or "综合学习").strip()[:40],
        "summary": str(parsed.get("summary") or "").strip(),
        "markdown_body": str(parsed.get("markdown_body") or truncated_text or "").strip(),
        "tags": [str(x).strip() for x in (parsed.get("tags") or []) if str(x).strip()][:6],
        "flashcards": [c for c in (parsed.get("flashcards") or []) if isinstance(c, dict) and c.get("front")][:8],
        "quiz": [q for q in (parsed.get("quiz") or []) if isinstance(q, dict) and q.get("question")][:6],
        "extracted_events": [e for e in (parsed.get("extracted_events") or []) if isinstance(e, dict) and e.get("title")],
    }


async def diff_two_documents(
    conn: sqlite3.Connection,
    old_name: str,
    old_text: str,
    new_name: str,
    new_text: str,
) -> dict[str, Any]:
    """对比新旧两份通知/章程/课件，精准抓出关键变化点。"""
    profiles = select_candidate_profiles(conn, preferred_role="strong", require_vision=False)
    conn.commit()

    system_prompt = (
        "你是一个细心的文件对比助手，请用大白话找出新版和旧版文件之间的实质性差异。"
        "严格只输出合法 JSON 对象。"
    )
    user_prompt = f"""请对比下面两份文件，重点找出：时间节点变化、报名/加分/评审规则变化、新增或删除的要求。

【旧文件：{old_name}】
\"\"\"
{old_text[:12000]}
\"\"\"

【新文件：{new_name}】
\"\"\"
{new_text[:12000]}
\"\"\"

按以下 JSON 返回：
{{
  "summary": "1~2句总结今年整体最关键的变化",
  "changes": [
    {{
      "title": "变化点标题，如：报名截止时间提前",
      "importance": "high | medium | low",
      "old_detail": "旧文件是怎么规定的",
      "new_detail": "新文件改成了什么（要特别注意什么）"
    }}
  ]
}}"""

    raw = await call_llm_with_fallback(
        profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.15, scene="diff_docs"
    )
    parsed = extract_json_from_text(raw)
    if not isinstance(parsed, dict):
        return {"summary": "对比完成，但未提取出结构化列表。", "changes": []}
    return {
        "summary": str(parsed.get("summary") or "").strip(),
        "changes": [c for c in (parsed.get("changes") or []) if isinstance(c, dict)],
    }


# ========================
# 2. 知识笔记：翻笔记提问 / 制卡 / 出题
# ========================


async def rag_answer_from_notes(
    conn: sqlite3.Connection,
    question: str,
    candidate_notes: list[dict[str, str]],
) -> dict[str, Any]:
    """严格基于用户自己的本地笔记内容回答问题，并标明引用了哪几篇笔记。"""
    profiles = select_candidate_profiles(conn, preferred_role="fast", require_vision=False)
    conn.commit()

    if not candidate_notes:
        return {
            "answer": "你的笔记本里目前还没有相关内容哦！可以先新建一篇笔记或用资料消化炉导入资料。",
            "cited_titles": [],
        }

    notes_ctx = "\n\n".join(
        f"【笔记《{n['title']}》（科目：{n.get('subject') or '未分类'}）】\n{n['content'][:3500]}"
        for n in candidate_notes
    )

    system_prompt = (
        "你是用户的个人学习助手。请优先并忠实根据用户提供的《笔记》来用 ELI12 大白话回答问题，"
        "不要凭空编造笔记里没有的冷门规定；如果笔记里只讲了一部分，请如实指出。"
        "严格输出合法 JSON。"
    )
    user_prompt = f"""用户的问题：{question}

以下是检索到的相关个人笔记：
{notes_ctx}

请返回 JSON：
{{
  "answer": "用清晰好懂的大白话直接回答问题（可以分条）",
  "cited_titles": ["实际引用到的笔记标题1", "笔记标题2"]
}}"""

    raw = await call_llm_with_fallback(
        profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.2, scene="rag_notes"
    )
    parsed = extract_json_from_text(raw)
    if not isinstance(parsed, dict):
        return {"answer": str(raw), "cited_titles": []}
    return {
        "answer": str(parsed.get("answer") or "").strip(),
        "cited_titles": [str(t) for t in (parsed.get("cited_titles") or []) if str(t).strip()],
    }


async def generate_flashcards_from_note(
    conn: sqlite3.Connection,
    title: str,
    content: str,
    count: int = 6,
) -> list[dict[str, str]]:
    """根据单篇笔记内容自动生成高价值记忆闪卡。"""
    profiles = select_candidate_profiles(conn, preferred_role="fast", require_vision=False)
    conn.commit()

    system_prompt = "你是一个擅长把复杂知识拆成好记抽背卡片的教练。严格只输出 JSON 数组。"
    user_prompt = f"""请根据下面这篇笔记，提炼出 {count} 张最值得背的记忆闪卡（正面是清晰提问，背面是简洁答案，tip 是一句话口诀或防坑提醒，全部用清爽大白话）。

笔记标题：{title}
笔记正文：
\"\"\"
{content[:12000]}
\"\"\"

JSON 数组格式：
[
  {{
    "front": "问题",
    "back": "答案",
    "tip": "一句话口诀"
  }}
]"""

    raw = await call_llm_with_fallback(
        profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.3, scene="note_cards"
    )
    parsed = extract_json_from_text(raw)
    if isinstance(parsed, dict) and "flashcards" in parsed:
        parsed = parsed["flashcards"]
    if not isinstance(parsed, list):
        return []
    return [
        {
            "front": str(c.get("front") or "").strip(),
            "back": str(c.get("back") or "").strip(),
            "tip": str(c.get("tip") or "").strip(),
        }
        for c in parsed
        if isinstance(c, dict) and str(c.get("front") or "").strip()
    ]


async def generate_quiz_from_note(
    conn: sqlite3.Connection,
    title: str,
    content: str,
    count: int = 5,
) -> list[dict[str, Any]]:
    """根据单篇笔记生成 5 道带大白话解析的四选一自测题。"""
    profiles = select_candidate_profiles(conn, preferred_role="fast", require_vision=False)
    conn.commit()

    system_prompt = "你是一个出题精准、解析通俗的学习教练。严格只输出 JSON 数组。"
    user_prompt = f"""请围绕以下笔记出 {count} 道四选一单选题，帮学生检验是不是真的学会了：

笔记标题：{title}
笔记正文：
\"\"\"
{content[:12000]}
\"\"\"

JSON 数组格式：
[
  {{
    "question": "题干",
    "options": ["A. ...", "B. ...", "C. ...", "D. ..."],
    "answer": "A",
    "explanation": "大白话解析：为什么选这个，容易选错的坑在哪"
  }}
]"""

    raw = await call_llm_with_fallback(
        profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.3, scene="note_quiz"
    )
    parsed = extract_json_from_text(raw)
    if isinstance(parsed, dict) and "quiz" in parsed:
        parsed = parsed["quiz"]
    if not isinstance(parsed, list):
        return []

    result = []
    for q in parsed:
        if not isinstance(q, dict) or not q.get("question"):
            continue
        ans = str(q.get("answer") or "A").strip().upper()[:1]
        if ans not in ("A", "B", "C", "D"):
            ans = "A"
        result.append(
            {
                "question": str(q.get("question")).strip(),
                "options": [str(o).strip() for o in (q.get("options") or [])][:4],
                "answer": ans,
                "explanation": str(q.get("explanation") or "").strip(),
            }
        )
    return result


# ========================
# 3. 备考与备赛：AI 模拟评委答辩
# ========================


async def judge_defense_turn(
    conn: sqlite3.Connection,
    space_name: str,
    mode_type: str,
    context_summary: str,
    user_message: str | None = None,
    last_question: str = "",
    ask_hint: bool = False,
) -> dict[str, str]:
    """
    AI 扮演竞赛评委或面试考官：
    - ask_hint=True：针对当前评委问题给一条大白话破题思路；
    - user_message 为空：主动抛出一个犀利但有价值的追问；
    - user_message 非空：先点评学生刚才的回答，再顺势追问下一个问题。
    """
    profiles = select_candidate_profiles(conn, preferred_role="strong", require_vision=False)
    conn.commit()

    system_prompt = (
        "你是一位经验丰富、提问直击要害但讲解通俗的竞赛答辩评委/学习考官。"
        "请用自然流畅的大白话交流，严格输出合法 JSON。"
    )

    if ask_hint and last_question:
        user_prompt = f"""当前空间：{space_name}（模式：{mode_type}）
背景资料：{context_summary}
评委刚才问的问题：{last_question}

请给学生一条“大白话破题思路 + 可以直接拿来答的参考话术”。返回 JSON：
{{
  "feedback": "",
  "hint": "清晰实用的破题思路与建议话术",
  "next_question": "{last_question}"
}}"""
    elif user_message:
        user_prompt = f"""当前空间：{space_name}（模式：{mode_type}）
背景资料：{context_summary}
评委上一问：{last_question}
学生的回答：{user_message}

请先犀利且建设性地点评学生的回答（哪里答到点子上了、哪里还有漏洞），然后顺势给出下一个追问。返回 JSON：
{{
  "feedback": "对学生回答的简明点评与补强建议",
  "hint": "",
  "next_question": "下一个深入追问"
}}"""
    else:
        user_prompt = f"""当前空间：{space_name}（模式：{mode_type}）
背景资料：{context_summary}

请直接以评委口吻提出第 1 个最容易在比赛或答辩中被问住的核心追问（通俗直白、直戳痛点）。返回 JSON：
{{
  "feedback": "",
  "hint": "",
  "next_question": "评委的第 1 个追问"
}}"""

    raw = await call_llm_with_fallback(
        profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.45, scene="judge_defense"
    )
    parsed = extract_json_from_text(raw)
    if not isinstance(parsed, dict):
        return {"feedback": "", "hint": "", "next_question": str(raw)}
    return {
        "feedback": str(parsed.get("feedback") or "").strip(),
        "hint": str(parsed.get("hint") or "").strip(),
        "next_question": str(parsed.get("next_question") or last_question).strip(),
    }


# ========================
# 4. 方案 B：费曼教练 3 维体检
# ========================


async def feynman_coach_evaluate(
    conn: sqlite3.Connection,
    topic: str,
    context_notes: str = "",
    user_explanation: str | None = None,
) -> dict[str, Any]:
    """
    费曼学习法教练：
    - 若未传入 user_explanation：生成一个“AI 同桌好奇追问”，引导学生开口讲；
    - 若传入 user_explanation：给出 3 维体检评分（讲准了吗 / 逻辑连贯吗 / 例子贴切吗）、盲区提示与一张补漏闪卡。
    """
    profiles = select_candidate_profiles(conn, preferred_role="strong", require_vision=False)
    conn.commit()

    system_prompt = (
        "你是费曼学习法教练，语言必须亲切直白（ELI12），严格只输出合法 JSON 对象。"
    )

    if not user_explanation:
        user_prompt = f"""学生准备讲解的知识点：{topic}
参考笔记片段：{context_notes[:2000] or "（暂无关联笔记，按通用核心原理追问即可）"}

请扮演一个聪明但好奇的同桌，提一个让学生用大白话开始讲这个概念的问题。返回 JSON：
{{
  "prompt_question": "一句好奇追问"
}}"""
        raw = await call_llm_with_fallback(
            profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.4, scene="feynman_ask"
        )
        parsed = extract_json_from_text(raw)
        return {
            "prompt_question": str(
                (parsed.get("prompt_question") if isinstance(parsed, dict) else None)
                or f"假如我完全没学过《{topic}》，你能用生活里的例子给我讲明白它是干嘛的、怎么用吗？"
            )
        }

    user_prompt = f"""知识点：{topic}
参考笔记：{context_notes[:2500] or "（无）"}
学生用大白话的讲解如下：
\"\"\"
{user_explanation}
\"\"\"

请给这段讲解做一次 3 维体检并生成 1 张针对他盲区的补漏闪卡。返回严格 JSON：
{{
  "score_total": 85,
  "score_accuracy": 90,
  "score_logic": 84,
  "score_example": 75,
  "feedback": "先肯定他讲对的地方，再用温和的大白话指出漏掉的关键前提或可以补上的小例子",
  "gap_flashcard": {{
    "front": "针对学生讲解盲区的一道提问",
    "back": "清晰补漏答案",
    "tip": "一句话顺口溜"
  }}
}}"""

    raw = await call_llm_with_fallback(
        profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.3, scene="feynman_eval"
    )
    parsed = extract_json_from_text(raw)
    if not isinstance(parsed, dict):
        raise LLMError("费曼体检结果解析失败，请再提交一次。")

    return {
        "score_total": int(parsed.get("score_total") or 80),
        "score_accuracy": int(parsed.get("score_accuracy") or 80),
        "score_logic": int(parsed.get("score_logic") or 80),
        "score_example": int(parsed.get("score_example") or 75),
        "feedback": str(parsed.get("feedback") or "").strip(),
        "gap_flashcard": parsed.get("gap_flashcard") if isinstance(parsed.get("gap_flashcard"), dict) else None,
    }


# ========================
# 5. 方案 C：智能复习排期（AI + 无 Key 规则保底）
# ========================


async def generate_study_plan(
    conn: sqlite3.Connection,
    mode: str,
    context_data: dict[str, Any],
) -> dict[str, Any]:
    """
    结合今日课表空档、临近 DDL、到期闪卡与知识地图红点，生成今晚可执行的 2~4 个时间块。
    如果用户暂未配置 API Key 或 AI 调用失败，自动用本地确定性规则生成合理排期，保证功能永远可用。
    """
    is_rush = mode == "rush"
    target_hours = "3 小时（冲刺模式）" if is_rush else "1.5 小时（轻松保底）"

    if has_active_profile(conn):
        try:
            profiles = select_candidate_profiles(conn, preferred_role="fast", require_vision=False)
            conn.commit()
            system_prompt = "你是一个贴心的时间规划助手，擅长帮学生把晚上碎片时间排成可执行清单。严格只输出合法 JSON。"
            user_prompt = f"""请根据学生今天的真实状态，规划 {target_hours} 的晚间学习时间块（从今晚空闲时间开始，如 19:30 起）：
- 今日课表：{json.dumps(context_data.get("today_courses", []), ensure_ascii=False)}
- 7天内紧急大事：{json.dumps(context_data.get("urgent_events", []), ensure_ascii=False)}
- 今日到期需背闪卡数：{context_data.get("due_cards_count", 0)}
- 薄弱知识点红点：{json.dumps(context_data.get("weak_nodes", []), ensure_ascii=False)}

请返回 JSON：
{{
  "basis": "一句话说明为什么这么排（例如：已避开今晚课程，优先解决到期闪卡和临近比赛）",
  "blocks": [
    {{
      "time_range": "19:30 - 19:50",
      "title": "具体可执行任务",
      "subject": "所属科目或标签",
      "tag": "防遗忘优先 | 薄弱点补强 | 临近截止",
      "minutes": 25
    }}
  ]
}}"""
            raw = await call_llm_with_fallback(
                profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.3, scene="study_plan"
            )
            parsed = extract_json_from_text(raw)
            if isinstance(parsed, dict) and isinstance(parsed.get("blocks"), list) and parsed["blocks"]:
                return {
                    "basis": str(parsed.get("basis") or "已结合你的课表空档与轻重缓急排好"),
                    "blocks": parsed["blocks"][:5],
                    "source": "ai",
                }
        except Exception as exc:
            logger.warning("AI 智能排期失败，已回退本地规则排期：%s", exc)

    # 本地规则兜底排期：保证即使无 Key 或断网也能排出贴合当前真实数据的计划
    blocks: list[dict[str, Any]] = []
    due_cnt = int(context_data.get("due_cards_count") or 0)
    weak_nodes = context_data.get("weak_nodes") or []
    urgent_events = context_data.get("urgent_events") or []

    blocks.append(
        {
            "time_range": "19:30 - 19:55",
            "title": f"刷完今日 {max(due_cnt, 5)} 张记忆闪卡" if due_cnt > 0 else "回顾 1 篇核心知识笔记",
            "subject": "记忆闪卡",
            "tag": "防遗忘优先",
            "minutes": 25,
        }
    )

    if weak_nodes:
        top_node = weak_nodes[0]
        blocks.append(
            {
                "time_range": "20:05 - 20:50" if is_rush else "20:05 - 20:30",
                "title": f"补强薄弱点：《{top_node['name']}》（当前 {top_node['mastery']}%）",
                "subject": top_node.get("subject") or "薄弱专项",
                "tag": "薄弱点补强",
                "minutes": 45 if is_rush else 25,
            }
        )
    else:
        blocks.append(
            {
                "time_range": "20:05 - 20:30",
                "title": "找一篇重点笔记做 5 道考前自测",
                "subject": "自测巩固",
                "tag": "考前练手",
                "minutes": 25,
            }
        )

    if urgent_events:
        top_ev = urgent_events[0]
        blocks.append(
            {
                "time_range": "21:00 - 21:45" if is_rush else "20:40 - 21:05",
                "title": f"推进临近大事：{top_ev['title']}",
                "subject": "大事攻坚",
                "tag": f"剩 {top_ev.get('days_left', '?')} 天",
                "minutes": 45 if is_rush else 25,
            }
        )

    if is_rush and len(blocks) < 4:
        blocks.append(
            {
                "time_range": "21:55 - 22:20",
                "title": "复盘错题本并过一遍今天新记的要点",
                "subject": "每日复盘",
                "tag": "睡前巩固",
                "minutes": 25,
            }
        )

    return {
        "basis": f"已结合你今天课表空档、{due_cnt} 张待背闪卡与临近截止事项自动生成（{target_hours}）",
        "blocks": blocks,
        "source": "rule",
    }


# ========================
# 6. 方案 D：成绩单文字 / 截图批量识别
# ========================


async def parse_scores_from_text_or_image(
    conn: sqlite3.Connection,
    text: str | None = None,
    image_base64: str | None = None,
    image_mime: str | None = None,
) -> list[dict[str, Any]]:
    """从粘贴的成绩表格文字或教务成绩截图里，提取标准化成绩记录数组（暂不直接落库，供用户核对）。"""
    require_vision = bool(image_base64)
    profiles = select_candidate_profiles(conn, preferred_role="strong", require_vision=require_vision)
    conn.commit()

    today_str = date.today().isoformat()
    system_prompt = "你是一个高精度的成绩单结构化识别助手，严格只输出 JSON 数组（[...]）。"
    user_prompt = f"""今天日期：{today_str}。
请从提供的成绩单文字或截图中，识别出每一条考试/测验成绩，按以下 JSON 数组格式返回：
[
  {{
    "subject_name": "科目名称，如：高等数学",
    "exam_name": "考试名称，如：期中测验 / 2026秋期末（未写可填 期末考试）",
    "raw_score": 88.5,
    "full_score": 100,
    "exam_date": "YYYY-MM-DD（未写日期填 {today_str}）"
  }}
]
注意：只提取数值型成绩（如果是“优秀/良好/合格”，可分别折算为 92 / 82 / 72 并在 exam_name 里注明原等级）。"""

    if text:
        user_prompt += f"\n\n待识别成绩文本：\n\"\"\"\n{text}\n\"\"\""

    raw = await call_llm_with_fallback(
        profiles,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        image_base64=image_base64,
        image_mime=image_mime,
        temperature=0.1,
        scene="score_import",
    )
    parsed = extract_json_from_text(raw)
    if isinstance(parsed, dict) and "scores" in parsed:
        parsed = parsed["scores"]
    if not isinstance(parsed, list):
        return []

    cleaned: list[dict[str, Any]] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        subj = str(item.get("subject_name") or "").strip()
        if not subj:
            continue
        try:
            raw_score = float(item.get("raw_score", 0))
            full_score = max(1.0, float(item.get("full_score", 100)))
        except (TypeError, ValueError):
            continue
        cleaned.append(
            {
                "subject_name": subj[:40],
                "exam_name": str(item.get("exam_name") or "考试").strip()[:60],
                "raw_score": round(raw_score, 2),
                "full_score": round(full_score, 2),
                "exam_date": str(item.get("exam_date") or today_str).strip()[:10],
            }
        )
    return cleaned
