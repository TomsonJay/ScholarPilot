import { useCallback, useEffect, useState, type ChangeEvent } from "react";
import { ImagePlus, Plus, Sparkles, Trash2, TrendingUp, X } from "lucide-react";
import { api } from "../api";
import type { ScoresOverview } from "../types";

export function ScoresPage() {
  const [overview, setOverview] = useState<ScoresOverview | null>(null);
  const [subjFilter, setSubjFilter] = useState("all");

  // 自定义添加科目控件状态
  const [showAddSubj, setShowAddSubj] = useState(false);
  const [newSubjName, setNewSubjName] = useState("");

  // 导入模式：手记一条 vs 批量截图/表格
  const [importMode, setImportMode] = useState<"manual" | "batch">("manual");
  const [inpSubj, setInpSubj] = useState("");
  const [inpExam, setInpExam] = useState("第 1 次随堂测验");
  const [inpScore, setInpScore] = useState(88);
  const [inpFull, setInpFull] = useState(100);
  const [inpDate, setInpDate] = useState(() => new Date().toISOString().slice(0, 10));

  // AI 批量识别成绩草稿
  const [batchText, setBatchText] = useState("");
  const [parsingBatch, setParsingBatch] = useState(false);
  const [draftScores, setDraftScores] = useState<
    Array<{ subject_name: string; exam_name: string; raw_score: number; full_score: number; exam_date: string }>
  >([]);

  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const loadScores = useCallback(
    async (targetSubj = subjFilter) => {
      const res = await api.getScoresOverview(targetSubj);
      setOverview(res);
      if (!inpSubj && res.subjects.length > 0) {
        setInpSubj(res.subjects[0].name);
      }
    },
    [subjFilter, inpSubj]
  );

  useEffect(() => {
    loadScores();
  }, [loadScores]);

  // 自定义添加科目
  const handleCreateSubject = async () => {
    const clean = newSubjName.trim();
    if (!clean) return;
    const res = await api.createExamSubject(clean);
    setNewSubjName("");
    setShowAddSubj(false);
    setInpSubj(res.subject.name);
    setToast({ type: "ok", text: `已添加科目「${res.subject.name}」，现在可以录成绩画折线图啦！` });
    await loadScores(subjFilter);
  };

  // 删除自定义科目
  const handleDeleteSubject = async (id: number, name: string) => {
    await api.deleteExamSubject(id);
    if (subjFilter === name) setSubjFilter("all");
    await loadScores("all");
  };

  // 手记一条成绩
  const handleAddScore = async () => {
    const targetSubj = inpSubj.trim() || "高等数学";
    if (!inpExam.trim()) return;
    setToast(null);
    try {
      await api.createExamScore({
        subject_name: targetSubj,
        exam_name: inpExam.trim(),
        raw_score: Number(inpScore),
        full_score: Math.max(1, Number(inpFull)),
        exam_date: inpDate,
      });
      setToast({ type: "ok", text: `已将《${targetSubj} · ${inpExam}》画进动态折线图！` });
      await loadScores(subjFilter);
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "录入失败" });
    }
  };

  // AI 文本或截图批量识别成绩
  const handleParseBatchText = async () => {
    if (!batchText.trim()) return;
    setParsingBatch(true);
    setToast(null);
    try {
      const res = await api.aiImportScoresText(batchText.trim());
      setDraftScores(res.scores);
      if (res.scores.length === 0) setToast({ type: "err", text: "未能从文本中提取出成绩。" });
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "解析失败" });
    } finally {
      setParsingBatch(false);
    }
  };

  const handleParseBatchImage = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setParsingBatch(true);
    setToast(null);
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = () => reject(new Error("读取图片失败"));
        reader.readAsDataURL(file);
      });
      const res = await api.aiImportScoresImage(dataUrl, file.type || "image/png");
      setDraftScores(res.scores);
      if (res.scores.length === 0) setToast({ type: "err", text: "未从截图中识别出成绩。" });
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "识图失败" });
    } finally {
      setParsingBatch(false);
      e.target.value = "";
    }
  };

  const handleConfirmBatchScores = async () => {
    if (draftScores.length === 0) return;
    const res = await api.batchCreateExamScores(draftScores);
    setDraftScores([]);
    setBatchText("");
    setToast({ type: "ok", text: `成功批量导入 ${res.count} 条成绩！` });
    await loadScores(subjFilter);
  };

  const subjects = overview?.subjects || [];
  const scores = overview?.scores || [];
  const goal = overview?.score_goal ?? 85;
  const stats = overview?.stats;

  // 查找某科目分配到的颜色
  const getColor = (name: string) => subjects.find((s) => s.name === name)?.color || "#4F46E5";

  // 计算 SVG 折线图坐标系
  const W = 560;
  const H = 250;
  const padL = 42;
  const padR = 24;
  const padT = 22;
  const padB = 34;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const yToPx = (val: number) => padT + ((100 - Math.min(100, Math.max(40, val))) / 60) * plotH;

  // 当前需要画线的科目清单
  const activeSubjNames =
    subjFilter === "all"
      ? subjects.map((s) => s.name).filter((name) => scores.some((r) => r.subject_name === name))
      : [subjFilter];

  const maxSteps =
    subjFilter === "all"
      ? Math.max(2, ...activeSubjNames.map((n) => scores.filter((s) => s.subject_name === n).length))
      : Math.max(1, scores.length);

  return (
    <div className="space-y-5">
      {/* 1. 顶部统计卡与目标分数线 */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="bg-white border border-slate-200/80 rounded-2xl p-4">
          <div className="text-xs text-slate-500">当前平均分（百分制）</div>
          <div className="text-xl font-bold text-slate-900 mt-1">
            {stats?.avg_score !== null && stats?.avg_score !== undefined ? `${stats.avg_score} 分` : "--"}
          </div>
        </div>
        <div className="bg-white border border-slate-200/80 rounded-2xl p-4">
          <div className="text-xs text-slate-500">历次最高分</div>
          <div className="text-xl font-bold text-emerald-600 mt-1">
            {stats?.max_score !== null && stats?.max_score !== undefined ? `${stats.max_score} 分` : "--"}
          </div>
        </div>
        <div className="bg-white border border-slate-200/80 rounded-2xl p-4">
          <div className="text-xs text-slate-500">最近一次较上次变化</div>
          <div
            className={`text-xl font-bold mt-1 ${
              (stats?.latest_delta ?? 0) >= 0 ? "text-emerald-600" : "text-rose-600"
            }`}
          >
            {stats?.latest_delta !== null && stats?.latest_delta !== undefined
              ? stats.latest_delta > 0
                ? `+${stats.latest_delta} 分 ↑`
                : stats.latest_delta < 0
                ? `${stats.latest_delta} 分 ↓`
                : "持平 →"
              : "--"}
          </div>
        </div>
        <div className="bg-white border border-slate-200/80 rounded-2xl p-4 space-y-1.5">
          <div className="text-xs text-slate-500">我的目标分数线</div>
          <div className="flex gap-1.5 text-xs">
            {[80, 85, 90].map((g) => (
              <button
                key={g}
                onClick={async () => {
                  await api.updateScoreGoal(g);
                  await loadScores(subjFilter);
                }}
                className={`px-2.5 py-1 rounded-lg font-semibold cursor-pointer ${
                  goal === g ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {g}
              </button>
            ))}
          </div>
        </div>
      </div>

      {toast && (
        <div
          className={`px-4 py-3 rounded-xl text-sm ${
            toast.type === "ok"
              ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
              : "bg-rose-50 text-rose-800 border border-rose-200"
          }`}
        >
          {toast.text}
        </div>
      )}

      {/* 2. 主双栏：左折线图 + 右成绩导入 */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <section className="lg:col-span-7 bg-white border border-slate-200/80 rounded-2xl p-5 space-y-3.5 shadow-2xs">
          <div>
            <h2 className="font-bold text-slate-900 flex items-center gap-1.5">
              <TrendingUp className="w-5 h-5 text-indigo-600" /> 考试成绩动态折线图
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              支持自由添加科目；不同满分（如 50 分小测或 150 分大考）会自动折算成百分制画在同一张图里
            </p>
          </div>

          {/* 自定义科目切换栏 + "+ 加科目" */}
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <button
                onClick={() => setSubjFilter("all")}
                className={`px-2.5 py-1 rounded-lg font-semibold cursor-pointer ${
                  subjFilter === "all" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                }`}
              >
                多科对比
              </button>
              {subjects.map((s) => (
                <div
                  key={s.id}
                  className={`inline-flex items-center rounded-lg px-2.5 py-1 cursor-pointer ${
                    subjFilter === s.name ? "bg-indigo-600 text-white font-semibold" : "bg-slate-100 text-slate-700"
                  }`}
                >
                  <span onClick={() => setSubjFilter(s.name)}>{s.name}</span>
                  <button
                    onClick={() => handleDeleteSubject(s.id, s.name)}
                    className="ml-1.5 opacity-65 hover:opacity-100 cursor-pointer"
                    title={`删除科目 ${s.name}`}
                  >
                    <X className="w-3 h-3" />
                  </button>
                </div>
              ))}
              <button
                onClick={() => setShowAddSubj((v) => !v)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-dashed border-indigo-300 text-indigo-700 font-semibold hover:bg-indigo-50 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" /> 加科目
              </button>
            </div>

            {showAddSubj && (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <input
                  type="text"
                  value={newSubjName}
                  onChange={(e) => setNewSubjName(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && handleCreateSubject()}
                  placeholder="输入科目名称，如：概率论、大学物理"
                  className="flex-1 min-w-[160px] rounded-xl border border-slate-200 px-3 py-1.5"
                />
                <button
                  onClick={handleCreateSubject}
                  className="px-3 py-1.5 rounded-xl bg-indigo-600 text-white font-semibold cursor-pointer"
                >
                  确定添加
                </button>
              </div>
            )}
          </div>

          {/* 图例 */}
          <div className="flex flex-wrap items-center gap-3 text-xs">
            {activeSubjNames.map((name) => (
              <span key={name} className="inline-flex items-center gap-1.5">
                <span className="w-3 h-3 rounded-full" style={{ backgroundColor: getColor(name) }} />
                <span>{name}</span>
              </span>
            ))}
            <span className="inline-flex items-center gap-1.5 text-slate-500">
              <span className="w-4 border-t-2 border-dashed border-amber-500" /> 目标线 {goal} 分
            </span>
          </div>

          {/* SVG 动态折线图（自适应窄屏宽度，避免手机端出现左右滑动条与文字裁切） */}
          <div className="rounded-2xl bg-slate-50/80 border border-slate-200/70 p-2.5 sm:p-3 overflow-hidden">
            <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto select-none">
              {[40, 60, 75, 90, 100].map((tick) => {
                const y = yToPx(tick);
                return (
                  <g key={tick}>
                    <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#cbd5e1" strokeOpacity="0.6" />
                    <text x={padL - 8} y={y + 4} textAnchor="end" fill="#64748b" fontSize="12">
                      {tick}
                    </text>
                  </g>
                );
              })}

              {/* 目标分数虚线 */}
              <line
                x1={padL}
                y1={yToPx(goal)}
                x2={W - padR}
                y2={yToPx(goal)}
                stroke="#f59e0b"
                strokeWidth="2"
                strokeDasharray="6 4"
              />

              {scores.length === 0 ? (
                <text x={W / 2} y={H / 2} textAnchor="middle" fill="#94a3b8" fontSize="13">
                  还没有成绩记录，录一条立刻看到折线变化～
                </text>
              ) : subjFilter === "all" ? (
                <>
                  {Array.from({ length: maxSteps }).map((_, i) => {
                    const x = padL + (maxSteps === 1 ? plotW / 2 : (i / (maxSteps - 1)) * plotW);
                    return (
                      <text key={i} x={x} y={H - 10} textAnchor="middle" fill="#64748b" fontSize="12">
                        第{i + 1}次
                      </text>
                    );
                  })}
                  {activeSubjNames.map((subj) => {
                    const list = scores.filter((r) => r.subject_name === subj);
                    const col = getColor(subj);
                    const pts = list.map((r, i) => ({
                      x: padL + (maxSteps === 1 ? plotW / 2 : (i / (maxSteps - 1)) * plotW),
                      y: yToPx(r.percent_score),
                      val: r.percent_score,
                      label: r.exam_name,
                    }));
                    const d = pts.map((p, idx) => `${idx === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
                    return (
                      <g key={subj}>
                        <path d={d} fill="none" stroke={col} strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" />
                        {pts.map((p, idx) => (
                          <g key={idx}>
                            <circle cx={p.x} cy={p.y} r="4.5" fill="#ffffff" stroke={col} strokeWidth="2.5">
                              <title>{`${subj} ${p.label}：${p.val}分`}</title>
                            </circle>
                            <text x={p.x} y={p.y - 9} textAnchor="middle" fill={col} fontSize="12" fontWeight="700">
                              {p.val}
                            </text>
                          </g>
                        ))}
                      </g>
                    );
                  })}
                </>
              ) : (
                (() => {
                  const col = getColor(subjFilter);
                  const pts = scores.map((r, i) => ({
                    x: padL + (scores.length === 1 ? plotW / 2 : (i / (scores.length - 1)) * plotW),
                    y: yToPx(r.percent_score),
                    val: r.percent_score,
                    date: r.exam_date.slice(5),
                  }));
                  const d = pts.map((p, idx) => `${idx === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
                  return (
                    <g>
                      <path d={d} fill="none" stroke={col} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
                      {pts.map((p, idx) => (
                        <g key={idx}>
                          <circle cx={p.x} cy={p.y} r="5" fill="#ffffff" stroke={col} strokeWidth="3" />
                          <text x={p.x} y={p.y - 10} textAnchor="middle" fill={col} fontSize="12" fontWeight="700">
                            {p.val}
                          </text>
                          <text x={p.x} y={H - 10} textAnchor="middle" fill="#64748b" fontSize="12">
                            {p.date}
                          </text>
                        </g>
                      ))}
                    </g>
                  );
                })()
              )}
            </svg>
          </div>
        </section>

        {/* 右操作区：录入与批量导入成绩 */}
        <section className="lg:col-span-5 bg-white border border-slate-200/80 rounded-2xl p-5 space-y-4 shadow-2xs">
          <div className="flex items-center justify-between">
            <h2 className="font-bold text-slate-900">📥 导入考试成绩</h2>
            <div className="flex gap-1 text-xs">
              <button
                onClick={() => setImportMode("manual")}
                className={`px-2.5 py-1 rounded-lg font-semibold cursor-pointer ${
                  importMode === "manual" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                }`}
              >
                手记一条
              </button>
              <button
                onClick={() => setImportMode("batch")}
                className={`px-2.5 py-1 rounded-lg font-semibold cursor-pointer ${
                  importMode === "batch" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                }`}
              >
                截图 / 表格导入
              </button>
            </div>
          </div>

          {importMode === "manual" ? (
            <div className="space-y-3 text-xs sm:text-sm">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs text-slate-500">科目名称（可直接选，也可输入新科目）</span>
                  <button
                    onClick={() => setShowAddSubj(true)}
                    className="text-xs text-indigo-600 font-semibold hover:underline cursor-pointer"
                  >
                    + 添加新科目
                  </button>
                </div>
                <input
                  list="exam-subject-options"
                  value={inpSubj}
                  onChange={(e) => setInpSubj(e.target.value)}
                  placeholder="输入或选择科目，如：高等数学"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2"
                />
                <datalist id="exam-subject-options">
                  {subjects.map((s) => (
                    <option key={s.id} value={s.name} />
                  ))}
                </datalist>
              </div>

              <input
                type="text"
                value={inpExam}
                onChange={(e) => setInpExam(e.target.value)}
                placeholder="考试名称（如：期中测验、第2次月考）"
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />

              <div className="grid grid-cols-3 gap-2">
                <label className="text-xs text-slate-500">
                  我的得分
                  <input
                    type="number"
                    min={0}
                    max={1000}
                    step="0.5"
                    value={inpScore}
                    onChange={(e) => setInpScore(Number(e.target.value))}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-2.5 py-2 text-sm text-slate-900"
                  />
                </label>
                <label className="text-xs text-slate-500">
                  卷面满分
                  <input
                    type="number"
                    min={1}
                    max={1000}
                    value={inpFull}
                    onChange={(e) => setInpFull(Number(e.target.value))}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-2.5 py-2 text-sm text-slate-900"
                  />
                </label>
                <label className="text-xs text-slate-500">
                  考试日期
                  <input
                    type="date"
                    value={inpDate}
                    onChange={(e) => setInpDate(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-2 py-2 text-xs text-slate-900"
                  />
                </label>
              </div>

              <button
                onClick={handleAddScore}
                className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-semibold hover:bg-indigo-700 cursor-pointer"
              >
                + 加入折线图看变化
              </button>
            </div>
          ) : (
            <div className="space-y-3 text-xs">
              <label className="block rounded-xl border-2 border-dashed border-slate-300 p-4 text-center cursor-pointer hover:border-indigo-400">
                <ImagePlus className="w-6 h-6 text-indigo-600 mx-auto mb-1" />
                <div className="font-semibold text-slate-700">
                  {parsingBatch ? "正在识图提取成绩..." : "上传教务系统成绩单截图（DeepSeek 识图）"}
                </div>
                <input type="file" accept="image/*" onChange={handleParseBatchImage} className="hidden" />
              </label>

              <textarea
                rows={3}
                value={batchText}
                onChange={(e) => setBatchText(e.target.value)}
                placeholder="或直接粘贴成绩表格文字，例如：&#10;2026-12-10 高等数学 第三次测验 89/100"
                className="w-full rounded-xl border border-slate-200 p-2.5"
              />
              <button
                onClick={handleParseBatchText}
                disabled={parsingBatch || !batchText.trim()}
                className="inline-flex items-center gap-1 px-3.5 py-2 rounded-xl bg-indigo-50 text-indigo-700 font-semibold cursor-pointer disabled:opacity-50"
              >
                <Sparkles className="w-3.5 h-3.5" /> AI 解析文本成绩
              </button>

              {draftScores.length > 0 && (
                <div className="space-y-2 pt-2 border-t border-slate-100">
                  <div className="font-semibold text-slate-700">识别出 {draftScores.length} 条成绩：</div>
                  {draftScores.map((d, i) => (
                    <div key={i} className="rounded-lg bg-slate-50 p-2 flex justify-between">
                      <span>{d.subject_name} · {d.exam_name}</span>
                      <span className="font-bold">{d.raw_score}/{d.full_score}</span>
                    </div>
                  ))}
                  <button
                    onClick={handleConfirmBatchScores}
                    className="w-full py-2 rounded-xl bg-emerald-600 text-white font-semibold cursor-pointer"
                  >
                    确认全部导入折线图
                  </button>
                </div>
              )}
            </div>
          )}
        </section>
      </div>

      {/* 3. 历次成绩明细表 */}
      <section className="bg-white border border-slate-200/80 rounded-2xl p-5 space-y-3 shadow-2xs">
        <div className="flex items-center justify-between">
          <h3 className="font-bold text-slate-900 text-sm">📋 历次成绩记录明细（共 {scores.length} 条）</h3>
        </div>
        {scores.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-400">暂无记录</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2 pr-3">日期</th>
                  <th className="py-2 pr-3">科目</th>
                  <th className="py-2 pr-3">考试名称</th>
                  <th className="py-2 pr-3">原始得分</th>
                  <th className="py-2 pr-3">折算百分制</th>
                  <th className="py-2">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {[...scores].reverse().map((s) => (
                  <tr key={s.id}>
                    <td className="py-2 pr-3 text-slate-500">{s.exam_date}</td>
                    <td className="py-2 pr-3 font-semibold">{s.subject_name}</td>
                    <td className="py-2 pr-3">{s.exam_name}</td>
                    <td className="py-2 pr-3">
                      {s.raw_score} / {s.full_score}
                    </td>
                    <td
                      className={`py-2 pr-3 font-bold ${
                        s.percent_score >= goal ? "text-emerald-600" : "text-indigo-600"
                      }`}
                    >
                      {s.percent_score} 分
                    </td>
                    <td className="py-2">
                      <button
                        onClick={async () => {
                          await api.deleteExamScore(s.id);
                          await loadScores(subjFilter);
                        }}
                        className="text-rose-500 hover:underline inline-flex items-center gap-0.5 cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" /> 删除
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
