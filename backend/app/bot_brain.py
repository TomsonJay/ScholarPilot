"""
ScholarPilot 阶段 3：AI 双向对话大脑
核心能力：
1. 无论从网页端还是微信端发来消息，统一接入用户已经在【设置】里配置的大模型 API Key；
2. 对话时自动读取 ScholarPilot 里的今日/明日课表、近期待办 DDL、到期闪卡和雷达监控源作为上下文；
3. 支持自然语言直接触发本地动作：记日程（add_event）、存暂存箱（add_inbox）、写笔记（add_note）、
   查课表（query_schedule）、查 A 股实时行情（query_stock）、AI 寻源并盯网站（discover_radar / add_radar）。
"""

from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
import json
import re
import sqlite3
from typing import Any

from app.config import NOTES_DIR
from app.database import db_session, now_iso
from app.llm_client import (
    LLMError,
    call_llm_with_fallback,
    extract_json_from_text,
    has_active_profile,
    select_candidate_profiles,
    stream_llm,
)
from app.logger import get_logger
from app.radar_engine import (
    calc_next_check_at,
    discover_sources_with_ai,
    fetch_stock_quotes,
    find_duplicate_radar_source,
    run_radar_check,
)
from app.search_engine import search_notes_for_rag, upsert_search_doc
from app.security import validate_external_url
from app.skill_runner import execute_api_skill
from app.study_coach import sync_weakness_to_knowledge_nodes
from app.utils import (
    WEEKDAY_CN,
    calc_current_week,
    course_matches_week,
    enrich_event_row,
    get_app_settings_map,
)

logger = get_logger("bot_brain")

# 只读检索类动作：用于 2 步轻量 ReAct 判断是否需要让大模型基于工具结果做二次归纳回复
_READ_ACTIONS = {
    "search_notes",
    "query_wrongs",
    "query_stock",
    "query_schedule",
    "call_api_skill",
    "discover_radar",
}


