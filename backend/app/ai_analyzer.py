"""
ScholarPilot AI 智能解析引擎
负责两项核心任务：
1. 收集箱信息提炼：将杂乱的竞赛通知、学校政策、群聊天转发整理成“人话摘要 + 要点清单 + 日程 DDL”。
2. 课表识别：从粘贴的教务文本或课表截图中结构化提取每门课的星期、节次、时间、教室、周次。
"""

from datetime import date
import sqlite3
from typing import Any

from app.llm_client import call_llm_with_fallback, extract_json_from_text, select_candidate_profiles

WEEKDAY_CN_LIST = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


async def analyze_inbox_content(
    conn: sqlite3.Connection,
    title: str,
    raw_content: str,
    source_type: str,
) -> dict[str, Any]:
    """
    调用大模型深度整理一段日常信息/竞赛通知/学校政策。
    策略：竞赛和学校政策优先挑 strong（更聪明）模型，其余日常笔记优先挑 fast 模型。
    """
    preferred_role = "strong" if source_type in ("competition", "policy") else "fast"
    profiles = select_candidate_profiles(conn, preferred_role=preferred_role, require_vision=False)
    conn.commit()

    today = date.today()
    weekday_cn = WEEKDAY_CN_LIST[today.weekday()]

    system_prompt = (
        "你是用户的专属校园学业副驾驶（ScholarPilot）。"
        "你的任务是把用户丢进来的杂乱通知、竞赛公告、学校政策、群消息或日常笔记，提炼成一眼看懂的结构化信息。"
        "你必须严格只输出合法 JSON 对象，不要输出任何额外说明文字。"
    )

    user_prompt = f"""今天日期是 {today.isoformat()}（{weekday_cn}）。
如果原文出现“本周五”“下周三”“月底前”等相对日期，请结合今天日期准确换算成具体的 YYYY-MM-DD（有具体几点几分则写 YYYY-MM-DD HH:MM）。

信息来源类型：{source_type}
用户原标题（可为空）：{title or "（未填写，请帮我自动总结一个简洁标题）"}

原始文本内容如下：
\"\"\"
{raw_content}
\"\"\"

请严格按照以下 JSON 格式返回：
{{
  "refined_title": "10~25字以内清晰好懂的标题",
  "summary": "2~3句说人话的核心总结：讲清楚这是什么事、和学生有什么关系、具体要做什么",
  "category": "必须从以下五项中选一个：竞赛 | 学校政策 | 学习知识 | 日程通知 | 日常灵感",
  "key_points": [
    "提炼关键要求、报名条件、评审/加分细则、需提交材料或政策变化点，每条尽量精炼"
  ],
  "tags": ["标签1", "标签2", "标签3"],
  "extracted_events": [
    {{
      "title": "具体节点名称，如：挑战杯校赛提交申报书截止",
      "event_date": "YYYY-MM-DD 或 YYYY-MM-DD HH:MM",
      "category": "必须从以下五项中选一个：competition | exam | policy | homework | personal",
      "priority": "high | medium | low",
      "description": "该节点需要注意的细节或提交方式"
    }}
  ]
}}
注意：如果原文完全没有时间节点，extracted_events 返回空数组 []。"""

    raw_reply = await call_llm_with_fallback(profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.2, scene="inbox_analyze")
    parsed = extract_json_from_text(raw_reply)
    if not isinstance(parsed, dict):
        return {
            "refined_title": title or "未命名整理条目",
            "summary": str(parsed),
            "category": "日常灵感",
            "key_points": [],
            "tags": [],
            "extracted_events": [],
        }

    # 规范化各字段类型，防止模型偶尔漏掉字段导致后端报错
    allowed_categories = {"competition", "exam", "policy", "homework", "personal"}
    allowed_priorities = {"high", "medium", "low"}
    events_clean: list[dict[str, str]] = []
    for ev in parsed.get("extracted_events") or []:
        if not isinstance(ev, dict):
            continue
        ev_title = str(ev.get("title") or "").strip()
        ev_date = str(ev.get("event_date") or "").strip()
        if not ev_title or not ev_date:
            continue
        ev_cat = str(ev.get("category") or "competition").strip()
        if ev_cat not in allowed_categories:
            ev_cat = "personal"
        ev_prio = str(ev.get("priority") or "high").strip()
        if ev_prio not in allowed_priorities:
            ev_prio = "medium"
        events_clean.append(
            {
                "title": ev_title[:140],
                "event_date": ev_date[:20],
                "category": ev_cat,
                "priority": ev_prio,
                "description": str(ev.get("description") or "").strip()[:800],
            }
        )

    return {
        "refined_title": str(parsed.get("refined_title") or title or "整理条目").strip()[:140],
        "summary": str(parsed.get("summary") or "").strip(),
        "category": str(parsed.get("category") or "日常灵感").strip(),
        "key_points": [str(x).strip() for x in (parsed.get("key_points") or []) if str(x).strip()],
        "tags": [str(x).strip() for x in (parsed.get("tags") or []) if str(x).strip()][:8],
        "extracted_events": events_clean,
    }


