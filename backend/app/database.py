"""
ScholarPilot SQLite 数据库连接与建表初始化模块
采用单文件 SQLite 数据库，存储在 D 盘 data/scholarpilot.db，零外部依赖，随时可拷贝备份。
"""

from contextlib import contextmanager
from datetime import datetime
import sqlite3
from typing import Iterator

from app.config import DB_PATH, DEFAULT_APP_SETTINGS
from app.logger import get_logger

logger = get_logger("database")


def now_iso() -> str:
    """返回本地当前时间的 ISO 格式字符串（精确到秒），用于写入 created_at / updated_at。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_conn() -> sqlite3.Connection:
    """
    创建一个 SQLite 数据库连接：
    - timeout = 15.0 & PRAGMA busy_timeout = 15000：并发读写遇到短锁时自动等待，杜绝 database is locked；
    - row_factory = sqlite3.Row：让查询结果可以像字典一样按列名取值；
    - PRAGMA foreign_keys = ON：启用外键约束，保证数据完整性；
    - check_same_thread = False：兼容 FastAPI 异步/线程池调度。
    """
    conn = sqlite3.connect(str(DB_PATH), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    """
    数据库上下文管理器：自动提交事务并在退出时关闭连接；如果中途抛错则自动回滚。
    """
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _run_schema_migrations(conn: sqlite3.Connection) -> None:
    """
    按版本号顺序执行结构化数据库迁移（写入 schema_migrations 表），
    确保老用户升级或还原旧版备份包时也能幂等补齐最新表结构与索引。
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    applied = {
        int(r["version"])
        for r in conn.execute("SELECT version FROM schema_migrations").fetchall()
    }
    ts = now_iso()

    # 迁移 v1：兼容历史旧库的补充列（notes/flashcards/studio_tools）
    if 1 not in applied:
        note_cols = {row["name"] for row in conn.execute("PRAGMA table_info(notes)").fetchall()}
        if "space_id" not in note_cols:
            conn.execute("ALTER TABLE notes ADD COLUMN space_id INTEGER")
        if "subject" not in note_cols:
            conn.execute("ALTER TABLE notes ADD COLUMN subject TEXT DEFAULT ''")

        fc_cols = {row["name"] for row in conn.execute("PRAGMA table_info(flashcards)").fetchall()}
        if "wrong_question_id" not in fc_cols:
            conn.execute("ALTER TABLE flashcards ADD COLUMN wrong_question_id INTEGER")

        st_cols = {row["name"] for row in conn.execute("PRAGMA table_info(studio_tools)").fetchall()}
        if "exam_state_json" not in st_cols:
            conn.execute("ALTER TABLE studio_tools ADD COLUMN exam_state_json TEXT NOT NULL DEFAULT '{}'")

        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (1, 'legacy_column_patches', ?)",
            (ts,),
        )

    # 迁移 v2：建立 SQLite 原生 FTS5 全站全文检索虚拟表（零外部依赖，支持全历史毫秒搜索）
    if 2 not in applied:
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(
                module UNINDEXED,
                record_id UNINDEXED,
                title,
                body,
                meta,
                tokenized_text
            )
            """
        )
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (2, 'fts5_search_index', ?)",
            (ts,),
        )

    # 迁移 v3：补齐工程化配置默认值（透视引擎路径覆盖 & 错过播报自动补发开关）
    if 3 not in applied:
        for k in ("scrapling_python_path", "digest_catchup_enabled"):
            conn.execute(
                "INSERT OR IGNORE INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)",
                (k, DEFAULT_APP_SETTINGS.get(k, ""), ts),
            )
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (3, 'default_settings_v3', ?)",
            (ts,),
        )

    if 4 not in applied:
        from app.pairing import migrate
        migrate(conn)
        conn.execute("INSERT INTO schema_migrations VALUES(4,'private_bindings',?)", (ts,))

    if 5 not in applied:
        from app.study_bank import migrate
        migrate(conn)
        conn.execute("INSERT INTO schema_migrations VALUES(5,'study_bank',?)", (ts,))


def init_db() -> None:
    """
    初始化全部核心数据表、开启 WAL 并发模式、执行版本化迁移并补齐默认应用配置项。
    使用 CREATE TABLE IF NOT EXISTS，重复调用安全幂等。
    """
    # Upgrade the original profile only after creating a restorable DB + notes copy.
    if DB_PATH.is_file() and DB_PATH.stat().st_size:
        with db_session() as probe:
            has_table = probe.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone()
            needs_upgrade = not has_table or not probe.execute("SELECT 1 FROM schema_migrations WHERE version=5").fetchone()
        if needs_upgrade:
            from app.routers.phase4 import create_local_snapshot
            create_local_snapshot(prefix="pre_upgrade", max_keep=3)

    with db_session() as conn:
        # 开启 WAL 日志模式与 NORMAL 同步，允许后台读写与前台请求真正并发
        try:
            mode_row = conn.execute("PRAGMA journal_mode = WAL").fetchone()
            conn.execute("PRAGMA synchronous = NORMAL")
            if mode_row and str(mode_row[0]).lower() != "wal":
                logger.warning("SQLite 未能切换为 WAL 模式，当前模式：%s", mode_row[0])
        except sqlite3.Error as exc:
            logger.warning("设置 SQLite WAL 模式失败：%s", exc)
        # 1. 应用全局设置表（存开学日期、课前提醒分钟数、应用标题等键值对）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # 2. 大模型 API 配置表（支持 DeepSeek、Gemini、OpenAI 兼容接口，并区分用途角色）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS llm_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                provider TEXT NOT NULL,
                base_url TEXT NOT NULL,
                api_key TEXT NOT NULL,
                model_name TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'both',
                supports_vision INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # 3. 课表表（支持周几、起止时间、节次标签、起止周、单双周、主题色）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                teacher TEXT DEFAULT '',
                location TEXT DEFAULT '',
                day_of_week INTEGER NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                period_label TEXT DEFAULT '',
                start_week INTEGER NOT NULL DEFAULT 1,
                end_week INTEGER NOT NULL DEFAULT 16,
                week_type TEXT NOT NULL DEFAULT 'all',
                color TEXT NOT NULL DEFAULT '#4F46E5',
                note TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )

        # 4. 日程与重大事件表（存竞赛 DDL、考试、政策手续、个人重要待办）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'personal',
                event_date TEXT NOT NULL,
                priority TEXT NOT NULL DEFAULT 'medium',
                description TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'todo',
                source_inbox_id INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # 5. 日常信息收集箱表（存粘贴的通知/聊天/政策文本，以及 AI 提炼后的结构化字段）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS inbox_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                raw_content TEXT NOT NULL,
                source_type TEXT NOT NULL DEFAULT 'manual',
                ai_status TEXT NOT NULL DEFAULT 'pending',
                ai_summary TEXT DEFAULT '',
                ai_category TEXT DEFAULT '',
                ai_key_points_json TEXT DEFAULT '[]',
                ai_extracted_events_json TEXT DEFAULT '[]',
                tags_json TEXT DEFAULT '[]',
                promoted_to_note_path TEXT DEFAULT '',
                is_archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # 6. 知识笔记索引表（支持关联学习空间与学科分类，正文以开放标准 .md 文件存储在 data/notes/）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                file_path TEXT NOT NULL,
                domain_mode TEXT NOT NULL DEFAULT 'general',
                tags_json TEXT DEFAULT '[]',
                summary TEXT DEFAULT '',
                source_inbox_id INTEGER,
                space_id INTEGER,
                subject TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # 安全迁移：兼容阶段 1 已建好的旧库，按需补齐 notes 表新增列
        note_cols = {row["name"] for row in conn.execute("PRAGMA table_info(notes)").fetchall()}
        if "space_id" not in note_cols:
            conn.execute("ALTER TABLE notes ADD COLUMN space_id INTEGER")
        if "subject" not in note_cols:
            conn.execute("ALTER TABLE notes ADD COLUMN subject TEXT DEFAULT ''")

        # 7. 阶段 2：备考与备赛学习空间表
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS learning_spaces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                mode_type TEXT NOT NULL DEFAULT 'exam',
                target_date TEXT DEFAULT '',
                current_stage INTEGER NOT NULL DEFAULT 1,
                stages_json TEXT DEFAULT '[]',
                description TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # 8. 阶段 2：学习空间待办清单表
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS space_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                space_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                tag TEXT DEFAULT '',
                is_done INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(space_id) REFERENCES learning_spaces(id) ON DELETE CASCADE
            )
            """
        )

        # 9. 阶段 2（方案 B）：红绿知识地图节点表
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS knowledge_nodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                space_id INTEGER,
                subject TEXT NOT NULL DEFAULT '通用',
                name TEXT NOT NULL,
                mastery INTEGER NOT NULL DEFAULT 50,
                linked_note_ids_json TEXT DEFAULT '[]',
                related_node_ids_json TEXT DEFAULT '[]',
                updated_at TEXT NOT NULL
            )
            """
        )

        # 10. 阶段 2：记忆闪卡表（内置防遗忘调度字段）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS flashcards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                note_id INTEGER,
                wrong_question_id INTEGER,
                subject TEXT NOT NULL DEFAULT '综合',
                front TEXT NOT NULL,
                back TEXT NOT NULL,
                tip TEXT DEFAULT '',
                stability REAL NOT NULL DEFAULT 1.0,
                difficulty REAL NOT NULL DEFAULT 5.0,
                reps INTEGER NOT NULL DEFAULT 0,
                lapses INTEGER NOT NULL DEFAULT 0,
                due_date TEXT NOT NULL,
                last_reviewed_at TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )

        # 安全迁移：兼容已有旧库，为 flashcards 表补充 wrong_question_id 列以关联来源错题
        fc_cols = {row["name"] for row in conn.execute("PRAGMA table_info(flashcards)").fetchall()}
        if "wrong_question_id" not in fc_cols:
            conn.execute("ALTER TABLE flashcards ADD COLUMN wrong_question_id INTEGER")

        # 11. 阶段 2：错题复盘本表
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS wrong_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL DEFAULT '综合',
                question TEXT NOT NULL,
                options_json TEXT DEFAULT '[]',
                correct_answer TEXT NOT NULL,
                user_answer TEXT DEFAULT '',
                explanation TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'todo',
                created_at TEXT NOT NULL
            )
            """
        )

        # 12. 阶段 2（方案 C）：专注计时记录表
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS focus_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_title TEXT NOT NULL,
                subject TEXT DEFAULT '专注学习',
                duration_minutes INTEGER NOT NULL,
                session_date TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )

        # 13. 阶段 2（方案 C）：每日学习活跃度汇总表（驱动 84 天打卡热力图与连续打卡天数）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_activity (
                activity_date TEXT PRIMARY KEY,
                focus_minutes INTEGER NOT NULL DEFAULT 0,
                cards_reviewed INTEGER NOT NULL DEFAULT 0,
                quizzes_done INTEGER NOT NULL DEFAULT 0
            )
            """
        )

        # 14. 阶段 2（方案 D）：自定义考试科目表
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS exam_subjects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                color TEXT NOT NULL DEFAULT '#4F46E5',
                created_at TEXT NOT NULL
            )
            """
        )

        # 15. 阶段 2（方案 D）：历次考试成绩记录表
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS exam_scores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_name TEXT NOT NULL,
                exam_name TEXT NOT NULL,
                raw_score REAL NOT NULL,
                full_score REAL NOT NULL DEFAULT 100,
                percent_score REAL NOT NULL,
                exam_date TEXT NOT NULL,
                note TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )

        # 16. 阶段 3：情报雷达监控源表（支持网页列表、单页变动、RSS 订阅与 A 股实时行情，周期可自主设置）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS radar_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                monitor_type TEXT NOT NULL DEFAULT 'list',
                fetch_engine TEXT NOT NULL DEFAULT 'auto',
                css_selector TEXT DEFAULT '',
                keywords_include TEXT DEFAULT '',
                keywords_exclude TEXT DEFAULT '',
                schedule_type TEXT NOT NULL DEFAULT 'interval',
                interval_minutes INTEGER NOT NULL DEFAULT 60,
                daily_times_json TEXT DEFAULT '["08:30","18:00"]',
                stock_alert_pct REAL NOT NULL DEFAULT 0.0,
                auto_to_inbox INTEGER NOT NULL DEFAULT 1,
                auto_push INTEGER NOT NULL DEFAULT 1,
                use_ai_filter INTEGER NOT NULL DEFAULT 1,
                is_enabled INTEGER NOT NULL DEFAULT 1,
                last_checked_at TEXT DEFAULT '',
                next_check_at TEXT DEFAULT '',
                last_status TEXT NOT NULL DEFAULT 'idle',
                last_error TEXT DEFAULT '',
                last_hash TEXT DEFAULT '',
                last_item_count INTEGER NOT NULL DEFAULT 0,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # 17. 阶段 3：情报雷达命中条目表（按 source_id + item_key 唯一去重）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS radar_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id INTEGER NOT NULL,
                item_key TEXT NOT NULL,
                title TEXT NOT NULL,
                item_url TEXT DEFAULT '',
                summary TEXT DEFAULT '',
                ai_relevance INTEGER NOT NULL DEFAULT 80,
                raw_snippet TEXT DEFAULT '',
                published_at TEXT DEFAULT '',
                pushed INTEGER NOT NULL DEFAULT 0,
                inbox_item_id INTEGER,
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(source_id) REFERENCES radar_sources(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_radar_items_unique ON radar_items(source_id, item_key)"
        )

        # 18. 阶段 3：全渠道主动推送配置表（支持企微/钉钉/飞书/微信推送/ntfy/Bark/桌面弹窗等）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS push_channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                channel_type TEXT NOT NULL,
                config_json TEXT NOT NULL DEFAULT '{}',
                scenes_json TEXT NOT NULL DEFAULT '["course","ddl","radar","digest"]',
                is_enabled INTEGER NOT NULL DEFAULT 1,
                last_tested_at TEXT DEFAULT '',
                last_test_ok INTEGER NOT NULL DEFAULT 0,
                last_error TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # 19. 阶段 3：推送流水日志与防重复幂等表
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notification_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dedup_key TEXT DEFAULT '',
                scene TEXT NOT NULL,
                channel_id INTEGER,
                channel_name TEXT DEFAULT '',
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'sent',
                error_msg TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_notif_dedup_key ON notification_logs(dedup_key)"
        )

        # 20. 阶段 3：解零 AI 机器人双向对话历史表（同时承载网页端与微信端上下文）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bot_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL DEFAULT 'web_default',
                channel TEXT NOT NULL DEFAULT 'web',
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                actions_json TEXT DEFAULT '[]',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_bot_msg_session ON bot_messages(session_id, id)"
        )

        # 20.5 阶段 4：每周 AI 学业体检周报表
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS weekly_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                week_label TEXT NOT NULL,
                headline TEXT NOT NULL,
                metrics_json TEXT NOT NULL DEFAULT '{}',
                praises_json TEXT NOT NULL DEFAULT '[]',
                alerts_json TEXT NOT NULL DEFAULT '[]',
                actions_json TEXT NOT NULL DEFAULT '[]',
                markdown_report TEXT NOT NULL DEFAULT '',
                pushed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )

        # 20.6 阶段 4：乐高自定义 API 技能插槽表（允许用户零代码给 AI 装新工具）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS custom_api_skills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                skill_key TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                method TEXT NOT NULL DEFAULT 'GET',
                url_template TEXT NOT NULL,
                headers_json TEXT NOT NULL DEFAULT '{}',
                body_template TEXT NOT NULL DEFAULT '',
                params_schema_json TEXT NOT NULL DEFAULT '[]',
                response_hint TEXT NOT NULL DEFAULT '',
                is_enabled INTEGER NOT NULL DEFAULT 1,
                is_preset INTEGER NOT NULL DEFAULT 0,
                last_called_at TEXT DEFAULT '',
                last_status TEXT DEFAULT '',
                last_error TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # 20.7 万能学习画布：真实 LLM Token 消耗记录表（记账透明，绝不暗中偷跑）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS llm_usage_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider TEXT NOT NULL DEFAULT '',
                model_name TEXT NOT NULL DEFAULT '',
                scene TEXT NOT NULL DEFAULT 'general',
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                total_tokens INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )

        # 20.8 万能学习画布：动态学习工具表（存蓝图配方、整卷计时/交互开关与模考成绩单状态，日常运行 0 Token）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS studio_tools (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tool_key TEXT UNIQUE NOT NULL,
                nav_label TEXT NOT NULL,
                title TEXT NOT NULL,
                subtitle TEXT DEFAULT '',
                features_json TEXT NOT NULL DEFAULT '{}',
                sections_json TEXT NOT NULL DEFAULT '[]',
                syllabus_context TEXT DEFAULT '',
                exam_state_json TEXT NOT NULL DEFAULT '{}',
                is_preset INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # 安全迁移：兼容已有旧库，为 studio_tools 表补充 exam_state_json 列保存交卷报告
        st_cols = {row["name"] for row in conn.execute("PRAGMA table_info(studio_tools)").fetchall()}
        if "exam_state_json" not in st_cols:
            conn.execute("ALTER TABLE studio_tools ADD COLUMN exam_state_json TEXT NOT NULL DEFAULT '{}'")

        # 20.9 万能学习画布：每道题槽位与用户作答存档表（支持 100 题按需分批懒加载与断点续做）
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS studio_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tool_id INTEGER NOT NULL,
                global_index INTEGER NOT NULL,
                section_id TEXT NOT NULL,
                section_name TEXT NOT NULL,
                atom_type TEXT NOT NULL,
                points INTEGER NOT NULL DEFAULT 5,
                loaded INTEGER NOT NULL DEFAULT 1,
                content_json TEXT NOT NULL DEFAULT '{}',
                user_state_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(tool_id) REFERENCES studio_tools(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_studio_items_tool_idx ON studio_items(tool_id, global_index)"
        )

        # 20.10 无电子版教材动态目录树表
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS textbook_syllabi (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_title TEXT NOT NULL,
                chapters_json TEXT NOT NULL DEFAULT '[]',
                style_notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # 21. 若默认设置项尚不存在，则写入初始值（使用 INSERT OR IGNORE 避免覆盖用户已改过的配置）
        ts = now_iso()
        for key, value in DEFAULT_APP_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)",
                (key, value, ts),
            )

        # 21.5 阶段 4：初始化 3 个零门槛免费乐高 API 积木预设（使用 INSERT OR IGNORE 保留用户修改）
        preset_skills = [
            (
                "weather_open_meteo",
                "🌤️ 实时天气查询（免 Key）",
                "查询中国或全球主要城市的实时温度、天气和降雨概率，判断明天早八要不要带伞",
                "GET",
                "https://api.open-meteo.com/v1/forecast?city={city}",
                "{}",
                "",
                '[{"name":"city","label":"城市名","default":"杭州","required":true}]',
                "返回城市温度、天气状况与今日降雨概率",
                1,
                1,
            ),
            (
                "wiki_summary",
                "📚 维基百科词条速查（免 Key）",
                "快速查询陌生专业名词或概念的一句话百科解释",
                "GET",
                "https://zh.wikipedia.org/api/rest_v1/page/summary/{topic}",
                '{"Accept":"application/json"}',
                "",
                '[{"name":"topic","label":"查询词条","default":"费曼学习法","required":true}]',
                "提取词条标题与摘要段落",
                1,
                1,
            ),
            (
                "custom_webhook_demo",
                "🔔 自定义 Webhook 示例（可照抄改造）",
                "向任意 HTTP 接口发送 JSON 数据（测试示例使用 httpbin.org 回显接口）",
                "POST",
                "https://httpbin.org/post",
                '{"Content-Type":"application/json"}',
                '{"source":"ScholarPilot","message":"{message}"}',
                '[{"name":"message","label":"发送内容","default":"你好 ScholarPilot","required":true}]',
                "返回服务端收到的回显 JSON",
                0,
                1,
            ),
        ]
        for sk in preset_skills:
            conn.execute(
                """
                INSERT OR IGNORE INTO custom_api_skills (
                    skill_key, name, description, method, url_template, headers_json,
                    body_template, params_schema_json, response_hint, is_enabled, is_preset,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*sk, ts, ts),
            )

        # 22. 执行版本化数据库迁移（含历史列补齐、FTS5 虚拟表等）
        _run_schema_migrations(conn)

        # 23. 兼容清理：把早期未改过的旧默认机器人名字/人设升级为通用默认值，绝不覆盖用户自主改过的内容
        conn.execute(
            "UPDATE app_settings SET value = ?, updated_at = ? WHERE key = 'bot_name' AND value = '解零'",
            (DEFAULT_APP_SETTINGS["bot_name"], ts),
        )
        conn.execute(
            "UPDATE app_settings SET value = ?, updated_at = ? WHERE key = 'bot_persona' AND value LIKE '你是解零，ScholarPilot%'",
            (DEFAULT_APP_SETTINGS["bot_persona"], ts),
        )


def record_daily_activity(
    conn: sqlite3.Connection,
    focus_minutes: int = 0,
    cards_reviewed: int = 0,
    quizzes_done: int = 0,
    target_date: str | None = None,
) -> None:
    """原子累加指定日期（默认今天）的专注分钟数、复习闪卡数或自测题数，用于热力图与连续打卡统计。"""
    day_str = target_date or datetime.now().strftime("%Y-%m-%d")
    conn.execute(
        """
        INSERT INTO daily_activity (activity_date, focus_minutes, cards_reviewed, quizzes_done)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(activity_date) DO UPDATE SET
            focus_minutes = focus_minutes + excluded.focus_minutes,
            cards_reviewed = cards_reviewed + excluded.cards_reviewed,
            quizzes_done = quizzes_done + excluded.quizzes_done
        """,
        (day_str, max(0, focus_minutes), max(0, cards_reviewed), max(0, quizzes_done)),
    )