def _slugify(title: str) -> str:
    """将笔记标题清洗为安全的 Windows 文件名。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", title).strip(" .")
    return cleaned[:50] or "助手速记"


def _build_live_context(conn: sqlite3.Connection) -> dict[str, Any]:
    """实时组装当前日期、周次、今明两日课表、近期 DDL、闪卡数与雷达源，供大模型随时回答。"""
    settings = get_app_settings_map(conn)
    semester_start = settings.get("semester_start_date", "")
    today = date.today()
    tomorrow = today + timedelta(days=1)
    today_week = calc_current_week(semester_start, today)
    tomorrow_week = calc_current_week(semester_start, tomorrow)

    def _get_day_courses(target_day: date, week_num: int) -> list[dict[str, Any]]:
        wd = target_day.weekday() + 1
        rows = conn.execute(
            "SELECT name, teacher, location, start_time, end_time, start_week, end_week, week_type FROM courses WHERE day_of_week = ? ORDER BY start_time ASC",
            (wd,),
        ).fetchall()
        return [dict(r) for r in rows if course_matches_week(dict(r), week_num)]

    today_courses = _get_day_courses(today, today_week)
    tomorrow_courses = _get_day_courses(tomorrow, tomorrow_week)

    ev_rows = conn.execute(
        "SELECT id, title, category, event_date, priority, status FROM events WHERE status = 'todo' ORDER BY event_date ASC LIMIT 12"
    ).fetchall()
    upcoming_events = [enrich_event_row(r) for r in ev_rows if enrich_event_row(r)["days_left"] <= 14]

    due_cards = conn.execute(
        "SELECT COUNT(*) FROM flashcards WHERE due_date <= ?", (today.isoformat(),)
    ).fetchone()[0]

    radar_rows = conn.execute(
        "SELECT id, name, monitor_type, url, is_enabled FROM radar_sources ORDER BY id DESC LIMIT 12"
    ).fetchall()
    radars = [dict(r) for r in radar_rows]

    # 阶段 4：打通全站上下文（红灯薄弱点、待复盘错题、最近成绩、已启用乐高 API 技能）
    weak_nodes = [
        dict(r)
        for r in conn.execute(
            "SELECT subject, name, mastery FROM knowledge_nodes WHERE mastery < 60 ORDER BY mastery ASC LIMIT 5"
        ).fetchall()
    ]
    todo_wrongs = [
        dict(r)
        for r in conn.execute(
            "SELECT id, subject, question, correct_answer FROM wrong_questions WHERE status = 'todo' ORDER BY id DESC LIMIT 5"
        ).fetchall()
    ]
    todo_wrongs_total = conn.execute("SELECT COUNT(*) FROM wrong_questions WHERE status = 'todo'").fetchone()[0]
    recent_scores = [
        dict(r)
        for r in conn.execute(
            "SELECT subject_name, exam_name, percent_score, exam_date FROM exam_scores ORDER BY exam_date DESC, id DESC LIMIT 5"
        ).fetchall()
    ]
    skill_rows = conn.execute(
        "SELECT id, skill_key, name, description, params_schema_json FROM custom_api_skills WHERE is_enabled = 1 ORDER BY id ASC"
    ).fetchall()
    enabled_skills = []
    for sr in skill_rows:
        sd = dict(sr)
        try:
            sd["params_schema"] = json.loads(sd.pop("params_schema_json") or "[]")
        except json.JSONDecodeError:
            sd["params_schema"] = []
        enabled_skills.append(sd)

    return {
        "today_date": today.isoformat(),
        "weekday_cn": WEEKDAY_CN[today.weekday()],
        "current_week": today_week,
        "today_courses": today_courses,
        "tomorrow_date": tomorrow.isoformat(),
        "tomorrow_weekday_cn": WEEKDAY_CN[tomorrow.weekday()],
        "tomorrow_courses": tomorrow_courses,
        "upcoming_events": [
            {
                "title": e["title"],
                "event_date": e["event_date"],
                "days_left": e["days_left"],
                "category": e["category"],
            }
            for e in upcoming_events
        ],
        "due_cards_count": due_cards,
        "radar_sources": radars,
        "weak_nodes": weak_nodes,
        "todo_wrongs": todo_wrongs,
        "todo_wrongs_total": todo_wrongs_total,
        "recent_scores": recent_scores,
        "enabled_skills": enabled_skills,
        "bot_name": settings.get("bot_name", "AI 助手") or "AI 助手",
        "bot_persona": settings.get("bot_persona", ""),
    }


def _format_courses_text(label: str, courses: list[dict[str, Any]]) -> str:
    """将课程列表格式化为清爽的自然语言清单。"""
    if not courses:
        return f"{label}没有排课，可以自由安排学习或休息！"
    lines = [
        f"• {c['start_time']}-{c['end_time']} 《{c['name']}》"
        + (f"（{c['location']}）" if c.get("location") else "")
        for c in courses
    ]
    return f"{label}共有 {len(courses)} 节课：\n" + "\n".join(lines)


async def _execute_bot_actions(
    conn: sqlite3.Connection,
    actions: list[dict[str, Any]],
    user_text: str,
    context: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    执行大模型规划出的结构化动作，并返回：
    - executed：用于前端展示的可点击执行回执卡片列表
    - extra_notes：需要追加进最终回复文本中的实时查询结果（如实时股价、寻源候选等）
    """
    executed: list[dict[str, Any]] = []
    extra_notes: list[str] = []
    ts = now_iso()

    for act in actions[:4]:
        if not isinstance(act, dict):
            continue
        act_type = str(act.get("type") or "").strip()

        try:
            if act_type == "add_event":
                title = str(act.get("title") or "").strip()[:140]
                event_date = str(act.get("event_date") or context["today_date"]).strip()[:20]
                category = act.get("category") if act.get("category") in ("competition", "exam", "policy", "homework", "personal") else "personal"
                priority = act.get("priority") if act.get("priority") in ("high", "medium", "low") else "medium"
                desc = str(act.get("description") or f"由对话自动记录：{user_text}")[:800]
                if not title:
                    continue
                cur = conn.execute(
                    """
                    INSERT INTO events (title, category, event_date, priority, description, status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, 'todo', ?, ?)
                    """,
                    (title, category, event_date, priority, desc, ts, ts),
                )
                upsert_search_doc(
                    conn,
                    "events",
                    int(cur.lastrowid),
                    title,
                    f"{desc}\n{category} {event_date}",
                    meta=f"{event_date} · 待办",
                )
                conn.commit()
                executed.append(
                    {
                        "type": "add_event",
                        "status": "ok",
                        "summary": f"已加入大事日程：《{title}》（{event_date}）",
                        "target_tab": "events",
                        "record_id": cur.lastrowid,
                    }
                )

            elif act_type == "add_inbox":
                title = str(act.get("title") or user_text[:28]).strip()[:140]
                raw_content = str(act.get("content") or user_text).strip()
                summary = str(act.get("summary") or raw_content[:120]).strip()
                cur = conn.execute(
                    """
                    INSERT INTO inbox_items (
                        title, raw_content, source_type, ai_status, ai_summary,
                        ai_category, tags_json, created_at, updated_at
                    ) VALUES (?, ?, 'bot', 'done', ?, '日常灵感', ?, ?, ?)
                    """,
                    (title, raw_content, summary, json.dumps([context["bot_name"], "对话记录"], ensure_ascii=False), ts, ts),
                )
                upsert_search_doc(
                    conn,
                    "inbox",
                    int(cur.lastrowid),
                    title,
                    f"{summary}\n{raw_content}",
                    meta="日常灵感",
                )
                conn.commit()
                executed.append(
                    {
                        "type": "add_inbox",
                        "status": "ok",
                        "summary": f"已保存到消息暂存箱：《{title}》",
                        "target_tab": "inbox",
                        "record_id": cur.lastrowid,
                    }
                )

            elif act_type == "add_note":
                title = str(act.get("title") or "对话速记").strip()[:110]
                subject = str(act.get("subject") or "随手笔记").strip()[:40]
                body = str(act.get("content") or user_text).strip()
                summary = str(act.get("summary") or body[:100]).strip()
                filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{_slugify(title)}.md"
                file_path = NOTES_DIR / filename
                safe_title = title.replace('"', "'")
                md_text = (
                    f"---\ntitle: \"{safe_title}\"\n"
                    f"subject: \"{subject}\"\ndomain_mode: \"general\"\n"
                    f"tags: [{subject}, {context['bot_name']}]\ncreated_at: \"{ts}\"\n---\n\n"
                    f"# {title}\n\n> **一句话摘要**：{summary}\n\n{body}\n"
                )
                file_path.write_text(md_text, encoding="utf-8")
                cur = conn.execute(
                    """
                    INSERT INTO notes (title, file_path, domain_mode, tags_json, summary, subject, created_at, updated_at)
                    VALUES (?, ?, 'general', ?, ?, ?, ?, ?)
                    """,
                    (title, file_path.name, json.dumps([subject, context["bot_name"]], ensure_ascii=False), summary, subject, ts, ts),
                )
                upsert_search_doc(
                    conn,
                    "notes",
                    int(cur.lastrowid),
                    title,
                    f"{summary}\n{subject}\n{body}",
                    meta=subject,
                )
                conn.commit()
                executed.append(
                    {
                        "type": "add_note",
                        "status": "ok",
                        "summary": f"已生成 D 盘知识笔记：《{title}》",
                        "target_tab": "notes",
                        "record_id": cur.lastrowid,
                    }
                )

            elif act_type == "query_stock":
                q_stock = str(act.get("query") or user_text).strip()
                conn.commit()
                quotes = await fetch_stock_quotes(q_stock)
                if quotes:
                    lines = [
                        f"• {q['name']}（{q['full_code']}）：现价 {q['price']:.2f}，涨跌 {q['change']:+.2f}（{q['change_pct']:+.2f}%），最高 {q['high']:.2f} / 最低 {q['low']:.2f}"
                        for q in quotes
                    ]
                    extra_notes.append("📈 实时行情数据：\n" + "\n".join(lines))
                    executed.append(
                        {
                            "type": "query_stock",
                            "status": "ok",
                            "summary": f"已查询 {len(quotes)} 只标的实时行情",
                            "target_tab": "radar",
                            "record_id": None,
                        }
                    )
                else:
                    extra_notes.append("📈 暂未匹配到对应的 A 股代码，你可以直接告诉我股票代码（如 600519）或全称。")

            elif act_type == "query_schedule":
                day_scope = str(act.get("day") or "today")
                if day_scope == "tomorrow":
                    extra_notes.append(_format_courses_text(f"明天（{context['tomorrow_weekday_cn']}）", context["tomorrow_courses"]))
                else:
                    extra_notes.append(_format_courses_text(f"今天（{context['weekday_cn']}）", context["today_courses"]))

            elif act_type == "add_radar":
                name = str(act.get("name") or "自定义监控").strip()[:80]
                url = str(act.get("url") or "").strip()
                if not url:
                    continue
                mtype = act.get("monitor_type") if act.get("monitor_type") in ("list", "page", "rss", "stock") else "list"
                if mtype != "stock":
                    url = validate_external_url(url)
                dup = find_duplicate_radar_source(conn, url, mtype)
                if dup:
                    executed.append(
                        {
                            "type": "add_radar",
                            "status": "ok",
                            "summary": f"《{dup['name']}》已在情报雷达监控中，无需重复添加",
                            "target_tab": "radar",
                            "record_id": dup["id"],
                        }
                    )
                    continue
                engine = act.get("fetch_engine") if act.get("fetch_engine") in ("auto", "fast", "browser") else "auto"
                interval_min = max(5, min(129600, int(act.get("interval_minutes") or 1440)))
                kw_inc = str(act.get("keywords_include") or "")
                next_at = calc_next_check_at("interval", interval_min, "[]")
                cur = conn.execute(
                    """
                    INSERT INTO radar_sources (
                        name, url, monitor_type, fetch_engine, keywords_include,
                        schedule_type, interval_minutes, next_check_at, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 'interval', ?, ?, ?, ?)
                    """,
                    (name, url, mtype, engine, kw_inc, interval_min, next_at, ts, ts),
                )
                conn.commit()
                new_sid = cur.lastrowid
                # 尝试立即建立基线（不阻塞失败）
                try:
                    if new_sid is not None:
                        await run_radar_check(int(new_sid), manual=True)
                except Exception:
                    pass
                executed.append(
                    {
                        "type": "add_radar",
                        "status": "ok",
                        "summary": f"已加入情报雷达：《{name}》（每 {interval_min} 分钟）",
                        "target_tab": "radar",
                        "record_id": new_sid,
                    }
                )

            elif act_type == "discover_radar":
                q_topic = str(act.get("query") or user_text).strip()
                auto_add = bool(act.get("auto_add", False))
                conn.commit()
                disc = await discover_sources_with_ai(conn, q_topic)
                suggestions = disc.get("suggestions") or []
                if suggestions:
                    if auto_add:
                        best = suggestions[0]
                        dup = find_duplicate_radar_source(conn, best["url"], best["monitor_type"])
                        if dup:
                            executed.append(
                                {
                                    "type": "add_radar",
                                    "status": "ok",
                                    "summary": f"《{dup['name']}》已在情报雷达监控中，无需重复添加",
                                    "target_tab": "radar",
                                    "record_id": dup["id"],
                                }
                            )
                            extra_notes.append(f"🛰️ 《{dup['name']}》已经在你的监控列表里了，直接帮你跳过重复添加～")
                            continue
                        interval_min = max(5, int(best.get("interval_minutes") or 60))
                        next_at = calc_next_check_at("interval", interval_min, "[]")
                        cur = conn.execute(
                            """
                            INSERT INTO radar_sources (
                                name, url, monitor_type, fetch_engine, keywords_include,
                                stock_alert_pct, schedule_type, interval_minutes, next_check_at, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, 'interval', ?, ?, ?, ?)
                            """,
                            (
                                best["name"],
                                best["url"],
                                best["monitor_type"],
                                best["fetch_engine"],
                                best.get("keywords_include", ""),
                                float(best.get("stock_alert_pct") or 0.0),
                                interval_min,
                                next_at,
                                ts,
                                ts,
                            ),
                        )
                        conn.commit()
                        new_sid = cur.lastrowid
                        try:
                            if new_sid is not None:
                                await run_radar_check(int(new_sid), manual=True)
                        except Exception:
                            pass
                        executed.append(
                            {
                                "type": "add_radar",
                                "status": "ok",
                                "summary": f"已自动寻源并盯上：《{best['name']}》",
                                "target_tab": "radar",
                                "record_id": new_sid,
                            }
                        )
                        extra_notes.append(f"🛰️ 已为你找到并添加监控：\n• 名称：{best['name']}\n• 来源：{best['url']}\n• 理由：{best.get('reason', '')}")
                    else:
                        cand_lines = [
                            f"{i}. {s['name']}\n   地址：{s['url']}\n   说明：{s.get('reason', '')}"
                            for i, s in enumerate(suggestions[:3], 1)
                        ]
                        extra_notes.append(
                            "🔍 我帮你找到了这些靠谱的信息源（回复“就盯第一个”或在「情报雷达」页点一键加入即可）：\n"
                            + "\n".join(cand_lines)
                        )
                else:
                    extra_notes.append("🔍 暂时没搜索到可直接抓取的公开网址，你可以在「情报雷达」页直接粘贴目标官网链接～")

            # ===== 阶段 4 新增：跨模块动作 + 乐高 API 技能调用 =====
            elif act_type == "search_notes":
                q_note = str(act.get("query") or user_text).strip()
                subj_note = str(act.get("subject") or "").strip()
                matched_notes = search_notes_for_rag(conn, query=q_note, subject=subj_note, limit=3)
                if matched_notes and any(m.get("score", 0) > 0 for m in matched_notes):
                    blocks = [
                        f"• 《{m['title']}》（{m['subject']}）：\n  {(m.get('summary') or m.get('content', ''))[:220]}"
                        for m in matched_notes
                        if m.get("score", 0) > 0
                    ]
                    extra_notes.append("📖 我帮你从 D 盘笔记里翻到了相关内容：\n" + "\n".join(blocks))
                    executed.append(
                        {
                            "type": "search_notes",
                            "status": "ok",
                            "summary": f"已检索知识笔记（命中 {len(blocks)} 篇）",
                            "target_tab": "notes",
                            "record_id": matched_notes[0].get("id"),
                        }
                    )
                else:
                    extra_notes.append("📖 翻了一遍 D 盘笔记，暂时还没找到直接匹配的记录，可以先把资料丢进「资料消化炉」哦。")

            elif act_type == "query_wrongs":
                subj_wq = str(act.get("subject") or "").strip()
                if subj_wq:
                    wq_rows = conn.execute(
                        "SELECT id, subject, question, correct_answer, explanation FROM wrong_questions WHERE status = 'todo' AND TRIM(subject) = TRIM(?) ORDER BY id DESC LIMIT 5",
                        (subj_wq,),
                    ).fetchall()
                else:
                    wq_rows = conn.execute(
                        "SELECT id, subject, question, correct_answer, explanation FROM wrong_questions WHERE status = 'todo' ORDER BY id DESC LIMIT 5"
                    ).fetchall()
                if wq_rows:
                    lines = [
                        f"• [{r['subject']}] {r['question'][:70]}（正解：{r['correct_answer']}）"
                        for r in wq_rows
                    ]
                    extra_notes.append("🩺 待复盘错题重点：\n" + "\n".join(lines))
                else:
                    extra_notes.append("🩺 错题本里目前没有待复盘的错题，保持得超棒！")
                executed.append(
                    {
                        "type": "query_wrongs",
                        "status": "ok",
                        "summary": f"已查看错题本（当前展示 {len(wq_rows)} 道待复盘）",
                        "target_tab": "flashcards",
                        "record_id": None,
                    }
                )

            elif act_type == "drill_flashcard":
                subj_fc = str(act.get("subject") or "").strip()
                cnt = max(1, min(5, int(act.get("count") or 3)))
                today_iso = date.today().isoformat()
                if subj_fc:
                    fc_rows = conn.execute(
                        "SELECT id, subject, front, back, tip FROM flashcards WHERE TRIM(subject) = TRIM(?) ORDER BY CASE WHEN due_date <= ? THEN 0 ELSE 1 END, lapses DESC, id ASC LIMIT ?",
                        (subj_fc, today_iso, cnt),
                    ).fetchall()
                else:
                    fc_rows = conn.execute(
                        "SELECT id, subject, front, back, tip FROM flashcards ORDER BY CASE WHEN due_date <= ? THEN 0 ELSE 1 END, lapses DESC, id ASC LIMIT ?",
                        (today_iso, cnt),
                    ).fetchall()
                if fc_rows:
                    cards_txt = []
                    for idx, fc in enumerate(fc_rows, 1):
                        tip_str = f"（口诀：{fc['tip']}）" if fc["tip"] else ""
                        cards_txt.append(f"{idx}. 【{fc['subject']}】问：{fc['front']}\n   参考答案：{fc['back']}{tip_str}")
                    extra_notes.append("⚡ 随身抽背闪卡：\n" + "\n".join(cards_txt))
                    executed.append(
                        {
                            "type": "drill_flashcard",
                            "status": "ok",
                            "summary": f"已为你抽出 {len(fc_rows)} 张闪卡练习",
                            "target_tab": "flashcards",
                            "record_id": fc_rows[0]["id"],
                        }
                    )
                else:
                    extra_notes.append("⚡ 闪卡库里目前还是空的，去「知识笔记」或「资料消化炉」一键生成几张吧！")

            elif act_type == "add_wrong_question":
                subj_w = str(act.get("subject") or "综合").strip()[:40]
                q_text = str(act.get("question") or user_text).strip()
                ans = str(act.get("correct_answer") or "见解析").strip()[:20]
                exp = str(act.get("explanation") or "").strip()
                if q_text:
                    cur = conn.execute(
                        """
                        INSERT INTO wrong_questions (subject, question, options_json, correct_answer, user_answer, explanation, status, created_at)
                        VALUES (?, ?, '[]', ?, '', ?, 'todo', ?)
                        """,
                        (subj_w, q_text, ans, exp, ts),
                    )
                    upsert_search_doc(
                        conn,
                        "wrong_questions",
                        int(cur.lastrowid),
                        q_text,
                        f"{exp}\n正确答案：{ans}",
                        meta=f"{subj_w} · 待复盘",
                    )
                    sync_weakness_to_knowledge_nodes(conn, subj_w, delta=-8)
                    conn.commit()
                    executed.append(
                        {
                            "type": "add_wrong_question",
                            "status": "ok",
                            "summary": f"已收入错题本（{subj_w}）并点亮预警",
                            "target_tab": "flashcards",
                            "record_id": cur.lastrowid,
                        }
                    )

            elif act_type == "generate_exam_word":
                from app.exam_docx import save_exam_docx_pair
                from app.studio_engine import create_tool_from_blueprint, plan_exam_blueprint, serialize_tool_detail

                topic = str(act.get("topic") or user_text).strip()[:80]
                allow_web = bool(act.get("allow_web_search", False))
                extra_req = str(act.get("extra_requirements") or "").strip()[:300]
                conn.commit()
                bp = await plan_exam_blueprint(conn, topic, allow_web_search=allow_web, extra_requirements=extra_req)
                tool_id = await create_tool_from_blueprint(conn, bp)
                conn.commit()
                tool_row = conn.execute("SELECT * FROM studio_tools WHERE id = ?", (tool_id,)).fetchone()
                detail = serialize_tool_detail(conn, tool_row)
                if any(not it.get("loaded") for it in detail["items"]):
                    extra_notes.append("卷中尚有未加载的题目，请回原画布补齐后再导出。")
                    continue
                saved = save_exam_docx_pair(detail)
                loaded_cnt = sum(1 for it in detail["items"] if it.get("loaded"))
                extra_notes.append(
                    f"📄 已为你生成模拟卷《{detail['title']}》（首批 {loaded_cnt}/{len(detail['items'])} 题已就绪）：\n"
                    f"• 试卷已保存：{saved['paper_path']}\n"
                    f"• 答案已保存：{saved['answers_path']}\n"
                    f"直接点击下方「下载 Word 试卷 / 下载 Word 答案」即可打印练习，也可点卡片进入「学习画布」在线模考！"
                )
                executed.append(
                    {
                        "type": "generate_exam_word",
                        "status": "ok",
                        "summary": f"已生成《{detail['title']}》及 Word 试卷/答案",
                        "target_tab": "studio",
                        "record_id": tool_id,
                    }
                )

            elif act_type == "call_api_skill":
                s_key = str(act.get("skill_key") or "").strip()
                s_params = act.get("params") if isinstance(act.get("params"), dict) else {}
                sk_row = conn.execute(
                    "SELECT * FROM custom_api_skills WHERE skill_key = ? AND is_enabled = 1 LIMIT 1",
                    (s_key,),
                ).fetchone()
                if not sk_row:
                    extra_notes.append(f"🔌 未找到已启用的乐高 API 技能「{s_key}」。")
                else:
                    res = await execute_api_skill(conn, dict(sk_row), s_params)
                    conn.commit()
                    if res["ok"]:
                        extra_notes.append(res["summary"])
                        executed.append(
                            {
                                "type": "call_api_skill",
                                "status": "ok",
                                "summary": f"已调用技能：{sk_row['name']}（{res['latency_ms']}ms）",
                                "target_tab": "bot",
                                "record_id": sk_row["id"],
                            }
                        )
                    else:
                        extra_notes.append(f"🔌 技能「{sk_row['name']}」调用失败：{res['error']}")
                        executed.append(
                            {
                                "type": "call_api_skill",
                                "status": "error",
                                "summary": f"技能调用失败：{res['error']}",
                                "target_tab": "bot",
                                "record_id": sk_row["id"],
                            }
                        )
        except Exception as act_exc:
            logger.warning("机器人动作执行失败（type=%s）：%s", act_type, act_exc)
            executed.append(
                {
                    "type": act_type,
                    "status": "error",
                    "summary": f"动作执行遇到问题：{act_exc}",
                    "target_tab": "bot",
                    "record_id": None,
                }
            )

    return executed, extra_notes


