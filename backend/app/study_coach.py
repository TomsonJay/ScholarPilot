"""
ScholarPilot 阶段 4：每周 AI 学业体检教练 + 考前急救箱 + 错题/遗忘联动红灯引擎
职责：
1. 收集近 7 天真实学习数据（专注分钟、复习闪卡、刷题、错题、成绩趋势、红灯知识点、近期 DDL）；
2. 生成 ELI12 大白话学业周报（3 句夸夸 + 2 个危险警报 + 下周最该先干的 3 件事），支持无 Key 本地兜底；
3. 当闪卡点「没记住」或新增错题时，自动把对应学科知识地图节点调红预警；
4. 考前一键打包「急救箱」（最容易忘的闪卡 + 未搞懂错题 + 红黄灯知识点）。
"""

from datetime import date, timedelta
import json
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
from app.utils import enrich_event_row

logger = get_logger("study_coach")


def sync_weakness_to_knowledge_nodes(conn: sqlite3.Connection, subject: str, delta: int = -8) -> None:
    """
    错题/遗忘联动红灯引擎：
    当某科闪卡连续忘掉或新增错题时，自动降低知识地图里对应学科节点的掌握度（最低 20）；
    如果该学科还没有节点，则自动创建一个预警节点提醒复习。
    """
    subj = (subject or "").strip()
    if not subj:
        return
    ts = now_iso()

    rows = conn.execute(
        "SELECT id, mastery FROM knowledge_nodes WHERE TRIM(subject) = TRIM(?) ORDER BY mastery ASC LIMIT 3",
        (subj,),
    ).fetchall()

    if rows:
        for r in rows:
            new_mastery = max(20, min(100, int(r["mastery"]) + delta))
            conn.execute(
                "UPDATE knowledge_nodes SET mastery = ?, updated_at = ? WHERE id = ?",
                (new_mastery, ts, r["id"]),
            )
    else:
        conn.execute(
            """
            INSERT INTO knowledge_nodes (space_id, subject, name, mastery, linked_note_ids_json, related_node_ids_json, updated_at)
            VALUES (NULL, ?, ?, 45, '[]', '[]', ?)
            """,
            (subj, f"{subj}·薄弱预警", ts),
        )


def collect_weekly_metrics(conn: sqlite3.Connection) -> dict[str, Any]:
    """汇总过去 7 天和未来 7 天的关键学习体检指标。"""
    today = date.today()
    week_ago = (today - timedelta(days=6)).isoformat()
    today_str = today.isoformat()

    # 1. 近 7 天打卡活跃度（专注时长、复习闪卡、刷题数）
    act_rows = conn.execute(
        """
        SELECT COALESCE(SUM(focus_minutes), 0) AS focus_mins,
               COALESCE(SUM(cards_reviewed), 0) AS cards_done,
               COALESCE(SUM(quizzes_done), 0) AS quizzes_done,
               COUNT(*) AS active_days
        FROM daily_activity
        WHERE activity_date >= ? AND (focus_minutes > 0 OR cards_reviewed > 0 OR quizzes_done > 0)
        """,
        (week_ago,),
    ).fetchone()

    # 2. 闪卡与错题健康度
    due_cards = conn.execute("SELECT COUNT(*) FROM flashcards WHERE due_date <= ?", (today_str,)).fetchone()[0]
    total_cards = conn.execute("SELECT COUNT(*) FROM flashcards").fetchone()[0]
    todo_wrongs = conn.execute("SELECT COUNT(*) FROM wrong_questions WHERE status = 'todo'").fetchone()[0]
    done_wrongs = conn.execute("SELECT COUNT(*) FROM wrong_questions WHERE status = 'done'").fetchone()[0]

    # 3. 知识地图红灯节点
    weak_rows = conn.execute(
        "SELECT subject, name, mastery FROM knowledge_nodes WHERE mastery < 60 ORDER BY mastery ASC LIMIT 5"
    ).fetchall()

    # 4. 最近成绩动态
    score_rows = conn.execute(
        "SELECT subject_name, exam_name, percent_score, exam_date FROM exam_scores ORDER BY exam_date DESC, id DESC LIMIT 5"
    ).fetchall()

    # 5. 未来 7 天紧急截止大事
    ev_rows = conn.execute("SELECT * FROM events WHERE status = 'todo' ORDER BY event_date ASC").fetchall()
    upcoming_ddls = []
    for r in ev_rows:
        ev = enrich_event_row(r)
        if ev["days_left"] <= 7:
            upcoming_ddls.append({"title": ev["title"], "days_left": ev["days_left"], "event_date": ev["event_date"]})

    return {
        "period": f"{week_ago} ~ {today_str}",
        "focus_minutes": int(act_rows["focus_mins"] or 0),
        "cards_reviewed": int(act_rows["cards_done"] or 0),
        "quizzes_done": int(act_rows["quizzes_done"] or 0),
        "active_days": int(act_rows["active_days"] or 0),
        "due_cards_count": int(due_cards),
        "total_cards_count": int(total_cards),
        "todo_wrongs_count": int(todo_wrongs),
        "done_wrongs_count": int(done_wrongs),
        "weak_nodes": [dict(r) for r in weak_rows],
        "recent_scores": [dict(r) for r in score_rows],
        "upcoming_ddls": upcoming_ddls[:5],
    }