async def parse_courses_from_text_or_image(
    conn: sqlite3.Connection,
    text: str | None = None,
    image_base64: str | None = None,
    image_mime: str | None = None,
) -> list[dict[str, Any]]:
    """
    让 AI 从粘贴的课表文字或上传的课表截图中提取标准课程 JSON 数组。
    默认返回候选列表给前端核对，确认后再批量写入数据库。
    """
    require_vision = bool(image_base64)
    profiles = select_candidate_profiles(conn, preferred_role="strong", require_vision=require_vision)
    conn.commit()

    system_prompt = (
        "你是一个高精度的高校课表结构化解析助手。"
        "你必须严格只输出一个 JSON 数组（[...]），不要包含任何 Markdown 说明或额外文字。"
    )

    user_prompt = """请从提供的课表信息中提取每一门课程的时间安排，严格按如下 JSON 数组格式返回：
[
  {
    "name": "课程名称",
    "teacher": "教师姓名（未知可留空字符串）",
    "location": "上课教室（未知可留空字符串）",
    "day_of_week": 1,
    "start_time": "08:00",
    "end_time": "09:35",
    "period_label": "1-2节",
    "start_week": 1,
    "end_week": 16,
    "week_type": "all",
    "note": ""
  }
]

转换规则：
1. day_of_week 必须是 1~7 的整数（1=周一，7=周日）。
2. 如果未写具体几点几分，只有“第1-2节 / 3-4节 / 5-6节 / 7-8节 / 9-10节”，按常规高校作息估算：
   1-2节 -> 08:00~09:35，3-4节 -> 09:55~11:30，5-6节 -> 13:30~15:05，7-8节 -> 15:25~17:00，9-10节 -> 18:30~20:05。
3. week_type 只能是 "all"（全周）、"odd"（单周）、"even"（双周）。
4. start_time 和 end_time 必须是 HH:MM 两位数格式（如 08:00）。"""

    if text:
        user_prompt += f"\n\n待解析的课表文本：\n\"\"\"\n{text}\n\"\"\""

    raw_reply = await call_llm_with_fallback(
        profiles,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        image_base64=image_base64,
        image_mime=image_mime,
        temperature=0.1,
        scene="schedule_import",
    )

    parsed = extract_json_from_text(raw_reply)
    if isinstance(parsed, dict) and "courses" in parsed:
        parsed = parsed["courses"]
    if not isinstance(parsed, list):
        return []

    palette = ["#4F46E5", "#0EA5E9", "#10B981", "#F59E0B", "#EC4899", "#8B5CF6", "#14B8A6"]
    cleaned: list[dict[str, Any]] = []
    for idx, item in enumerate(parsed):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        try:
            day = int(item.get("day_of_week", 1))
        except (TypeError, ValueError):
            day = 1
        day = min(max(day, 1), 7)

        try:
            sw = max(1, int(item.get("start_week", 1)))
        except (TypeError, ValueError):
            sw = 1
        try:
            ew = max(sw, min(30, int(item.get("end_week", 16))))
        except (TypeError, ValueError):
            ew = 16

        wtype = str(item.get("week_type") or "all").strip()
        if wtype not in ("all", "odd", "even"):
            wtype = "all"

        cleaned.append(
            {
                "name": name[:100],
                "teacher": str(item.get("teacher") or "").strip()[:60],
                "location": str(item.get("location") or "").strip()[:80],
                "day_of_week": day,
                "start_time": _normalize_hhmm(str(item.get("start_time") or "08:00"), "08:00"),
                "end_time": _normalize_hhmm(str(item.get("end_time") or "09:35"), "09:35"),
                "period_label": str(item.get("period_label") or "").strip()[:30],
                "start_week": sw,
                "end_week": ew,
                "week_type": wtype,
                "color": palette[idx % len(palette)],
                "note": str(item.get("note") or "").strip()[:300],
            }
        )
    return cleaned


def _normalize_hhmm(raw: str, fallback: str) -> str:
    """将 8:00 或 08:00:00 等时间写法规范成标准的 HH:MM。"""
    raw = raw.strip().replace("：", ":")
    parts = raw.split(":")
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        hh = min(max(int(parts[0]), 0), 23)
        mm = min(max(int(parts[1]), 0), 59)
        return f"{hh:02d}:{mm:02d}"
    return fallback
