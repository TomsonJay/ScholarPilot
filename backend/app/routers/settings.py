"""
ScholarPilot 系统设置、大模型 API Key 配置与体验示例数据路由
"""

from datetime import date, timedelta
import time
from fastapi import APIRouter, HTTPException

from app.config import SERVER_PORT, DATA_DIR, NOTES_DIR, PROVIDER_PRESETS, get_local_lan_ips
from app.database import db_session, now_iso
from app.llm_client import LLMError, call_llm
from app.schemas import AppSettingsUpdate, LLMProfileCreate, LLMProfileUpdate, LLMTestRequest
from app.security import decrypt_secret, encrypt_secret
from app.utils import get_app_settings_map, mask_api_key, upsert_app_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _serialize_llm_row(row) -> dict:
    """将数据库中的模型配置行转换成前端安全展示格式（解密后对 API Key 脱敏）。"""
    d = dict(row)
    raw_key = decrypt_secret(d.pop("api_key", ""))
    d["masked_key"] = mask_api_key(raw_key)
    d["has_key"] = bool(raw_key.strip())
    d["supports_vision"] = bool(d.get("supports_vision"))
    d["is_active"] = bool(d.get("is_active"))
    return d


@router.get("")
def get_all_settings():
    """获取应用基础设置、大模型列表、厂商快捷预设、局域网地址及本地存储路径。"""
    with db_session() as conn:
        app_settings = get_app_settings_map(conn)
        profiles = conn.execute("SELECT * FROM llm_profiles ORDER BY id ASC").fetchall()
        lan_ips = get_local_lan_ips()
        lan_urls = [f"http://{ip}:{SERVER_PORT}" for ip in lan_ips]
        return {
            "app_settings": {
                "semester_start_date": app_settings.get("semester_start_date", ""),
                "reminder_minutes_before": int(app_settings.get("reminder_minutes_before", "15")),
                "app_title": app_settings.get("app_title", "ScholarPilot 学业副驾驶"),
            },
            "llm_profiles": [_serialize_llm_row(r) for r in profiles],
            "provider_presets": PROVIDER_PRESETS,
            "lan_urls": lan_urls,
            "storage_info": {
                "data_dir": str(DATA_DIR),
                "notes_dir": str(NOTES_DIR),
            },
        }


@router.put("/app")
def update_app_settings(body: AppSettingsUpdate):
    """更新学期开学日期、课前提醒分钟数或应用名称。"""
    updates: dict[str, str] = {}
    if body.semester_start_date is not None:
        # 校验日期格式合法性
        try:
            date.fromisoformat(body.semester_start_date.strip()[:10])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="开学日期格式必须为 YYYY-MM-DD") from exc
        updates["semester_start_date"] = body.semester_start_date.strip()[:10]

    if body.reminder_minutes_before is not None:
        updates["reminder_minutes_before"] = str(body.reminder_minutes_before)

    if body.app_title is not None:
        updates["app_title"] = body.app_title.strip()

    ts = now_iso()
    with db_session() as conn:
        upsert_app_settings(conn, updates, ts=ts)
        app_settings = get_app_settings_map(conn)

    return {
        "ok": True,
        "app_settings": {
            "semester_start_date": app_settings.get("semester_start_date", ""),
            "reminder_minutes_before": int(app_settings.get("reminder_minutes_before", "15")),
            "app_title": app_settings.get("app_title", "ScholarPilot 学业副驾驶"),
        },
    }


