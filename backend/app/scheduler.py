"""
ScholarPilot 阶段 3 后台轻量级定时调度引擎
职责：
- 随 FastAPI lifespan 自动在后台常驻运行，零 Redis/Celery 外部重依赖；
- 每 30 秒巡检一次：
  1. 今日上课前提醒（由后端主动推送到微信/群机器人/桌面）；
  2. 重大事件 DDL 阶梯预警（3 天 / 1 天 / 当天）；
  3. 每日早报 & 晚报自动播报；
  4. 到期的情报雷达监控源自动抓取与推送。
"""

import asyncio
from datetime import date, datetime, timedelta
from typing import Any

from app.database import db_session, now_iso
from app.logger import get_logger
from app.notifier import build_daily_digest, dispatch_notification
from app.radar_engine import run_radar_check
from app.routers.phase4 import create_local_snapshot
from app.study_coach import generate_weekly_report
from app.utils import calc_current_week, course_matches_week, enrich_event_row, get_app_settings_map

logger = get_logger("scheduler")


class BackgroundScheduler:
    """单实例 asyncio 后台调度器（异常隔离，单任务报错绝不拖垮整个主循环）。"""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()
        self._running = False
        self._tick_count = 0
        self._last_tick_at = ""
        self._last_error = ""
        # 限制同时抓取网页的雷达并发数，防止一口气打开太多连接或浏览器实例
        self._radar_sem = asyncio.Semaphore(2)

    def start(self) -> None:
        """在 FastAPI 事件循环中拉起后台轮询协程。"""
        if self._task and not self._task.done():
            return
        self._stop_event.clear()
        self._running = True
        self._task = asyncio.create_task(self._loop(), name="sp-background-scheduler")

    async def stop(self) -> None:
        """应用退出时优雅停止后台协程。"""
        self._running = False
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def get_status(self) -> dict[str, Any]:
        """向前端主动推送页汇报后台引擎实时健康状态。"""
        with db_session() as conn:
            active_radar = conn.execute(
                "SELECT COUNT(*) FROM radar_sources WHERE is_enabled = 1"
            ).fetchone()[0]
            next_row = conn.execute(
                "SELECT next_check_at FROM radar_sources WHERE is_enabled = 1 AND next_check_at != '' ORDER BY next_check_at ASC LIMIT 1"
            ).fetchone()
        return {
            "running": self._running and bool(self._task and not self._task.done()),
            "tick_count": self._tick_count,
            "last_tick_at": self._last_tick_at,
            "last_error": self._last_error,
            "active_radar_count": active_radar,
            "next_radar_check_at": next_row["next_check_at"] if next_row else "",
        }

    async def _loop(self) -> None:
        """主调度循环：首次等待 6 秒让服务完全就绪，随后每 30 秒轮询一次。"""
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=6.0)
            return
        except asyncio.TimeoutError:
            pass

        while not self._stop_event.is_set():
            try:
                await self._tick()
                self._last_error = ""
            except Exception as exc:
                self._last_error = str(exc)[:240]
                logger.exception("后台调度巡检单轮执行异常：%s", exc)

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=30.0)
            except asyncio.TimeoutError:
                continue

    async def _tick(self) -> None:
        """单轮调度巡检入口。"""
        self._tick_count += 1
        self._last_tick_at = now_iso()

        with db_session() as conn:
            settings = get_app_settings_map(conn)

        await self._check_course_reminders(settings)
        await self._check_timed_event_reminders(settings)
        await self._check_ddl_reminders(settings)
        await self._check_daily_digests(settings)
        await self._check_weekly_report(settings)
        await self._check_auto_backup(settings)
        await self._check_due_radars()

    async def _check_course_reminders(self, settings: dict[str, str]) -> None:
        """检查今日即将开始的课程，到点时主动推送提醒。"""
        if settings.get("course_push_enabled", "1") != "1":
            return

        now_dt = datetime.now()
        today = now_dt.date()
        today_str = today.isoformat()
        now_minutes = now_dt.hour * 60 + now_dt.minute
        lead = max(0, min(120, int(settings.get("reminder_minutes_before", "15") or "15")))
        current_week = calc_current_week(settings.get("semester_start_date", ""), today)

        with db_session() as conn:
            rows = conn.execute(
                "SELECT * FROM courses WHERE day_of_week = ? ORDER BY start_time ASC",
                (today.weekday() + 1,),
            ).fetchall()

        for r in rows:
            c = dict(r)
            if not course_matches_week(c, current_week):
                continue
            try:
                hh, mm = map(int, c["start_time"].split(":"))
            except Exception:
                continue
            diff = (hh * 60 + mm) - now_minutes
            if 0 <= diff <= lead:
                title = f"⏰ 还有 {diff} 分钟上课：《{c['name']}》"
                body = (
                    f"上课时间：{c['start_time']} - {c['end_time']}\n"
                    f"上课地点：{c.get('location') or '教室待补充'}\n"
                    f"任课老师：{c.get('teacher') or '未填写'}"
                )
                await dispatch_notification(
                    scene="course",
                    title=title,
                    content=body,
                    dedup_key=f"course_{today_str}_{c['id']}",
                )

    async def _check_timed_event_reminders(self, settings: dict[str, str]) -> None:
        """检查今日带有具体时分的未完成日程，临近开始前按提前分钟数主动推送提醒。"""
        now_dt = datetime.now()
        today_str = now_dt.date().isoformat()
        now_minutes = now_dt.hour * 60 + now_dt.minute
        # 复用全局设置的提前提醒分钟数（默认 15 分钟）
        lead = max(0, min(120, int(settings.get("reminder_minutes_before", "15") or "15")))

        with db_session() as conn:
            rows = conn.execute(
                "SELECT * FROM events WHERE status = 'todo' AND substr(event_date, 1, 10) = ?",
                (today_str,),
            ).fetchall()

        for r in rows:
            ev = enrich_event_row(r)
            event_time = ev.get("event_time") or ""
            if not event_time:
                continue
            try:
                hh, mm = map(int, event_time.split(":"))
            except Exception:
                continue
            diff = (hh * 60 + mm) - now_minutes
            # 仅在临近开始窗口内发送，并通过 dedup_key 保证当天同一日程只推一次
            if 0 <= diff <= lead:
                title = f"⏰ 还有 {diff} 分钟开始日程：《{ev['title']}》"
                body = (
                    f"日程时间：{ev['event_date']}\n"
                    f"分类：{ev['category']}\n"
                    f"说明：{ev.get('description') or '请提前做好准备'}"
                )
                await dispatch_notification(
                    scene="ddl",
                    title=title,
                    content=body,
                    dedup_key=f"event_time_{today_str}_{ev['id']}",
                )

    async def _check_ddl_reminders(self, settings: dict[str, str]) -> None:
        """检查未完成大事 DDL，按配置的提前天数阶梯提醒。"""
        raw_days = settings.get("ddl_alert_days", "3,1,0")
        alert_days: set[int] = set()
        for seg in raw_days.split(","):
            seg = seg.strip()
            if seg.lstrip("-").isdigit():
                alert_days.add(int(seg))
        if not alert_days:
            return

        today_str = date.today().isoformat()
        with db_session() as conn:
            rows = conn.execute("SELECT * FROM events WHERE status = 'todo'").fetchall()

        for r in rows:
            ev = enrich_event_row(r)
            d_left = int(ev["days_left"])
            if d_left in alert_days:
                tag = "今天截止！" if d_left == 0 else f"还剩 {d_left} 天截止"
                title = f"🚨 DDL 预警（{tag}）：{ev['title']}"
                body = f"截止日期：{ev['event_date']}\n分类：{ev['category']}\n说明：{ev.get('description') or '请及时确认提交要求'}"
                await dispatch_notification(
                    scene="ddl",
                    title=title,
                    content=body,
                    dedup_key=f"ddl_{today_str}_{ev['id']}_{d_left}",
                )

    async def _check_daily_digests(self, settings: dict[str, str]) -> None:
        """检查是否到了早报 / 晚报播报窗口（支持开机错过时间窗后的当天自动补发，每天严格幂等一次）。"""
        now_dt = datetime.now()
        today_str = now_dt.date().isoformat()
        now_min = now_dt.hour * 60 + now_dt.minute
        catchup_on = settings.get("digest_catchup_enabled", "1") == "1"

        for mode, enabled_key, time_key in (
            ("morning", "digest_morning_enabled", "digest_morning_time"),
            ("evening", "digest_evening_enabled", "digest_evening_time"),
        ):
            if settings.get(enabled_key, "1") != "1":
                continue
            target_hhmm = (settings.get(time_key) or ("07:50" if mode == "morning" else "21:30")).strip()
            try:
                hh, mm = map(int, target_hhmm.split(":"))
            except Exception:
                continue
            target_min = hh * 60 + mm
            max_min = (14 * 60 if mode == "morning" else 23 * 60 + 55) if catchup_on else (target_min + 20)
            if not (target_min <= now_min <= max_min):
                continue

            dedup = f"digest_{mode}_{today_str}"
            with db_session() as conn:
                already = conn.execute(
                    "SELECT 1 FROM notification_logs WHERE dedup_key = ? AND status = 'sent' LIMIT 1",
                    (dedup,),
                ).fetchone()
                if already:
                    continue
                title, body = await build_daily_digest(conn, mode)
            await dispatch_notification(
                scene="digest",
                title=title,
                content=body,
                dedup_key=dedup,
            )

    async def _check_weekly_report(self, settings: dict[str, str]) -> None:
        """阶段 4：每周日晚定时生成学业体检周报，支持周一中午 12 点前开机自动补发（每周严格幂等一次）。"""
        if settings.get("weekly_report_enabled", "1") != "1":
            return
        now_dt = datetime.now()
        catchup_on = settings.get("digest_catchup_enabled", "1") == "1"
        target_hhmm = (settings.get("weekly_report_time") or "20:30").strip()
        try:
            hh, mm = map(int, target_hhmm.split(":"))
        except Exception:
            return
        now_min = now_dt.hour * 60 + now_dt.minute
        target_min = hh * 60 + mm

        wd = now_dt.weekday()  # 6=周日, 0=周一
        if wd == 6:
            if catchup_on:
                if now_min < target_min:
                    return
            elif not (0 <= (now_min - target_min) <= 20):
                return
            report_day = now_dt.date()
        elif wd == 0 and catchup_on and now_min <= 12 * 60:
            # 周一上午开机补发昨天（周日）未推送的周报，沿用周日所在周编号保持幂等
            report_day = now_dt.date() - timedelta(days=1)
        else:
            return

        iso_year, iso_week, _ = report_day.isocalendar()
        dedup = f"weekly_report_{iso_year}_W{iso_week:02d}"
        with db_session() as conn:
            already = conn.execute(
                "SELECT 1 FROM notification_logs WHERE dedup_key = ? AND status = 'sent' LIMIT 1",
                (dedup,),
            ).fetchone()
            if already:
                return
            report = await generate_weekly_report(conn, save=True)
        await dispatch_notification(
            scene="digest",
            title=f"🩺 ScholarPilot 每周学业体检（{report['week_label']}）",
            content=report["markdown_report"],
            dedup_key=dedup,
        )

    async def _check_auto_backup(self, settings: dict[str, str]) -> None:
        """阶段 4：每周自动在 D 盘 data/backups/ 拍一份本地备份快照（最多保留 5 份，不占 C 盘）。"""
        if settings.get("auto_backup_enabled", "1") != "1":
            return
        today = date.today()
        last_str = (settings.get("last_auto_backup_date") or "").strip()
        need_backup = False
        if not last_str:
            need_backup = True
        else:
            try:
                last_date = date.fromisoformat(last_str[:10])
                if (today - last_date).days >= 7:
                    need_backup = True
            except ValueError:
                need_backup = True

        if not need_backup:
            return
        create_local_snapshot(prefix="auto", max_keep=5)
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES ('last_auto_backup_date', ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (today.isoformat(), now_iso()),
            )

    async def _check_due_radars(self) -> None:
        """找出所有已到点待巡检的雷达源并限流并发执行。"""
        now_str = now_iso()
        with db_session() as conn:
            rows = conn.execute(
                """
                SELECT id FROM radar_sources
                WHERE is_enabled = 1 AND (next_check_at = '' OR next_check_at <= ?)
                ORDER BY next_check_at ASC
                LIMIT 6
                """,
                (now_str,),
            ).fetchall()

        if not rows:
            return

        async def _guarded_run(sid: int) -> None:
            async with self._radar_sem:
                await run_radar_check(sid, manual=False)

        await asyncio.gather(*(_guarded_run(int(r["id"])) for r in rows), return_exceptions=True)


# 全局单实例调度器
background_scheduler = BackgroundScheduler()