def _fallback_weekly_content(metrics: dict[str, Any]) -> dict[str, Any]:
    """当未配置大模型 Key 或网络波动时，依据真实数据自动生成清醒大白话体检报告。"""
    focus_h = round(metrics["focus_minutes"] / 60, 1)
    praises = [
        f"这周累计专注学习了 {metrics['focus_minutes']} 分钟（约 {focus_h} 小时），在 {metrics['active_days']} 天里保持了学习节奏！",
        f"一共刷了 {metrics['cards_reviewed']} 张记忆闪卡、完成了 {metrics['quizzes_done']} 次小测，大脑记忆锚点稳稳加固中。",
        f"错题本里已经攻克了 {metrics['done_wrongs_count']} 道历史错题，每一道搞懂的题都是考场上的保险分。",
    ]

    alerts = []
    if metrics["todo_wrongs_count"] > 0:
        alerts.append(f"错题本里还有 {metrics['todo_wrongs_count']} 道待复盘错题没清空，放久了容易在同一个坑再跌一次。")
    if metrics["due_cards_count"] > 0:
        alerts.append(f"当前积压了 {metrics['due_cards_count']} 张到期闪卡待抽背，建议趁通勤或课间 10 分钟清理一下。")
    if metrics["weak_nodes"]:
        top_w = metrics["weak_nodes"][0]
        alerts.append(f"知识地图警报：《{top_w['subject']} - {top_w['name']}》当前掌握度仅 {top_w['mastery']}%，已经亮红灯啦。")
    if not alerts:
        alerts = [
            "目前没有积压的严重红灯警报，继续保持每天 15 分钟闪卡复习即可。",
            "别忘了把新课堂资料丢进「资料消化炉」，随时保持知识库新鲜。",
        ]

    actions = []
    if metrics["upcoming_ddls"]:
        d0 = metrics["upcoming_ddls"][0]
        actions.append(f"优先推进 {d0['days_left']} 天后截止的《{d0['title']}》")
    if metrics["due_cards_count"] > 0 or metrics["todo_wrongs_count"] > 0:
        actions.append("打开闪卡页开启「🚑 考前急救模式」，集中干掉待复盘错题和到期卡")
    if metrics["weak_nodes"]:
        actions.append(f"用「费曼教练」讲一遍《{metrics['weak_nodes'][0]['name']}》，把红灯翻绿")
    while len(actions) < 3:
        defaults = [
            "每天抽 25 分钟番茄专注，把本周活跃天数拉到 5 天以上",
            "把本周新收到的通知或课件转成 1 篇 Markdown 笔记",
            "去「成绩趋势」记录一次最新小测分数，跟踪进步曲线",
        ]
        for d_act in defaults:
            if d_act not in actions and len(actions) < 3:
                actions.append(d_act)

    headline = (
        f"本周专注 {metrics['focus_minutes']} 分钟、刷卡 {metrics['cards_reviewed']} 张"
        + (f"，有 {len(metrics['weak_nodes'])} 个红灯知识点需要优先补救！" if metrics["weak_nodes"] else "，整体节奏很稳！")
    )
    return {
        "headline": headline,
        "praises": praises[:3],
        "alerts": alerts[:2],
        "next_week_top3": actions[:3],
    }


