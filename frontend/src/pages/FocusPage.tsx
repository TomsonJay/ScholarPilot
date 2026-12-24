import { useCallback, useEffect, useState } from "react";
import { CalendarClock, Flame, Pause, Play, RotateCcw, Sparkles } from "lucide-react";
import { api } from "../api";
import type { FocusStats, StudyPlanBlock } from "../types";

interface Props {
  onDataChanged: () => void;
}

export function FocusPage({ onDataChanged }: Props) {
  // 排期状态
  const [planMode, setPlanMode] = useState<"chill" | "rush">("chill");
  const [planBasis, setPlanBasis] = useState("");
  const [blocks, setBlocks] = useState<StudyPlanBlock[]>([]);
  const [planning, setPlanning] = useState(false);

  // 番茄专注计时器状态
  const [focusTitle, setFocusTitle] = useState("专注攻克核心知识点");
  const [focusSubject, setFocusSubject] = useState("专注学习");
  const [baseMinutes, setBaseMinutes] = useState(25);
  const [secondsLeft, setSecondsLeft] = useState(25 * 60);
  const [running, setRunning] = useState(false);

  // 热力图与投入统计
  const [stats, setStats] = useState<FocusStats | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const loadStatsAndPlan = useCallback(async () => {
    const [st, pl] = await Promise.all([api.getFocusStats(), api.createStudyPlan("chill")]);
    setStats(st);
    setPlanBasis(pl.basis);
    setBlocks(pl.blocks);
  }, []);

  useEffect(() => {
    loadStatsAndPlan();
  }, [loadStatsAndPlan]);

  // 切换轻松保底 / 冲刺模式重新排期
  const handleGeneratePlan = async (mode: "chill" | "rush") => {
    setPlanMode(mode);
    setPlanning(true);
    try {
      const res = await api.createStudyPlan(mode);
      setPlanBasis(res.basis);
      setBlocks(res.blocks);
    } finally {
      setPlanning(false);
    }
  };

  // 完成专注并入库打卡
  const handleFinishSession = useCallback(
    async (minutesCompleted: number) => {
      await api.logFocusSession({
        task_title: focusTitle,
        subject: focusSubject,
        duration_minutes: Math.max(1, minutesCompleted),
      });
      setToast(`🎉 太棒了！已完成 ${minutesCompleted} 分钟《${focusTitle}》，热力图已点亮！`);
      const st = await api.getFocusStats();
      setStats(st);
      onDataChanged();
    },
    [focusTitle, focusSubject, onDataChanged]
  );

  // 每秒倒计时轮询
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => {
      setSecondsLeft((prev) => {
        if (prev <= 1) {
          window.clearInterval(id);
          setRunning(false);
          handleFinishSession(baseMinutes);
          return baseMinutes * 60;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [running, baseMinutes, handleFinishSession]);

  const selectDuration = (mins: number) => {
    setRunning(false);
    setBaseMinutes(mins);
    setSecondsLeft(mins * 60);
  };

  const mm = String(Math.floor(secondsLeft / 60)).padStart(2, "0");
  const ss = String(secondsLeft % 60).padStart(2, "0");

  return (
    <div className="space-y-5">
      {toast && (
        <div className="px-4 py-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm">
          {toast}
        </div>
      )}

      {/* 1. 上半区：左智能排期 + 右专注倒计时 */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <section className="lg:col-span-7 bg-white border border-slate-200/80 rounded-2xl p-5 space-y-4 shadow-2xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-bold text-slate-900 flex items-center gap-2">
                <CalendarClock className="w-5 h-5 text-indigo-600" /> 今晚智能学习排期
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">{planBasis || "自动避开今日日程表，按轻重缓急排好"}</p>
            </div>
            <div className="flex gap-1.5 text-xs">
              <button
                onClick={() => handleGeneratePlan("chill")}
                disabled={planning}
                className={`px-3 py-1.5 rounded-xl font-semibold cursor-pointer ${
                  planMode === "chill" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                }`}
              >
                轻松保底 (1.5h)
              </button>
              <button
                onClick={() => handleGeneratePlan("rush")}
                disabled={planning}
                className={`px-3 py-1.5 rounded-xl font-semibold cursor-pointer ${
                  planMode === "rush" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                }`}
              >
                冲刺模式 (3h)
              </button>
            </div>
          </div>

          <div className="space-y-2.5">
            {blocks.map((b, idx) => (
              <div
                key={idx}
                className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3.5 flex flex-wrap items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <div className="font-semibold text-sm text-slate-900">{b.title}</div>
                  <div className="text-xs text-slate-500 mt-0.5 flex flex-wrap items-center gap-2">
                    <span>{b.time_range}</span>
                    <span className="px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 font-medium">{b.tag}</span>
                  </div>
                </div>
                <button
                  onClick={() => {
                    setFocusTitle(b.title);
                    setFocusSubject(b.subject || "专注学习");
                    selectDuration(b.minutes === 45 ? 45 : 25);
                  }}
                  className="shrink-0 px-3 py-1.5 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold cursor-pointer"
                >
                  ▶ 放入专注舱
                </button>
              </div>
            ))}
          </div>
        </section>

        {/* 右侧：番茄专注冲刺舱 */}
        <section className="lg:col-span-5 bg-white border border-slate-200/80 rounded-2xl p-5 flex flex-col justify-between space-y-4 shadow-2xs">
          <div className="flex items-center justify-between">
            <h2 className="font-bold text-slate-900">🍅 专注冲刺舱</h2>
            <div className="flex gap-1.5 text-xs">
              {[25, 45].map((m) => (
                <button
                  key={m}
                  onClick={() => selectDuration(m)}
                  className={`px-2.5 py-1 rounded-lg font-semibold cursor-pointer ${
                    baseMinutes === m ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                  }`}
                >
                  {m} 分钟
                </button>
              ))}
            </div>
          </div>

          <div className="rounded-2xl bg-slate-50 border border-slate-200/70 p-5 text-center space-y-2">
            <div className="text-xs text-slate-400">正在专注</div>
            <input
              type="text"
              value={focusTitle}
              onChange={(e) => setFocusTitle(e.target.value)}
              className="w-full text-center font-bold text-indigo-700 bg-transparent border-b border-transparent focus:border-indigo-300 focus:outline-none text-sm"
            />
            <div className="text-5xl font-bold tabular-nums text-slate-900 py-2">
              {mm}:{ss}
            </div>
          </div>

          <div className="grid grid-cols-4 gap-2 text-xs">
            <button
              onClick={() => setRunning((r) => !r)}
              className="col-span-2 py-2.5 rounded-xl bg-indigo-600 text-white font-semibold hover:bg-indigo-700 inline-flex items-center justify-center gap-1.5 cursor-pointer"
            >
              {running ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
              {running ? "暂停" : "开始专注"}
            </button>
            <button
              onClick={() => selectDuration(baseMinutes)}
              className="py-2.5 rounded-xl border border-slate-200 text-slate-600 hover:bg-slate-50 inline-flex items-center justify-center gap-1 cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" /> 重置
            </button>
            <button
              onClick={() => {
                setRunning(false);
                const elapsed = Math.max(1, Math.round((baseMinutes * 60 - secondsLeft) / 60) || baseMinutes);
                handleFinishSession(elapsed);
                setSecondsLeft(baseMinutes * 60);
              }}
              className="py-2.5 rounded-xl bg-emerald-50 text-emerald-700 hover:bg-emerald-100 font-semibold cursor-pointer"
              title="提前结束并记入今天打卡"
            >
              记完成
            </button>
          </div>
        </section>
      </div>

      {/* 2. 底部通栏：84 天学习打卡热力图 & 投入分布 */}
      <section className="bg-white border border-slate-200/80 rounded-2xl p-5 space-y-4 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="font-bold text-slate-900 flex items-center gap-1.5">
              <Flame className="w-4.5 h-4.5 text-amber-500" /> 近 12 周（84 天）学习打卡热力图
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              每次背闪卡、做自测或完成一轮专注计时，都会点亮今天的方块
            </p>
          </div>

          <div className="flex flex-wrap gap-2 text-xs">
            <span className="px-3 py-1 rounded-xl bg-indigo-50 text-indigo-700 font-semibold">
              本周专注 {((stats?.week_focus_minutes || 0) / 60).toFixed(1)} 小时
            </span>
            <span className="px-3 py-1 rounded-xl bg-amber-50 text-amber-800 font-semibold">
              连续打卡 {stats?.streak_days || 0} 天
            </span>
            <span className="px-3 py-1 rounded-xl bg-emerald-50 text-emerald-700 font-semibold">
              <Sparkles className="w-3 h-3 inline mr-1" />已稳知识点 {stats?.strong_nodes_count || 0} 个
            </span>
          </div>
        </div>

        <div className="overflow-x-auto pb-1">
          <div className="grid grid-rows-7 grid-flow-col gap-1.5 w-max">
            {(stats?.heatmap || []).map((cell) => {
              const cls =
                cell.level === 0
                  ? "bg-slate-100"
                  : cell.level === 1
                  ? "bg-indigo-200"
                  : cell.level === 2
                  ? "bg-indigo-400"
                  : "bg-indigo-600";
              return (
                <div
                  key={cell.date}
                  className={`w-3.5 h-3.5 rounded-xs ${cls}`}
                  title={`${cell.date}：专注 ${cell.focus_minutes} 分钟，复习 ${cell.cards_reviewed} 张卡`}
                />
              );
            })}
          </div>
        </div>

        {stats && stats.subject_distribution.length > 0 && (
          <div className="pt-2 border-t border-slate-100 flex flex-wrap gap-3 text-xs text-slate-600">
            <span className="font-semibold text-slate-700">投入分布：</span>
            {stats.subject_distribution.map((d) => (
              <span key={d.subject} className="px-2.5 py-0.5 rounded-md bg-slate-100">
                {d.subject} · {d.minutes} 分钟 ({d.percent}%)
              </span>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