@router.post("/llm")
def create_llm_profile(body: LLMProfileCreate):
    """新增一条大模型 API Key 配置。"""
    ts = now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO llm_profiles (
                name, provider, base_url, api_key, model_name,
                role, supports_vision, is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                body.name.strip(),
                body.provider,
                body.base_url.strip(),
                encrypt_secret(body.api_key.strip()),
                body.model_name.strip(),
                body.role,
                1 if body.supports_vision else 0,
                1 if body.is_active else 0,
                ts,
                ts,
            ),
        )
        row = conn.execute("SELECT * FROM llm_profiles WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _serialize_llm_row(row)


@router.put("/llm/{profile_id}")
def update_llm_profile(profile_id: int, body: LLMProfileUpdate):
    """更新指定的大模型配置；若 api_key 为空字符串则保留数据库里已有的旧 Key。"""
    with db_session() as conn:
        existing = conn.execute("SELECT * FROM llm_profiles WHERE id = ?", (profile_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到该模型配置")

        new_key = existing["api_key"]
        if body.api_key is not None and body.api_key.strip():
            new_key = encrypt_secret(body.api_key.strip())

        conn.execute(
            """
            UPDATE llm_profiles SET
                name = ?,
                provider = ?,
                base_url = ?,
                api_key = ?,
                model_name = ?,
                role = ?,
                supports_vision = ?,
                is_active = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                body.name.strip() if body.name is not None else existing["name"],
                body.provider if body.provider is not None else existing["provider"],
                body.base_url.strip() if body.base_url is not None else existing["base_url"],
                new_key,
                body.model_name.strip() if body.model_name is not None else existing["model_name"],
                body.role if body.role is not None else existing["role"],
                (1 if body.supports_vision else 0) if body.supports_vision is not None else existing["supports_vision"],
                (1 if body.is_active else 0) if body.is_active is not None else existing["is_active"],
                now_iso(),
                profile_id,
            ),
        )
        updated = conn.execute("SELECT * FROM llm_profiles WHERE id = ?", (profile_id,)).fetchone()
    return _serialize_llm_row(updated)


@router.delete("/llm/{profile_id}")
def delete_llm_profile(profile_id: int):
    """删除一条大模型配置。"""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM llm_profiles WHERE id = ?", (profile_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到该模型配置")
    return {"ok": True}


@router.post("/llm/{profile_id}/test")
async def test_llm_profile(profile_id: int, body: LLMTestRequest | None = None):
    """向指定配置发送一条极简测试消息，验证 API Key、接口地址和代理是否畅通。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM llm_profiles WHERE id = ?", (profile_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该模型配置")
        profile = dict(row)

    prompt = (body.prompt if body else None) or "请只回复 OK 两个字母。"
    start_ts = time.perf_counter()
    try:
        reply = await call_llm(
            profile=profile,
            system_prompt="你是一个连通性测试助手。",
            user_prompt=prompt,
            temperature=0.0,
        )
        latency_ms = int((time.perf_counter() - start_ts) * 1000)
        return {"ok": True, "latency_ms": latency_ms, "reply": reply[:120], "error": None}
    except LLMError as exc:
        latency_ms = int((time.perf_counter() - start_ts) * 1000)
        return {"ok": False, "latency_ms": latency_ms, "reply": "", "error": str(exc)}


@router.post("/demo/seed")
def seed_demo_data():
    """
    一键写入体验示例数据（仅演示用，随时可用「清空示例」按钮一键清理）：
    包含今天及本周的示范课表、竞赛/考试 DDL、2 条未整理/已整理的校园通知。
    """
    today = date.today()
    today_weekday = today.weekday() + 1  # 1~7
    tomorrow_weekday = (today.weekday() + 1) % 7 + 1
    ts = now_iso()

    with db_session() as conn:
        # 1. 插入示范课程（包含今天的两节课，方便驾驶舱立即显示效果）
        demo_courses = [
            (
                "[示例] 高等数学（上）",
                "张明远",
                "教A-302",
                today_weekday,
                "08:00",
                "09:35",
                "1-2节",
                1,
                16,
                "all",
                "#4F46E5",
                "示例课程，可随时删除",
            ),
            (
                "[示例] Python 程序设计与 AI 基础",
                "林思琪",
                "信息楼 B401",
                today_weekday,
                "14:00",
                "15:35",
                "5-6节",
                1,
                16,
                "all",
                "#0EA5E9",
                "示例课程，带实验课",
            ),
            (
                "[示例] 大学英语视听说",
                "陈晓薇",
                "外语楼 205",
                tomorrow_weekday,
                "09:55",
                "11:30",
                "3-4节",
                1,
                16,
                "all",
                "#10B981",
                "示例课程",
            ),
        ]
        for c in demo_courses:
            conn.execute(
                """
                INSERT INTO courses (
                    name, teacher, location, day_of_week, start_time, end_time,
                    period_label, start_week, end_week, week_type, color, note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*c, ts),
            )

        # 2. 插入示范重大事件（覆盖今天、3天内、7天内、20天内）
        demo_events = [
            (
                "[示例] 数学建模校赛报名与组队确认",
                "competition",
                (today + timedelta(days=2)).isoformat(),
                "high",
                "3 人组队，需在教务竞赛平台填写队员学号与指导老师信息。",
                "todo",
            ),
            (
                "[示例] 国家励志/学业奖学金材料提交",
                "policy",
                (today + timedelta(days=5)).isoformat(),
                "high",
                "提交成绩单电子版与综测加分证明至学院学工办邮箱。",
                "todo",
            ),
            (
                "[示例] 数据结构期中上机测验",
                "exam",
                (today + timedelta(days=12)).isoformat(),
                "medium",
                "重点复习链表、栈队列、二叉树遍历。",
                "todo",
            ),
        ]
        for ev in demo_events:
            conn.execute(
                """
                INSERT INTO events (
                    title, category, event_date, priority, description, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*ev, ts, ts),
            )

        # 3. 插入示范收集箱信息（展示 AI 解析后的完整卡片形态）
        import json

        sample_points = json.dumps(
            [
                "参赛对象：全日制本科生，每队 3 人（鼓励跨专业组队）",
                "综测政策：获校级一等奖可认定创新实践 2 学分，省赛获奖有额外奖学金加分",
                "关键动作：务必先找指导老师签字，再于截止日 17:00 前上传 PDF 申报书",
            ],
            ensure_ascii=False,
        )
        sample_events = json.dumps(
            [
                {
                    "title": "校内数学建模竞赛报名截止",
                    "event_date": (today + timedelta(days=3)).isoformat() + " 17:00",
                    "category": "competition",
                    "priority": "high",
                    "description": "在竞赛系统上传盖章扫描件",
                }
            ],
            ensure_ascii=False,
        )
        sample_tags = json.dumps(["数学建模", "竞赛通知", "综测加分"], ensure_ascii=False)

        conn.execute(
            """
            INSERT INTO inbox_items (
                title, raw_content, source_type, ai_status, ai_summary, ai_category,
                ai_key_points_json, ai_extracted_events_json, tags_json, is_archived, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                "[示例] 2026年校级数学建模竞赛暨国赛选拔通知",
                "各位同学：为选拔优秀队伍参加全国大学生数学建模竞赛，学校决定举办校赛。每队3人，需在截止日期前完成线上报名并提交纸质/PDF申报书。获奖队伍可认定创新学分并在年度综合测评中按院级文件予以加分。",
                "competition",
                "done",
                "学校发布数学建模校赛选拔通知，3人一队，获奖既能冲国赛又能抵创新学分和综测加分，记得提前找好队友和指导老师。",
                "竞赛",
                sample_points,
                sample_events,
                sample_tags,
                ts,
                ts,
            ),
        )

        # 4. 阶段 2 体验示例：1 个备赛空间 + 待办 + 知识地图节点 + 记忆闪卡 + 示范成绩曲线
        cur_space = conn.execute(
            """
            INSERT INTO learning_spaces (
                name, mode_type, target_date, current_stage, stages_json, description, created_at, updated_at
            ) VALUES (?, 'competition', ?, 2, ?, ?, ?, ?)
            """,
            (
                "[示例] 2026 数学建模校赛备赛",
                (today + timedelta(days=12)).isoformat(),
                json.dumps(["1. 选题调研", "2. 搭模型算数据", "3. 写论文/打磨作品", "4. 模拟答辩"], ensure_ascii=False),
                "示范备赛空间，可点击阶段切换或体验 AI 模拟答辩。",
                ts,
                ts,
            ),
        )
        sp_id = cur_space.lastrowid
        conn.execute(
            "INSERT INTO space_tasks (space_id, title, tag, is_done, created_at) VALUES (?, '[示例] 补全图表坐标单位', '论文绘图', 1, ?)",
            (sp_id, ts),
        )
        conn.execute(
            "INSERT INTO space_tasks (space_id, title, tag, is_done, created_at) VALUES (?, '[示例] 做一组 ±10% 抗波动测试', '模型检验', 0, ?)",
            (sp_id, ts),
        )

        demo_nodes = [
            (sp_id, "数据结构", "[示例] 数组与链表", 88, "[]"),
            (sp_id, "数据结构", "[示例] 二叉树遍历", 64, "[]"),
            (sp_id, "数据结构", "[示例] 动态规划", 35, "[]"),
        ]
        for n in demo_nodes:
            conn.execute(
                "INSERT INTO knowledge_nodes (space_id, subject, name, mastery, related_node_ids_json, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (*n, ts),
            )

        demo_cards = [
            (
                "数据结构",
                "[示例] 快速排序什么时候会退化变慢？怎么优化？",
                "待排数组本身有序且每次固定选首元素作基准时退化为 O(n²)。优化：随机选基准或三数取中。",
                "有序选首最吃亏，随机三数稳如飞！",
            ),
            (
                "数学建模",
                "[示例] 灵敏度分析到底在向评委证明什么？",
                "故意给输入参数加减 5%~10% 扰动，看结果是否稳定，证明模型抗干扰而不是碰巧算对。",
                "微调输入看输出，波动越小越靠谱！",
            ),
        ]
        for fc in demo_cards:
            conn.execute(
                "INSERT INTO flashcards (subject, front, back, tip, due_date, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (*fc, today.isoformat(), ts),
            )

        for sname, scolor in (("[示例] 高等数学", "#4F46E5"), ("[示例] 数据结构", "#F59E0B")):
            conn.execute(
                "INSERT OR IGNORE INTO exam_subjects (name, color, created_at) VALUES (?, ?, ?)",
                (sname, scolor, ts),
            )
        demo_scores = [
            ("[示例] 高等数学", "[示例] 第1次月考", 76, 100, 76.0, (today - timedelta(days=30)).isoformat()),
            ("[示例] 高等数学", "[示例] 期中测验", 84, 100, 84.0, (today - timedelta(days=12)).isoformat()),
            ("[示例] 数据结构", "[示例] 上机小测", 45, 50, 90.0, (today - timedelta(days=5)).isoformat()),
        ]
        for sc in demo_scores:
            conn.execute(
                """
                INSERT INTO exam_scores (subject_name, exam_name, raw_score, full_score, percent_score, exam_date, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, '', ?)
                """,
                (*sc, ts),
            )

    return {"ok": True, "message": "已载入全套体验示例数据（均带有 [示例] 前缀，随时可一键清除）"}


@router.post("/demo/clear")
def clear_demo_data():
    """清除所有带有 [示例] 前缀的演示数据，不影响用户自己录入的真实数据。"""
    with db_session() as conn:
        c1 = conn.execute("DELETE FROM courses WHERE name LIKE '[示例]%'").rowcount
        c2 = conn.execute("DELETE FROM events WHERE title LIKE '[示例]%'").rowcount
        c3 = conn.execute("DELETE FROM inbox_items WHERE title LIKE '[示例]%'").rowcount
        c4 = conn.execute("DELETE FROM learning_spaces WHERE name LIKE '[示例]%'").rowcount
        c5 = conn.execute("DELETE FROM knowledge_nodes WHERE name LIKE '[示例]%'").rowcount
        c6 = conn.execute("DELETE FROM flashcards WHERE front LIKE '[示例]%'").rowcount
        c7 = conn.execute("DELETE FROM exam_scores WHERE exam_name LIKE '[示例]%' OR subject_name LIKE '[示例]%'").rowcount
        c8 = conn.execute("DELETE FROM exam_subjects WHERE name LIKE '[示例]%'").rowcount
    return {
        "ok": True,
        "deleted": {
            "courses": c1,
            "events": c2,
            "inbox_items": c3,
            "spaces": c4,
            "nodes": c5,
            "flashcards": c6,
            "scores": c7,
            "subjects": c8,
        },
    }
