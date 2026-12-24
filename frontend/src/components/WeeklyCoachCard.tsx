import { useCallback, useEffect, useState } from "react";
import { Activity, AlertTriangle, ArrowRight, Loader2, Send, Sparkles, Stethoscope, X } from "lucide-react";
import { api } from "../api";
import type { ExamRescuePack, TabKey, WeeklyMetrics, WeeklyReport } from "../types";

interface Props {
  onNavigate: (tab: TabKey) => void;
}

/**
 * 阶段 4：每周 AI 学业体检报告 & 考前急救箱卡片（嵌入今日驾驶舱）
 */
export function WeeklyCoachCard({ onNavigate }: Props) {
  const [latestReport, setLatestReport] = useState<WeeklyReport | null>(null);
  const [metrics, setMetrics] = useState<WeeklyMetrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [tip, setTip] = useState<string | null>(null);

  // 考前急救箱弹窗状态
  const [rescueOpen, setRescueOpen] = useState(false);
  const [rescueLoading, setRescueLoading] = useState(false);
  const [rescuePack, setRescuePack] = useState<ExamRescuePack | null>(null);

  const loadReports = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listWeeklyReports();
      setLatestReport(res.reports[0] || null);
      setMetrics(res.current_metrics);
    } catch {
      // 断网离线时静默保留旧态
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  const handleGenerate = async (pushNow: boolean) => {
    setGenerating(true);
    setTip(null);
    try {
      const res = await api.generateWeeklyReport(pushNow);
      setLatestReport(res.report);
      setMetrics(res.report.metrics);
      if (pushNow) {
        const sent = Number((res.push_result as { sent?: number } | null)?.sent || 0);
        setTip(sent > 0 ? "周报已生成并推送到你的手机通道啦！" : "周报已生成！如要发到手机，请先在「AI 助手与推送」配好通道。");
      } else {
        setTip("最新学业体检报告已出炉！");
      }
    } catch (err) {
      setTip(err instanceof Error ? err.message : "体检生成失败");
    } finally {
      setGenerating(false);
    }
  };

  const handleOpenRescue = async () => {
    setRescueOpen(true);
    setRescueLoading(true);
    try {
      const pack = await api.getExamRescue("");
      setRescuePack(pack);
    } catch {
      setRescuePack(null);
    } finally {
      setRescueLoading(false);
    }
  };

  return (
    <section className="rounded-2xl bg-white border border-slate-200/80 p-4 md:p-5 shadow-2xs space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Stethoscope className="w-4.5 h-4.5 text-emerald-600" />
          <div>
            <h2 className="font-semibold text-slate-900 text-sm md:text-base">每周 AI 学业体检 & 考前急救</h2>
            <p className="text-[11px] text-slate-400">
              {metrics
                ? `近 7 天专注 ${metrics.focus_minutes} 分钟 · 刷卡 ${metrics.cards_reviewed} 张 · 待复盘错题 ${metrics.todo_wrongs_count} 道`
                : "汇总近 7 天学习节奏，自动挑出红灯薄弱点"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleOpenRescue}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-rose-50 text-rose-700 hover:bg-rose-100 text-xs font-semibold cursor-pointer"
          >
            <Activity className="w-3.5 h-3.5" /> 🚑 打开考前急救箱
          </button>
          <button
            type="button"
            onClick={() => handleGenerate(false)}
            disabled={generating}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            {generating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
            立即体检
          </button>
          <button
            type="button"
            onClick={() => handleGenerate(true)}
            disabled={generating}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-emerald-50 text-emerald-700 hover:bg-emerald-100 text-xs font-semibold cursor-pointer disabled:opacity-50"
            title="生成周报并立刻推送到已启用的手机通道"
          >
            <Send className="w-3.5 h-3.5" /> 推送到手机
          </button>
        </div>
      </div>

      {tip && (
        <div className="px-3 py-2 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs">
          {tip}
        </div>
      )}

      {loading ? (
        <div className="py-4 text-center text-xs text-slate-400">正在读取学业体检档案...</div>
      ) : !latestReport ? (
        <div className="rounded-xl bg-slate-50 border border-dashed border-slate-200 p-4 text-xs text-slate-500 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <span>还没有生成过本周学业体检报告哦！点一下右上角「立即体检」，立刻给你出 3 句夸夸 + 2 个警报 + 下周最该先干的 3 件事（没配 API Key 也能用）。</span>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="rounded-xl bg-gradient-to-r from-emerald-50 to-sky-50 border border-emerald-100 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs md:text-sm font-bold text-slate-900">
              📋 {latestReport.week_label}：{latestReport.headline}
            </div>
            <span className="text-[11px] text-slate-400">{latestReport.created_at}</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <div className="rounded-xl bg-emerald-50/50 border border-emerald-100 p-3 space-y-1.5">
              <div className="font-bold text-emerald-800">🌟 本周亮点夸夸</div>
              <ul className="space-y-1 text-slate-700 list-disc list-inside">
                {latestReport.praises.map((p, i) => (
                  <li key={i}>{p}</li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl bg-amber-50/60 border border-amber-100 p-3 space-y-1.5">
              <div className="font-bold text-amber-800">🚨 需要注意的警报</div>
              <ul className="space-y-1 text-slate-700 list-disc list-inside">
                {latestReport.alerts.map((a, i) => (
                  <li key={i}>{a}</li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl bg-indigo-50/50 border border-indigo-100 p-3 space-y-1.5">
              <div className="font-bold text-indigo-800">🎯 下周先干这 3 件事</div>
              <ol className="space-y-1 text-slate-700 list-decimal list-inside">
                {latestReport.next_week_top3.map((act, i) => (
                  <li key={i}>{act}</li>
                ))}
              </ol>
            </div>
          </div>
        </div>
      )}

      {/* 考前急救箱弹窗 */}
      {rescueOpen && (
        <div
          onClick={() => setRescueOpen(false)}
          className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="bg-white rounded-2xl max-w-2xl w-full max-h-[82vh] overflow-hidden flex flex-col shadow-2xl border border-slate-200"
          >
            <div className="px-5 py-3.5 border-b border-slate-100 flex items-center justify-between">
              <div className="font-bold text-slate-900 text-sm flex items-center gap-2">
                🚑 考前急救箱（只抓最易忘、最易错的高危知识点）
              </div>
              <button
                type="button"
                onClick={() => setRescueOpen(false)}
                className="p-1 rounded-lg text-slate-400 hover:bg-slate-100 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-4 text-xs">
              {rescueLoading || !rescuePack ? (
                <div className="py-10 text-center text-slate-400">正在打包高危考点...</div>
              ) : (
                <>
                  {rescuePack.weak_nodes.length > 0 && (
                    <div className="space-y-2">
                      <div className="font-bold text-rose-700 flex items-center gap-1">
                        <AlertTriangle className="w-3.5 h-3.5" /> 红/黄灯薄弱知识点（{rescuePack.weak_nodes.length}）
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {rescuePack.weak_nodes.map((n) => (
                          <span
                            key={n.id}
                            className={`px-2.5 py-1 rounded-lg border font-medium ${
                              n.mastery < 50
                                ? "bg-rose-50 border-rose-200 text-rose-700"
                                : "bg-amber-50 border-amber-200 text-amber-700"
                            }`}
                          >
                            {n.subject} · {n.name}（{n.mastery}%）
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="space-y-2">
                    <div className="font-bold text-slate-800">⚡ 高危易忘闪卡（{rescuePack.rescue_cards.length} 张）</div>
                    {rescuePack.rescue_cards.length === 0 ? (
                      <div className="text-slate-400">当前没有易忘闪卡，去笔记或资料消化炉生成几张吧！</div>
                    ) : (
                      <div className="space-y-2">
                        {rescuePack.rescue_cards.slice(0, 6).map((c) => (
                          <div key={c.id} className="rounded-xl border border-slate-200 p-3 bg-slate-50/70">
                            <div className="font-semibold text-slate-900">
                              [{c.subject}] {c.front}
                            </div>
                            <div className="text-slate-600 mt-1">答案：{c.back}</div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="space-y-2">
                    <div className="font-bold text-slate-800">🩺 待复盘错题（{rescuePack.todo_wrongs.length} 道）</div>
                    {rescuePack.todo_wrongs.length === 0 ? (
                      <div className="text-slate-400">待复盘错题已清零！</div>
                    ) : (
                      <div className="space-y-2">
                        {rescuePack.todo_wrongs.slice(0, 5).map((w) => (
                          <div key={w.id} className="rounded-xl border border-rose-100 bg-rose-50/40 p-3">
                            <div className="font-semibold text-slate-900">
                              [{w.subject}] {w.question}
                            </div>
                            <div className="text-slate-600 mt-1">正解：{w.correct_answer}</div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </>
              )}
            </div>

            <div className="px-5 py-3 border-t border-slate-100 flex justify-end gap-2 bg-slate-50">
              <button
                type="button"
                onClick={() => {
                  setRescueOpen(false);
                  onNavigate("flashcards");
                }}
                className="inline-flex items-center gap-1 px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700 cursor-pointer"
              >
                去闪卡页集中突击 <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