def _build_bot_system_prompt(context: dict[str, Any]) -> str:
    """组装机器人核心系统提示词（支持 13 种本地动作与 2 步 ReAct 先查后答）。"""
    skills_summary = [
        {
            "skill_key": s["skill_key"],
            "name": s["name"],
            "description": s["description"],
            "params": [p.get("name") for p in (s.get("params_schema") or []) if isinstance(p, dict)],
        }
        for s in context["enabled_skills"]
    ]
    return f"""{context['bot_persona']}

当前实时学业上下文：
- 今天：{context['today_date']}（{context['weekday_cn']}，第 {context['current_week']} 教学周）
- 今日课表：{json.dumps(context['today_courses'], ensure_ascii=False)}
- 明日课表（{context['tomorrow_date']}）：{json.dumps(context['tomorrow_courses'], ensure_ascii=False)}
- 近期未完成大事 DDL：{json.dumps(context['upcoming_events'], ensure_ascii=False)}
- 今日到期记忆闪卡：{context['due_cards_count']} 张
- 知识地图红灯薄弱点：{json.dumps(context['weak_nodes'], ensure_ascii=False)}
- 待复盘错题（共 {context['todo_wrongs_total']} 道）：{json.dumps(context['todo_wrongs'], ensure_ascii=False)}
- 最近考试成绩：{json.dumps(context['recent_scores'], ensure_ascii=False)}
- 已配置情报雷达：{json.dumps(context['radar_sources'], ensure_ascii=False)}
- 已启用的乐高外部 API 技能：{json.dumps(skills_summary, ensure_ascii=False)}

当用户想要：
1. 记录待办/截止日/作业/考试提醒 -> action: {{"type": "add_event", "title": "...", "event_date": "YYYY-MM-DD 或 YYYY-MM-DD HH:MM", "category": "competition|exam|policy|homework|personal", "priority": "high|medium|low", "description": "..."}}
2. 保存一段通知/备忘/灵感 -> action: {{"type": "add_inbox", "title": "...", "content": "...", "summary": "..."}}
3. 整理成正式学习笔记 -> action: {{"type": "add_note", "title": "...", "subject": "...", "content": "Markdown正文", "summary": "..."}}
4. 查询今日/明日课表 -> action: {{"type": "query_schedule", "day": "today|tomorrow"}}
5. 查询 A 股股价/大盘行情 -> action: {{"type": "query_stock", "query": "股票代码或名称，如 上证指数,贵州茅台"}}
6. 根据话题找网址并准备盯梢 -> action: {{"type": "discover_radar", "query": "...", "auto_add": true或false}}
7. 用户明确给出了网址要加入监控 -> action: {{"type": "add_radar", "name": "...", "url": "https://...", "monitor_type": "list|page|rss|stock", "fetch_engine": "auto|fast|browser", "interval_minutes": 1440, "keywords_include": ""}}
8. 翻查自己的学习笔记找答案 -> action: {{"type": "search_notes", "query": "搜索词", "subject": ""}}
9. 查看待复盘错题或薄弱知识点 -> action: {{"type": "query_wrongs", "subject": ""}}
10. 抽背几张记忆闪卡 -> action: {{"type": "drill_flashcard", "subject": "", "count": 2}}
11. 用户发了一道错题并让你收进错题本 -> action: {{"type": "add_wrong_question", "subject": "科目", "question": "题干", "correct_answer": "正确答案", "explanation": "大白话解析"}}
12. 需要调用已启用的乐高 API 技能（如查天气 weather_open_meteo、查维基词条 wiki_summary 等） -> action: {{"type": "call_api_skill", "skill_key": "...", "params": {{"参数名": "参数值"}}}}
13. 用户想出一套模拟卷、练习卷或导出可打印 Word 试卷与答案 -> action: {{"type": "generate_exam_word", "topic": "考试名称或科目范围", "allow_web_search": true或false, "extra_requirements": "题量/时长/章节范围等要求（仅在用户允许或明确要求联网查真题样式时 allow_web_search 才设为 true）"}}

请务必严格返回一个 JSON 对象（不要输出多余前缀）：
{{
  "reply": "给用户的自然、活泼、说人话（ELI12）回复；如果用户附带了题目图片，请直接在这里分步讲透解法与防坑点",
  "actions": [],
  "need_followup": false
}}
注意：
- 如果只是普通聊天或问答，actions 传空数组 [] 即可；
- 如果你需要先查看工具查出来的内容（如翻笔记、查错题、查天气/维基百科、查行情）再结合结果给用户做总结或继续下一步动作，请将 "need_followup" 设为 true。"""


