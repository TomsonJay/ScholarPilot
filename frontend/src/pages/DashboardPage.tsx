import { useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Calendar,
  CheckCircle2,
  Clock,
  Inbox,
  KeyRound,
  MapPin,
  Sparkles,
  Target,
  TrendingUp,
  Wand2,
  Zap,
} from "lucide-react";
import { api } from "../api";
import { WeeklyCoachCard } from "../components/WeeklyCoachCard";
import type { DashboardData, SourceType, TabKey } from "../types";

interface Props {
  dashboard: DashboardData | null;
  onRefresh: () => void;
  onNavigate: (tab: TabKey) => void;
}

/** 依据当前小时生成自然问候语 */
function getGreeting(): string {
  const hour = new Date().getHours();
  if (hour < 11) return "早安";
  if (hour < 14) return "午安";
  if (hour < 19) return "下午好";
  return "晚上好";
}

/** 将事件分类英文值转为中文标签 */
const EVENT_CATEGORY_LABEL: Record<string, string> = {
  competition: "竞赛",
  exam: "考试",
  policy: "政策手续",
  homework: "作业",
  personal: "个人",
};

export function DashboardPage({ dashboard, onRefresh, onNavigate }: Props) {
  // 首页随手记输入框状态
  const [quickText, setQuickText] = useState("");
  const [quickSource, setQuickSource] = useState<SourceType>("manual");
  const [submitting, setSubmitting] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  if (!dashboard) {
    return (
      <div className="py-16 text-center text-slate-400 text-sm">
        正在加载今日驾驶舱数据...
      </div>
    );
  }

  const isAllEmpty =
    dashboard.stats.total_courses_count === 0 &&
    dashboard.stats.todo_events_count === 0 &&
    dashboard.stats.active_inbox_count === 0;

  // 首页一键随手记（直接调用收集箱接口，有 Key 时自动 AI 提炼）
  const handleQuickCapture = async () => {
    if (!quickText.trim()) return;
    setSubmitting(true);
    setFeedback(null);
    try {
      const res = await api.createInbox({
        title: "",
        raw_content: quickText.trim(),
        source_type: quickSource,
        auto_analyze: true,
      });
      setQuickText("");
      setFeedback({
        type: "ok",
        text: res.notice || `已整理并收录《${res.item.title}》，可在信息收集箱查看详情！`,
      });
      onRefresh();
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "保存失败，请稍后重试",
      });
    } finally {
      setSubmitting(false);
    }
  };

  // 一键载入体验示例数据
  const handleSeedDemo = async () => {
    setSeeding(true);
    setFeedback(null);
    try {
      const res = await api.seedDemoData();
      setFeedback({ type: "ok", text: res.message });
      onRefresh();
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "载入示例数据失败",
      });
    } finally {
      setSeeding(false);
    }
  };

  // 在首页直接勾选完成某个日程
  const handleToggleEvent = async (id: number) => {
    try {
      await api.toggleEvent(id);
      onRefresh();
    } catch {
      // 忽略瞬时错误
    }
  };

  return (
    <div className="space-y-6">
      {/* 1. 顶部暖心问候与统计卡片 */}
      <section className="rounded-2xl bg-gradient-to-r from-indigo-600 via-indigo-500 to-sky-500 text-white p-5 md:p-6 shadow-sm">
        <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
          <div>
            <div className="text-indigo-100 text-xs md:text-sm font-medium">
              {dashboard.today_date} · {dashboard.weekday_cn} · 第 {dashboard.current_week} 教学周
            </div>
            <h1 className="text-xl md:text-2xl font-bold mt-1">
              {getGreeting()}，解汤姆！今天也要稳稳推进 ✨
            </h1>
            <p className="text-indigo-100/90 text-xs md:text-sm mt-1">
              今日 {dashboard.stats.today_courses_count} 节课 · {dashboard.stats.today_events_count ?? 0} 项日程，临近截止事项{" "}
              {dashboard.stats.urgent_events_count} 件，待背闪卡 {dashboard.stats.due_cards_count ?? 0} 张，已连续打卡{" "}
              {dashboard.stats.streak_days ?? 0} 天。
            </p>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 shrink-0">
            <div className="rounded-xl bg-white/15 backdrop-blur-xs px-3.5 py-2.5">
              <div className="text-xs text-indigo-100">今日日程</div>
              <div className="text-xl font-bold mt-0.5">
                {dashboard.stats.today_courses_count + (dashboard.stats.today_events_count ?? 0)}
              </div>
            </div>
            <div className="rounded-xl bg-white/15 backdrop-blur-xs px-3.5 py-2.5">
              <div className="text-xs text-indigo-100">7天内急事</div>
              <div className="text-xl font-bold mt-0.5">{dashboard.stats.urgent_events_count}</div>
            </div>
            <div className="rounded-xl bg-white/15 backdrop-blur-xs px-3.5 py-2.5">
              <div className="text-xs text-indigo-100">今日待背闪卡</div>
              <div className="text-xl font-bold mt-0.5">{dashboard.stats.due_cards_count ?? 0}</div>
            </div>
            <div className="rounded-xl bg-white/15 backdrop-blur-xs px-3.5 py-2.5">
              <div className="text-xs text-indigo-100">知识笔记</div>
              <div className="text-xl font-bold mt-0.5">{dashboard.stats.notes_count}</div>
            </div>
          </div>
        </div>
      </section>

      {/* 阶段 2 学习工具快捷直达条 */}
      <section className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {[
          { tab: "notes" as TabKey, icon: BookOpen, title: "知识笔记 / 消化炉", desc: "PDF/板书一键出笔记", cls: "text-indigo-600 bg-indigo-50" },
          { tab: "spaces" as TabKey, icon: Target, title: "备考与备赛", desc: "红绿地图 + 模拟答辩", cls: "text-sky-600 bg-sky-50" },
          { tab: "flashcards" as TabKey, icon: Zap, title: "记忆闪卡", desc: `今日待背 ${dashboard.stats.due_cards_count ?? 0} 张`, cls: "text-amber-600 bg-amber-50" },
          { tab: "scores" as TabKey, icon: TrendingUp, title: "成绩趋势 / 专注", desc: "折线图追踪每次进步", cls: "text-emerald-600 bg-emerald-50" },
        ].map((card) => {
          const Icon = card.icon;
          return (
            <button
              key={card.tab}
              onClick={() => onNavigate(card.tab)}
              className="rounded-2xl bg-white border border-slate-200/80 p-3.5 text-left hover:border-indigo-300 hover:shadow-xs transition flex items-center gap-3 cursor-pointer"
            >
              <div className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${card.cls}`}>
                <Icon className="w-4.5 h-4.5" />
              </div>
              <div className="min-w-0">
                <div className="font-semibold text-xs sm:text-sm text-slate-900 truncate">{card.title}</div>
                <div className="text-[11px] text-slate-500 truncate mt-0.5">{card.desc}</div>
              </div>
            </button>
          );
        })}
      </section>

      {/* 2. 引导横幅：尚未配置 API Key 或完全空白时提供友好一步操作 */}
      {!dashboard.llm_ready && (
        <div className="rounded-2xl bg-amber-50 border border-amber-200/80 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-3">
            <KeyRound className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
            <div className="text-sm">
              <div className="font-semibold text-amber-900">还没有接入大模型 API Key 哦</div>
              <div className="text-amber-700 text-xs mt-0.5">
                把你手头的 DeepSeek Key（或 Gemini Key）填进去，就能开启自动总结通知、提炼日期和 AI 识课表啦！
              </div>
            </div>
          </div>
          <button
            onClick={() => onNavigate("settings")}
            className="shrink-0 inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-amber-600 text-white text-xs font-medium hover:bg-amber-700 transition cursor-pointer"
          >
            去填 API Key
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {isAllEmpty && (
        <div className="rounded-2xl bg-white border border-slate-200 p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 shadow-2xs">
          <div className="flex items-start gap-3">
            <Wand2 className="w-5 h-5 text-indigo-600 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold text-slate-900 text-sm">初次见面，驾驶舱还是空的～</div>
              <div className="text-xs text-slate-500 mt-1">
                你可以直接下方粘贴一段通知开始使用，或者先点右侧按钮载入一套示范课表与竞赛 DDL 体验效果（随时可一键清空）。
              </div>
            </div>
          </div>
          <button
            onClick={handleSeedDemo}
            disabled={seeding}
            className="shrink-0 px-4 py-2 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold transition cursor-pointer disabled:opacity-50"
          >
            {seeding ? "载入中..." : "✨ 载入体验示例数据"}
          </button>
        </div>
      )}

      {/* 3. 首页快捷随手记 / 通知速贴框 */}
      <section className="rounded-2xl bg-white border border-slate-200/80 p-4 md:p-5 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4.5 h-4.5 text-indigo-600" />
            <h2 className="font-semibold text-slate-900 text-sm md:text-base">随手一贴，AI 帮你理清要点与截止时间</h2>
          </div>
          <div className="flex items-center gap-1.5 text-xs">
            {(
              [
                ["manual", "随手记"],
                ["competition", "竞赛通知"],
                ["policy", "学校政策"],
                ["wechat", "微信转发"],
                ["dingtalk", "钉钉转发"],
              ] as Array<[SourceType, string]>
            ).map(([val, label]) => (
              <button
                key={val}
                onClick={() => setQuickSource(val)}
                className={`px-2.5 py-1 rounded-lg transition cursor-pointer ${
                  quickSource === val
                    ? "bg-indigo-600 text-white font-medium"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <textarea
          rows={3}
          value={quickText}
          onChange={(e) => setQuickText(e.target.value)}
          placeholder="把竞赛通知、奖学金政策、群里发的消息或者突然冒出来的学习灵感贴到这里..."
          className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:bg-white transition"
        />

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <span className="text-xs text-slate-400">
            {dashboard.llm_ready
              ? "已连接大模型，保存时会自动总结、抽重点并识别截止日期"
              : "当前未填 Key，点击后先稳妥保存原文，配好 Key 再点解析"}
          </span>
          <button
            onClick={handleQuickCapture}
            disabled={submitting || !quickText.trim()}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 transition cursor-pointer"
          >
            <Sparkles className="w-4 h-4" />
            {submitting ? "正在整理..." : "存入并 AI 整理"}
          </button>
        </div>

        {feedback && (
          <div
            className={`mt-3 px-3.5 py-2.5 rounded-xl text-xs ${
              feedback.type === "ok" ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"
            }`}
          >
            {feedback.text}
          </div>
        )}
      </section>

      {/* 4. 双列主看板：今日日程（课程+日程） + 重大事件倒计时 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* 左列：今日日程时间轴 */}
        <section className="rounded-2xl bg-white border border-slate-200/80 p-4 md:p-5 shadow-2xs flex flex-col">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Clock className="w-4.5 h-4.5 text-indigo-600" />
              <h2 className="font-semibold text-slate-900">今日日程（{dashboard.weekday_cn}）</h2>
            </div>
            <button
              onClick={() => onNavigate("schedule")}
              className="text-xs text-indigo-600 hover:underline flex items-center gap-1 cursor-pointer"
            >
              查看日程表 <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>

          {dashboard.today_courses.length === 0 && (dashboard.today_events?.length ?? 0) === 0 ? (
            <div className="flex-1 py-10 text-center text-slate-400 text-sm">
              今天第 {dashboard.current_week} 周没有排课或日程，适合专心推进竞赛或复习！
            </div>
          ) : (
            <div className="space-y-3">
              {/* 将今日日程事件与今日课程按时间顺序合并展示 */}
              {[
                ...(dashboard.today_events || []).map((ev) => ({
                  kind: "event" as const,
                  sortTime: ev.event_time || "00:00",
                  ev,
                })),
                ...dashboard.today_courses.map((c) => ({
                  kind: "course" as const,
                  sortTime: c.start_time || "08:00",
                  c,
                })),
              ]
                .sort((a, b) => a.sortTime.localeCompare(b.sortTime))
                .map((item) => {
                  if (item.kind === "event") {
                    const ev = item.ev;
                    const isDone = ev.status === "done";
                    return (
                      <div
                        key={`ev-${ev.id}`}
                        className={`rounded-xl border p-3.5 transition flex items-start justify-between gap-3 ${
                          isDone
                            ? "border-slate-100 bg-slate-50/70 opacity-60"
                            : "border-amber-200/90 bg-amber-50/40"
                        }`}
                      >
                        <div className="flex items-start gap-3 min-w-0">
                          <button
                            onClick={() => handleToggleEvent(ev.id)}
                            className={`mt-0.5 transition cursor-pointer shrink-0 ${
                              isDone ? "text-emerald-600" : "text-slate-300 hover:text-emerald-600"
                            }`}
                            title={isDone ? "标为待办" : "标为已完成"}
                          >
                            <CheckCircle2 className="w-4.5 h-4.5" />
                          </button>
                          <div className="min-w-0">
                            <div
                              className={`font-semibold text-sm truncate ${
                                isDone ? "line-through text-slate-500" : "text-slate-900"
                              }`}
                            >
                              {ev.title}
                            </div>
                            <div className="text-xs text-slate-500 mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1">
                              <span className="font-medium text-amber-800">
                                {ev.event_time ? ev.event_time : "全天日程"}
                              </span>
                              <span>{EVENT_CATEGORY_LABEL[ev.category] || ev.category}</span>
                            </div>
                          </div>
                        </div>
                        <span
                          className={`shrink-0 text-[11px] px-2 py-0.5 rounded-full font-medium ${
                            isDone ? "bg-slate-200 text-slate-500" : "bg-amber-100 text-amber-800"
                          }`}
                        >
                          {isDone ? "已完成" : "日程"}
                        </span>
                      </div>
                    );
                  }

                  const c = item.c;
                  const isOngoing = c.time_status === "ongoing";
                  const isFinished = c.time_status === "finished";
                  return (
                    <div
                      key={`course-${c.id}`}
                      className={`rounded-xl border p-3.5 transition flex items-start justify-between gap-3 ${
                        isOngoing
                          ? "border-indigo-300 bg-indigo-50/70"
                          : isFinished
                          ? "border-slate-100 bg-slate-50/70 opacity-65"
                          : "border-slate-200/80 bg-white"
                      }`}
                    >
                      <div className="flex items-start gap-3 min-w-0">
                        <span
                          className="w-1.5 h-11 rounded-full shrink-0 mt-0.5"
                          style={{ backgroundColor: c.color || "#4F46E5" }}
                        />
                        <div className="min-w-0">
                          <div className="font-semibold text-slate-900 text-sm truncate">{c.name}</div>
                          <div className="text-xs text-slate-500 mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
                            <span className="font-medium text-slate-700">
                              {c.start_time} - {c.end_time}
                            </span>
                            {c.period_label && <span>{c.period_label}</span>}
                            {c.location && (
                              <span className="inline-flex items-center gap-0.5">
                                <MapPin className="w-3 h-3" />
                                {c.location}
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                      <span
                        className={`shrink-0 text-[11px] px-2 py-0.5 rounded-full font-medium ${
                          isOngoing
                            ? "bg-indigo-600 text-white"
                            : isFinished
                            ? "bg-slate-200 text-slate-500"
                            : "bg-sky-50 text-sky-700"
                        }`}
                      >
                        {isOngoing ? "上课中" : isFinished ? "已结束" : "待上课"}
                      </span>
                    </div>
                  );
                })}
            </div>
          )}
        </section>

        {/* 右列：重大事件与 DDL 倒计时 */}
        <section className="rounded-2xl bg-white border border-slate-200/80 p-4 md:p-5 shadow-2xs flex flex-col">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Calendar className="w-4.5 h-4.5 text-rose-500" />
              <h2 className="font-semibold text-slate-900">重大事件 & DDL 预警</h2>
            </div>
            <button
              onClick={() => onNavigate("events")}
              className="text-xs text-indigo-600 hover:underline flex items-center gap-1 cursor-pointer"
            >
              全部日程 <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>

          {dashboard.upcoming_events.length === 0 ? (
            <div className="flex-1 py-10 text-center text-slate-400 text-sm">
              暂无待办重大事件，把通知丢进收集箱会自动帮你揪出截止日期～
            </div>
          ) : (
            <div className="space-y-2.5">
              {dashboard.upcoming_events.map((ev) => {
                const badgeClass =
                  ev.urgency === "overdue"
                    ? "bg-rose-100 text-rose-700"
                    : ev.urgency === "urgent"
                    ? "bg-amber-100 text-amber-800"
                    : ev.urgency === "soon"
                    ? "bg-sky-100 text-sky-700"
                    : "bg-slate-100 text-slate-600";
                const daysText =
                  ev.days_left < 0
                    ? `逾期 ${Math.abs(ev.days_left)} 天`
                    : ev.days_left === 0
                    ? "就是今天！"
                    : `剩 ${ev.days_left} 天`;

                return (
                  <div
                    key={ev.id}
                    className="rounded-xl border border-slate-200/70 px-3.5 py-2.5 flex items-center justify-between gap-3 hover:bg-slate-50/70 transition"
                  >
                    <div className="flex items-start gap-2.5 min-w-0">
                      <button
                        onClick={() => handleToggleEvent(ev.id)}
                        className="mt-0.5 text-slate-300 hover:text-emerald-600 transition cursor-pointer shrink-0"
                        title="标记为已完成"
                      >
                        <CheckCircle2 className="w-4.5 h-4.5" />
                      </button>
                      <div className="min-w-0">
                        <div className="text-sm font-medium text-slate-900 truncate">{ev.title}</div>
                        <div className="text-xs text-slate-400 mt-0.5 flex items-center gap-2">
                          <span>{ev.event_date}</span>
                          <span>·</span>
                          <span>{EVENT_CATEGORY_LABEL[ev.category] || ev.category}</span>
                        </div>
                      </div>
                    </div>

                    <span className={`shrink-0 text-xs px-2.5 py-1 rounded-full font-semibold ${badgeClass}`}>
                      {ev.urgency === "overdue" && <AlertTriangle className="w-3 h-3 inline mr-1" />}
                      {daysText}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </div>

      {/* 5. 最近收集箱动态 */}
      <section className="rounded-2xl bg-white border border-slate-200/80 p-4 md:p-5 shadow-2xs">
        <div className="flex items-center justify-between mb-3.5">
          <div className="flex items-center gap-2">
            <Inbox className="w-4.5 h-4.5 text-sky-600" />
            <h2 className="font-semibold text-slate-900">最近整理的日常信息</h2>
          </div>
          <button
            onClick={() => onNavigate("inbox")}
            className="text-xs text-indigo-600 hover:underline flex items-center gap-1 cursor-pointer"
          >
            打开收集箱 <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>

        {dashboard.recent_inbox.length === 0 ? (
          <div className="py-6 text-center text-slate-400 text-sm">
            收集箱里还没有内容，随时粘贴任何竞赛公告、学校文件或笔记碎片进来。
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {dashboard.recent_inbox.map((item) => (
              <div
                key={item.id}
                onClick={() => onNavigate("inbox")}
                className="rounded-xl border border-slate-200/80 p-3.5 hover:border-indigo-300 hover:bg-indigo-50/20 transition cursor-pointer"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="font-medium text-sm text-slate-900 truncate">{item.title}</div>
                  <span className="shrink-0 text-[11px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                    {item.ai_category || item.source_type}
                  </span>
                </div>
                <p className="text-xs text-slate-500 mt-1.5 line-clamp-2">
                  {item.ai_summary || item.raw_content}
                </p>
                <div className="mt-2 flex items-center justify-between text-[11px] text-slate-400">
                  <span>{item.created_at}</span>
                  {item.promoted_to_note_path && (
                    <span className="inline-flex items-center gap-1 text-emerald-600">
                      <BookOpen className="w-3 h-3" /> 已存笔记
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* 阶段 4：每周 AI 学业体检报告 & 考前急救箱 */}
      <WeeklyCoachCard onNavigate={onNavigate} />
    </div>
  );
}