def _serialize_report_row(row) -> dict[str, Any]:
    """序列化 weekly_reports 数据库行。"""
    d = dict(row)
    for k, out_k in (
        ("metrics_json", "metrics"),
        ("praises_json", "praises"),
        ("alerts_json", "alerts"),
        ("actions_json", "next_week_top3"),
    ):
        try:
            d[out_k] = json.loads(d.pop(k) or ("{}" if out_k == "metrics" else "[]"))
        except json.JSONDecodeError:
            d[out_k] = {} if out_k == "metrics" else []
    d["pushed"] = bool(d.get("pushed"))
    return d


async def generate_weekly_report(conn: sqlite3.Connection, save: bool = True) -> dict[str, Any]:
    """
    生成一份 ELI12 风格的「每周 AI 学业体检报告」。
    优先调用大模型润色洞察；若未配 Key 或调用失败，则无缝回退至本地规则引擎。
    """
    metrics = collect_weekly_metrics(conn)
    iso_year, iso_week, _ = date.today().isocalendar()
    week_label = f"{iso_year}-W{iso_week:02d}"

    report_body: dict[str, Any] | None = None
    if has_active_profile(conn):
        try:
            profiles = select_candidate_profiles(conn, preferred_role="fast", require_vision=False)
            conn.commit()
            system_prompt = (
                "你是 ScholarPilot 的学习体检教练。请根据学生的真实本周学习数据，用亲切活泼、12 岁都能一眼看懂的大白话（ELI12）给出体检周报。"
                "严格只输出合法 JSON 对象。"
            )
            user_prompt = f"""本周真实学习数据：
{json.dumps(metrics, ensure_ascii=False)}

请严格返回以下 JSON 格式：
{{
  "headline": "25字以内的一句话本周总评（带点鼓励和重点）",
  "praises": ["夸夸1（必须引用真实数字）", "夸夸2", "夸夸3"],
  "alerts": ["危险警报1（指出真正积压的错题/红灯/DDL）", "危险警报2"],
  "next_week_top3": ["下周最该先干的事1", "下周最该先干的事2", "下周最该先干的事3"]
}}"""
            raw = await call_llm_with_fallback(
                profiles, system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.35, scene="weekly_report"
            )
            parsed = extract_json_from_text(raw)
            if isinstance(parsed, dict) and parsed.get("headline"):
                report_body = {
                    "headline": str(parsed.get("headline")).strip()[:120],
                    "praises": [str(x).strip() for x in (parsed.get("praises") or []) if str(x).strip()][:3],
                    "alerts": [str(x).strip() for x in (parsed.get("alerts") or []) if str(x).strip()][:2],
                    "next_week_top3": [str(x).strip() for x in (parsed.get("next_week_top3") or []) if str(x).strip()][:3],
                }
        except (LLMError, Exception) as exc:
            logger.warning("生成 AI 周报失败，将回退本地规则周报：%s", exc)
            report_body = None

    if not report_body or not report_body.get("praises"):
        report_body = _fallback_weekly_content(metrics)

    markdown_lines = [
        f"### 🩺 {week_label} 学业体检周报",
        f"**总评**：{report_body['headline']}",
        "",
        "**🌟 本周亮点夸夸**：",
        *[f"- {p}" for p in report_body["praises"]],
        "",
        "**🚨 需要注意的警报**：",
        *[f"- {a}" for a in report_body["alerts"]],
        "",
        "**🎯 下周优先做这 3 件事**：",
        *[f"{idx}. {act}" for idx, act in enumerate(report_body["next_week_top3"], 1)],
    ]
    markdown_report = "\n".join(markdown_lines)
    ts = now_iso()

    if save:
        cur = conn.execute(
            """
            INSERT INTO weekly_reports (
                week_label, headline, metrics_json, praises_json, alerts_json,
                actions_json, markdown_report, pushed, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                week_label,
                report_body["headline"],
                json.dumps(metrics, ensure_ascii=False),
                json.dumps(report_body["praises"], ensure_ascii=False),
                json.dumps(report_body["alerts"], ensure_ascii=False),
                json.dumps(report_body["next_week_top3"], ensure_ascii=False),
                markdown_report,
                ts,
            ),
        )
        row = conn.execute("SELECT * FROM weekly_reports WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _serialize_report_row(row)

    return {
        "id": 0,
        "week_label": week_label,
        "headline": report_body["headline"],
        "metrics": metrics,
        "praises": report_body["praises"],
        "alerts": report_body["alerts"],
        "next_week_top3": report_body["next_week_top3"],
        "markdown_report": markdown_report,
        "pushed": False,
        "created_at": ts,
    }


def build_exam_rescue_pack(conn: sqlite3.Connection, subject: str = "") -> dict[str, Any]:
    """
    考前急救包：
    按遗忘次数（lapses）、稳定度（stability）与到期紧迫度挑出最危险的闪卡 + 待复盘错题 + 红灯知识点。
    """
    subj = (subject or "").strip()
    today_str = date.today().isoformat()

    if subj:
        card_rows = conn.execute(
            """
            SELECT * FROM flashcards
            WHERE TRIM(subject) = TRIM(?)
              AND (lapses > 0 OR stability < 3.0 OR due_date <= ?)
            ORDER BY lapses DESC, stability ASC, due_date ASC
            LIMIT 12
            """,
            (subj, today_str),
        ).fetchall()
        wrong_rows = conn.execute(
            """
            SELECT * FROM wrong_questions
            WHERE status = 'todo' AND TRIM(subject) = TRIM(?)
            ORDER BY id DESC LIMIT 10
            """,
            (subj,),
        ).fetchall()
        node_rows = conn.execute(
            """
            SELECT * FROM knowledge_nodes
            WHERE mastery < 70 AND TRIM(subject) = TRIM(?)
            ORDER BY mastery ASC LIMIT 10
            """,
            (subj,),
        ).fetchall()
    else:
        card_rows = conn.execute(
            """
            SELECT * FROM flashcards
            WHERE lapses > 0 OR stability < 3.0 OR due_date <= ?
            ORDER BY lapses DESC, stability ASC, due_date ASC
            LIMIT 12
            """,
            (today_str,),
        ).fetchall()
        wrong_rows = conn.execute(
            "SELECT * FROM wrong_questions WHERE status = 'todo' ORDER BY id DESC LIMIT 10"
        ).fetchall()
        node_rows = conn.execute(
            "SELECT * FROM knowledge_nodes WHERE mastery < 70 ORDER BY mastery ASC LIMIT 10"
        ).fetchall()

    # 若当前还没有触发红灯的高危卡，则兜底返回最近/最快到期的几张闪卡确保急救包可用
    if not card_rows:
        card_rows = conn.execute(
            "SELECT * FROM flashcards ORDER BY due_date ASC, id DESC LIMIT 8"
        ).fetchall()

    wrongs = []
    for r in wrong_rows:
        d = dict(r)
        try:
            d["options"] = json.loads(d.pop("options_json") or "[]")
        except json.JSONDecodeError:
            d["options"] = []
        wrongs.append(d)

    nodes = []
    for r in node_rows:
        d = dict(r)
        d["level"] = "weak" if d["mastery"] < 50 else "medium"
        nodes.append(d)

    ev_rows = conn.execute(
        "SELECT * FROM events WHERE status = 'todo' AND category IN ('exam', 'competition') ORDER BY event_date ASC LIMIT 5"
    ).fetchall()
    upcoming_exams = [e for e in (enrich_event_row(r) for r in ev_rows) if e["days_left"] <= 21]

    return {
        "subject": subj or "全部科目",
        "rescue_cards": [dict(r) for r in card_rows],
        "todo_wrongs": wrongs,
        "weak_nodes": nodes,
        "upcoming_exams": upcoming_exams,
    }