async def _run_offline_bot_fallback(
    effective_text: str,
    has_image: bool,
    context: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    """未配置大模型 API Key 时的本地离线直连兜底能力。"""
    bot_name = context["bot_name"]
    lower_q = effective_text.lower()
    executed_actions: list[dict[str, Any]] = []

    if has_image:
        reply_text = f"我是{bot_name}！收到你的图片啦，但目前还没配置支持识图的大模型 Key，请去「AI 引擎与设置」配好 Gemini 或 DeepSeek 识图模型哦～"
    elif any(k in effective_text for k in ("日程表", "课表", "有什么课", "上课")):
        reply_text = _format_courses_text(f"今天（{context['weekday_cn']}）", context["today_courses"])
    elif any(k in effective_text for k in ("错题", "红灯", "薄弱")):
        with db_session() as conn:
            executed_actions, extra = await _execute_bot_actions(conn, [{"type": "query_wrongs"}], effective_text, context)
        reply_text = "\n\n".join(extra) if extra else "当前没有待复盘错题。"
    elif any(k in effective_text for k in ("闪卡", "抽背", "背卡")):
        with db_session() as conn:
            executed_actions, extra = await _execute_bot_actions(conn, [{"type": "drill_flashcard", "count": 2}], effective_text, context)
        reply_text = "\n\n".join(extra) if extra else "闪卡库暂无卡片。"
    elif "天气" in effective_text:
        city_guess = "杭州"
        for c_name in ("杭州", "北京", "上海", "广州", "深圳", "成都", "南京", "武汉", "西安", "重庆", "天津", "苏州", "长沙", "厦门"):
            if c_name in effective_text:
                city_guess = c_name
                break
        with db_session() as conn:
            executed_actions, extra = await _execute_bot_actions(
                conn,
                [{"type": "call_api_skill", "skill_key": "weather_open_meteo", "params": {"city": city_guess}}],
                effective_text,
                context,
            )
        reply_text = "\n\n".join(extra) if extra else "天气查询暂时不可用。"
    elif any(k in effective_text for k in ("模拟卷", "模拟考", "word试卷", "Word试卷", "出卷", "出套卷", "打印试卷")):
        with db_session() as conn:
            executed_actions, extra = await _execute_bot_actions(
                conn,
                [{"type": "generate_exam_word", "topic": effective_text, "allow_web_search": False}],
                effective_text,
                context,
            )
        reply_text = "\n\n".join(extra) if extra else "已为你生成本地模拟卷与 Word 试卷！"
    elif any(k in lower_q for k in ("股价", "股票", "a股", "大盘", "茅台", "上证")):
        quotes = await fetch_stock_quotes(effective_text)
        if quotes:
            reply_text = "📈 实时行情：\n" + "\n".join(
                f"• {q['name']}：{q['price']:.2f}（{q['change_pct']:+.2f}%）" for q in quotes
            )
        else:
            reply_text = f"我是{bot_name}～ 目前工作台还没有配置大模型 API Key，请先去「AI 引擎与设置」配好 Key，我就能陪你自由聊天并自动整理日程啦！"
    else:
        reply_text = f"我是{bot_name}！你还没有配置大模型 API Key，暂时无法调用 AI 思考。请先去「AI 引擎与设置」填好 DeepSeek / Gemini Key 哦～"

    return reply_text, executed_actions


def _should_run_followup(
    parsed_obj: dict[str, Any],
    planned_actions: list[Any],
    extra_notes: list[str],
    round1_reply: str,
) -> bool:
    """判断是否满足 2 步轻量 ReAct 的二次归纳条件（仅当 Round 1 执行了只读检索动作且有产出时）。"""
    if not extra_notes or not planned_actions:
        return False
    has_read_act = any(
        isinstance(a, dict) and str(a.get("type") or "").strip() in _READ_ACTIONS
        for a in planned_actions
    )
    if not has_read_act:
        return False
    if bool(parsed_obj.get("need_followup")):
        return True
    if not round1_reply or len(round1_reply) < 8:
        return True
    return False


async def _run_react_round2(
    profiles: list[dict[str, Any]],
    system_prompt: str,
    user_prompt: str,
    extra_notes: list[str],
    effective_text: str,
    context: dict[str, Any],
) -> tuple[str, list[dict[str, Any]], list[str]]:
    """
    2 步 ReAct 第二轮：将第一轮工具检索结果喂给大模型进行综合归纳，并允许顺手触发写库动作。
    """
    obs_text = "\n\n".join(extra_notes)
    followup_prompt = (
        f"{user_prompt}\n\n"
        f"【第一轮工具查询结果（请直接基于以下真实结果作答）】\n{obs_text}\n\n"
        "请结合上述查询结果，用自然活泼的 ELI12 大白话给出完整清晰的最终回复（如不需要再执行写动作，actions 传 []，need_followup 传 false）。"
    )
    raw2 = await call_llm_with_fallback(
        profiles,
        system_prompt=system_prompt,
        user_prompt=followup_prompt,
        temperature=0.35,
        scene="bot_react_r2",
    )
    reply2 = ""
    actions2: list[dict[str, Any]] = []
    extra2: list[str] = []

    parsed2 = None
    try:
        cand2 = extract_json_from_text(raw2)
        if isinstance(cand2, dict) and "reply" in cand2:
            parsed2 = cand2
    except LLMError:
        parsed2 = None

    if parsed2 is not None:
        reply2 = str(parsed2.get("reply") or "").strip()
        planned2 = parsed2.get("actions") or []
        if isinstance(planned2, list) and planned2:
            with db_session() as conn:
                actions2, extra2 = await _execute_bot_actions(conn, planned2, effective_text, context)
    else:
        reply2 = raw2.strip()

    return reply2, actions2, extra2


def _paper_lookup(session_id: str, channel: str, text: str) -> dict[str, Any] | None:
    """本地查卷。网页从历史接口重载结果，外部私聊直接使用回复内容。"""
    if text not in {"已备试卷", "我的备卷"}:
        return None

    from app.preparation import available_papers

    with db_session() as conn:
        lines = [
            f"卷 {p['tool_id']} · {p['title']}（已答 {p['answered']}/{p['total']}）"
            for p in available_papers(conn, limit=10)
        ]
        reply = "\n".join(lines) or "暂无可练试卷，请在学习画布中启用本地备卷。"
        result = {"ok": True, "reply": reply, "actions": []}
        if channel == "web":
            # 独立标记本地查询，让网页能回看，后续模型会话只取自身通道的历史。
            ts = now_iso()
            cur = conn.execute(
                """INSERT INTO bot_messages (session_id, channel, role, content, actions_json, created_at)
                   VALUES (?, 'web_papers', 'user', ?, '[]', ?),
                          (?, 'web_papers', 'assistant', ?, '[]', ?)""",
                (session_id, text, ts, session_id, reply, ts),
            )
            result.update(
                message_id=cur.lastrowid,
                bot_name=get_app_settings_map(conn).get("bot_name") or "AI 助手",
                created_at=ts,
            )
        return result


async def handle_bot_message(
    session_id: str,
    channel: str,
    user_text: str,
    image_base64: str | None = None,
    image_mime: str | None = None,
) -> dict[str, Any]:
    """
    处理来自网页端或微信端的用户输入，调用大模型理解意图并同步完成 ScholarPilot 本地记账/查询。
    支持 2 步轻量 ReAct（先查笔记/错题/技能，再归纳回答）与主备大模型自动接力。
    """
    has_image = bool((image_base64 or "").strip())
    clean_text = (user_text or "").strip()
    if not clean_text and not has_image:
        raise ValueError("消息内容和图片不能同时为空")

    if not has_image and (result := _paper_lookup(session_id, channel, clean_text)):
        return result

    db_user_text = f"[附图] {clean_text or '请帮我看看这张图'}" if has_image else clean_text
    effective_text = clean_text or "请仔细看这张图片，如果是题目请用大白话分步讲明白解法和易错点；如果是通知请帮我提取要点和截止日期。"

    ts_in = now_iso()
    profiles: list[dict[str, Any]] = []
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO bot_messages (session_id, channel, role, content, actions_json, created_at)
            VALUES (?, ?, 'user', ?, '[]', ?)
            """,
            (session_id, channel, db_user_text, ts_in),
        )
        context = _build_live_context(conn)
        bot_name = context["bot_name"]

        hist_rows = conn.execute(
            "SELECT role, content FROM bot_messages WHERE session_id = ? AND channel = ? ORDER BY id DESC LIMIT 11",
            (session_id, channel),
        ).fetchall()
        history = [dict(r) for r in reversed(hist_rows[1:])]
        llm_ready = has_active_profile(conn)
        if llm_ready:
            profiles = select_candidate_profiles(
                conn,
                preferred_role="strong" if has_image else "fast",
                require_vision=has_image,
            )

    executed_actions: list[dict[str, Any]] = []
    reply_text = ""

    if not llm_ready:
        reply_text, executed_actions = await _run_offline_bot_fallback(effective_text, has_image, context)
    else:
        system_prompt = _build_bot_system_prompt(context)
        history_block = "\n".join(
            f"{'用户' if h['role'] == 'user' else bot_name}：{h['content']}" for h in history[-8:]
        )
        user_prompt = (
            f"近期对话记录：\n{history_block}\n\n" if history_block else ""
        ) + f"用户最新消息：\n{effective_text}"

        try:
            raw_ai = await call_llm_with_fallback(
                profiles,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                image_base64=image_base64,
                image_mime=image_mime,
                temperature=0.4,
                scene="bot_chat",
            )

            parsed_obj = None
            try:
                candidate = extract_json_from_text(raw_ai)
                if isinstance(candidate, dict) and "reply" in candidate:
                    parsed_obj = candidate
            except LLMError:
                parsed_obj = None

            if parsed_obj is not None:
                reply_text = str(parsed_obj.get("reply") or "").strip()
                planned_actions = parsed_obj.get("actions") or []
                if isinstance(planned_actions, list) and planned_actions:
                    with db_session() as conn:
                        executed_actions, extra_notes = await _execute_bot_actions(
                            conn, planned_actions, effective_text, context
                        )

                    if _should_run_followup(parsed_obj, planned_actions, extra_notes, reply_text):
                        try:
                            text_profiles = [p for p in profiles if p]
                            reply2, actions2, extra2 = await _run_react_round2(
                                text_profiles, system_prompt, user_prompt, extra_notes, effective_text, context
                            )
                            if actions2:
                                executed_actions.extend(actions2)
                            if reply2:
                                reply_text = reply2
                                if extra2:
                                    reply_text = (reply_text + "\n\n" + "\n\n".join(extra2)).strip()
                            elif extra_notes:
                                reply_text = (reply_text + "\n\n" + "\n\n".join(extra_notes)).strip()
                        except Exception as r2_exc:
                            logger.warning("ReAct 第 2 轮归纳失败，保留第 1 轮结果：%s", r2_exc)
                            if extra_notes:
                                reply_text = (reply_text + "\n\n" + "\n\n".join(extra_notes)).strip()
                    elif extra_notes:
                        reply_text = (reply_text + "\n\n" + "\n\n".join(extra_notes)).strip()
            else:
                reply_text = raw_ai.strip()
        except Exception as exc:
            logger.warning("机器人对话调用异常：%s", exc)
            reply_text = f"哎呀，刚才大脑连线出了点小状况：{exc}"

    if not reply_text:
        reply_text = "收到！我已经帮你处理好了～"

    ts_out = now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO bot_messages (session_id, channel, role, content, actions_json, created_at)
            VALUES (?, ?, 'assistant', ?, ?, ?)
            """,
            (session_id, channel, reply_text, json.dumps(executed_actions, ensure_ascii=False), ts_out),
        )
        msg_id = cur.lastrowid

    return {
        "ok": True,
        "message_id": msg_id,
        "bot_name": bot_name,
        "reply": reply_text,
        "actions": executed_actions,
        "created_at": ts_out,
    }


def _sse_event(event: str, data: Any) -> str:
    """格式化标准 Server-Sent Events (SSE) 数据帧。"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def handle_bot_message_stream(
    session_id: str,
    channel: str,
    user_text: str,
    image_base64: str | None = None,
    image_mime: str | None = None,
) -> AsyncIterator[str]:
    """
    SSE 流式对话生成器（打字机效果）：
    - 发出 status / actions / delta / done 事件；
    - 在触发 2 步 ReAct 归纳时直接走 stream_llm 逐字推送；普通回复则平滑分片推送。
    """
    has_image = bool((image_base64 or "").strip())
    clean_text = (user_text or "").strip()
    if not clean_text and not has_image:
        yield _sse_event("error", {"detail": "消息内容和图片不能同时为空"})
        return

    if not has_image and (result := _paper_lookup(session_id, channel, clean_text)):
        yield _sse_event("delta", {"text": result["reply"]})
        yield _sse_event("done", result)
        return

    db_user_text = f"[附图] {clean_text or '请帮我看看这张图'}" if has_image else clean_text
    effective_text = clean_text or "请仔细看这张图片，如果是题目请用大白话分步讲明白解法和易错点；如果是通知请帮我提取要点和截止日期。"

    ts_in = now_iso()
    profiles: list[dict[str, Any]] = []
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO bot_messages (session_id, channel, role, content, actions_json, created_at)
            VALUES (?, ?, 'user', ?, '[]', ?)
            """,
            (session_id, channel, db_user_text, ts_in),
        )
        context = _build_live_context(conn)
        bot_name = context["bot_name"]
        hist_rows = conn.execute(
            "SELECT role, content FROM bot_messages WHERE session_id = ? AND channel = ? ORDER BY id DESC LIMIT 11",
            (session_id, channel),
        ).fetchall()
        history = [dict(r) for r in reversed(hist_rows[1:])]
        llm_ready = has_active_profile(conn)
        if llm_ready:
            profiles = select_candidate_profiles(
                conn,
                preferred_role="strong" if has_image else "fast",
                require_vision=has_image,
            )

    executed_actions: list[dict[str, Any]] = []
    reply_text = ""

    yield _sse_event("status", {"stage": "thinking", "message": f"{bot_name}正在整理上下文..."})

    if not llm_ready:
        reply_text, executed_actions = await _run_offline_bot_fallback(effective_text, has_image, context)
        if executed_actions:
            yield _sse_event("actions", {"actions": executed_actions})
        for i in range(0, len(reply_text), 18):
            yield _sse_event("delta", {"text": reply_text[i : i + 18]})
    else:
        system_prompt = _build_bot_system_prompt(context)
        history_block = "\n".join(
            f"{'用户' if h['role'] == 'user' else bot_name}：{h['content']}" for h in history[-8:]
        )
        user_prompt = (
            f"近期对话记录：\n{history_block}\n\n" if history_block else ""
        ) + f"用户最新消息：\n{effective_text}"

        streamed_already = False
        try:
            raw_ai = await call_llm_with_fallback(
                profiles,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                image_base64=image_base64,
                image_mime=image_mime,
                temperature=0.4,
                scene="bot_chat_stream",
            )
            parsed_obj = None
            try:
                cand = extract_json_from_text(raw_ai)
                if isinstance(cand, dict) and "reply" in cand:
                    parsed_obj = cand
            except LLMError:
                parsed_obj = None

            if parsed_obj is not None:
                reply_text = str(parsed_obj.get("reply") or "").strip()
                planned_actions = parsed_obj.get("actions") or []
                extra_notes: list[str] = []
                if isinstance(planned_actions, list) and planned_actions:
                    yield _sse_event("status", {"stage": "acting", "message": "正在同步操作本地工作台..."})
                    with db_session() as conn:
                        executed_actions, extra_notes = await _execute_bot_actions(
                            conn, planned_actions, effective_text, context
                        )
                    if executed_actions:
                        yield _sse_event("actions", {"actions": executed_actions})

                if _should_run_followup(parsed_obj, planned_actions, extra_notes, reply_text):
                    yield _sse_event("status", {"stage": "synthesizing", "message": "已拿到结果，正在为你组织回答..."})
                    obs_text = "\n\n".join(extra_notes)
                    stream_sys = f"{context['bot_persona']}\n请直接用亲切活泼的大白话（ELI12）基于工具查询结果回答用户，不要输出 JSON 外壳。"
                    stream_usr = f"{user_prompt}\n\n【工作台查询结果】\n{obs_text}\n\n请直接用中文自然总结回答："
                    chunks: list[str] = []
                    try:
                        async for piece in stream_llm(
                            profiles[0],
                            system_prompt=stream_sys,
                            user_prompt=stream_usr,
                            temperature=0.35,
                            scene="bot_stream_r2",
                        ):
                            chunks.append(piece)
                            yield _sse_event("delta", {"text": piece})
                        reply_text = "".join(chunks).strip()
                        streamed_already = bool(reply_text)
                    except Exception as st_exc:
                        logger.warning("SSE 流式第 2 轮降级：%s", st_exc)
                        reply_text = (reply_text + "\n\n" + obs_text).strip()
                elif extra_notes:
                    reply_text = (reply_text + "\n\n" + "\n\n".join(extra_notes)).strip()
            else:
                reply_text = raw_ai.strip()
        except Exception as exc:
            logger.warning("流式对话异常：%s", exc)
            reply_text = f"哎呀，刚才大脑连线出了点小状况：{exc}"

        if not reply_text:
            reply_text = "收到！我已经帮你处理好了～"
        if not streamed_already:
            for i in range(0, len(reply_text), 18):
                yield _sse_event("delta", {"text": reply_text[i : i + 18]})

    ts_out = now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO bot_messages (session_id, channel, role, content, actions_json, created_at)
            VALUES (?, ?, 'assistant', ?, ?, ?)
            """,
            (session_id, channel, reply_text, json.dumps(executed_actions, ensure_ascii=False), ts_out),
        )
        msg_id = cur.lastrowid

    yield _sse_event(
        "done",
        {
            "ok": True,
            "message_id": msg_id,
            "bot_name": bot_name,
            "reply": reply_text,
            "actions": executed_actions,
            "created_at": ts_out,
        },
    )
