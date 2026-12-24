import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Circle,
  Compass,
  Lightbulb,
  Mic,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import type { KnowledgeNode, LearningSpace } from "../types";

interface Props {
  onDataChanged: () => void;
}

const MODE_LABELS: Record<LearningSpace["mode_type"], string> = {
  competition: "🏆 竞赛备赛模式",
  exam: "📚 期末 / 考证冲刺",
  coding: "💻 编程 / 技能实战",
  general: "🌍 通识阅读模式",
};

export function SpacesPage({ onDataChanged }: Props) {
  const [subTab, setSubTab] = useState<"spaces" | "feynman">("spaces");
  const [spaces, setSpaces] = useState<LearningSpace[]>([]);
  const [activeSpaceId, setActiveSpaceId] = useState<number | null>(null);

  // 新建空间弹窗
  const [showNewSpace, setShowNewSpace] = useState(false);
  const [spName, setSpName] = useState("");
  const [spMode, setSpMode] = useState<LearningSpace["mode_type"]>("competition");
  const [spDate, setSpDate] = useState("");
  const [spDesc, setSpDesc] = useState("");

  // 空间待办新增
  const [newTaskTitle, setNewTaskTitle] = useState("");

  // AI 模拟答辩状态
  const [judgeQuestion, setJudgeQuestion] = useState("");
  const [judgeFeedback, setJudgeFeedback] = useState("");
  const [judgeHint, setJudgeHint] = useState("");
  const [userAnswer, setUserAnswer] = useState("");
  const [defending, setDefending] = useState(false);

  // 方案 B：红绿知识地图 + 费曼教练状态
  const [nodes, setNodes] = useState<KnowledgeNode[]>([]);
  const [activeNode, setActiveNode] = useState<KnowledgeNode | null>(null);
  const [newNodeName, setNewNodeName] = useState("");
  const [newNodeSubj, setNewNodeSubj] = useState("数据结构");
  const [newNodeMastery, setNewNodeMastery] = useState(40);

  const [feynmanTopic, setFeynmanTopic] = useState("动态规划");
  const [feynmanPrompt, setFeynmanPrompt] = useState(
    "点下面按钮让 AI 扮演同桌考你一句，或者直接写下你对这个知识点的理解！"
  );
  const [feynmanInput, setFeynmanInput] = useState("");
  const [feynmanLoading, setFeynmanLoading] = useState(false);
  const [feynmanReport, setFeynmanReport] = useState<{
    score_total?: number;
    score_accuracy?: number;
    score_logic?: number;
    score_example?: number;
    feedback?: string;
    gap_card_saved?: boolean;
  } | null>(null);

  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const loadAll = useCallback(async () => {
    const [spRes, ndRes] = await Promise.all([api.listSpaces(), api.listKnowledgeNodes()]);
    setSpaces(spRes.spaces);
    setNodes(ndRes.nodes);
    if (spRes.spaces.length > 0 && !spRes.spaces.some((s) => s.id === activeSpaceId)) {
      setActiveSpaceId(spRes.spaces[0].id);
    }
    if (ndRes.nodes.length > 0 && !activeNode) {
      setActiveNode(ndRes.nodes[0]);
      setFeynmanTopic(ndRes.nodes[0].name);
    }
  }, [activeSpaceId, activeNode]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const activeSpace = spaces.find((s) => s.id === activeSpaceId) || null;

  // 创建新学习空间
  const handleCreateSpace = async () => {
    if (!spName.trim()) return;
    const created = await api.createSpace({
      name: spName.trim(),
      mode_type: spMode,
      target_date: spDate.trim(),
      description: spDesc.trim(),
    });
    setShowNewSpace(false);
    setSpName("");
    setSpDesc("");
    setActiveSpaceId(created.id);
    await loadAll();
    onDataChanged();
  };

  // 点击切换当前关卡阶段
  const handleChangeStage = async (stageNum: number) => {
    if (!activeSpace) return;
    await api.updateSpace(activeSpace.id, { current_stage: stageNum });
    await loadAll();
  };

  // 添加与切换待办清单
  const handleAddTask = async () => {
    if (!activeSpace || !newTaskTitle.trim()) return;
    await api.addSpaceTask(activeSpace.id, newTaskTitle.trim());
    setNewTaskTitle("");
    await loadAll();
  };

  // AI 模拟答辩交互
  const handleDefense = async (opts: { sendReply?: boolean; askHint?: boolean }) => {
    if (!activeSpace) return;
    setDefending(true);
    setToast(null);
    try {
      const res = await api.runDefense(activeSpace.id, {
        last_question: judgeQuestion,
        user_message: opts.sendReply ? userAnswer.trim() : "",
        ask_hint: Boolean(opts.askHint),
      });
      if (res.feedback) setJudgeFeedback(res.feedback);
      if (res.hint) setJudgeHint(res.hint);
      if (res.next_question) setJudgeQuestion(res.next_question);
      if (opts.sendReply) {
        setUserAnswer("");
        setJudgeHint("");
      }
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "AI 模拟答辩请求失败" });
    } finally {
      setDefending(false);
    }
  };

  // 方案 B：新增红绿地图知识点节点
  const handleAddNode = async () => {
    if (!newNodeName.trim()) return;
    const created = await api.createKnowledgeNode({
      space_id: activeSpace?.id || null,
      subject: newNodeSubj.trim() || "综合",
      name: newNodeName.trim(),
      mastery: newNodeMastery,
    });
    setNewNodeName("");
    setActiveNode(created);
    setFeynmanTopic(created.name);
    await loadAll();
  };

  // 调整节点掌握度滑块，实时红/蓝/绿变色
  const handleUpdateMastery = async (node: KnowledgeNode, mastery: number) => {
    const updated = await api.updateKnowledgeNode(node.id, { mastery });
    setActiveNode(updated);
    await loadAll();
  };

  // 方案 B：费曼教练提问或提交讲解体检
  const handleFeynmanPrompt = async () => {
    if (!feynmanTopic.trim()) return;
    setFeynmanLoading(true);
    setToast(null);
    try {
      const res = await api.runFeynman({
        topic: feynmanTopic.trim(),
        subject: activeNode?.subject || "综合",
      });
      if (res.prompt_question) setFeynmanPrompt(res.prompt_question);
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "费曼发问失败" });
    } finally {
      setFeynmanLoading(false);
    }
  };

  const handleFeynmanSubmit = async (saveGapCard: boolean) => {
    if (!feynmanTopic.trim() || !feynmanInput.trim()) return;
    setFeynmanLoading(true);
    setToast(null);
    try {
      const res = await api.runFeynman({
        topic: feynmanTopic.trim(),
        subject: activeNode?.subject || "综合",
        user_explanation: feynmanInput.trim(),
        save_gap_card: saveGapCard,
      });
      setFeynmanReport(res);
      if (res.gap_card_saved) {
        setToast({ type: "ok", text: "已把你刚才的盲区做成 1 张补漏闪卡放进记忆闪卡啦！" });
        onDataChanged();
      }
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "体检打分失败" });
    } finally {
      setFeynmanLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* 顶部子模式切换 */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white border border-slate-200/80 rounded-2xl p-3.5 shadow-2xs">
        <div className="flex flex-wrap gap-1.5">
          <button
            onClick={() => setSubTab("spaces")}
            className={`px-3.5 py-2 rounded-xl text-xs sm:text-sm font-medium cursor-pointer ${
              subTab === "spaces" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
            }`}
          >
            🎯 备考与备赛空间
          </button>
          <button
            onClick={() => setSubTab("feynman")}
            className={`px-3.5 py-2 rounded-xl text-xs sm:text-sm font-medium cursor-pointer ${
              subTab === "feynman" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
            }`}
          >
            🧠 红绿知识地图 + 费曼教练
          </button>
        </div>

        <button
          onClick={() => setShowNewSpace(true)}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs sm:text-sm font-semibold cursor-pointer"
        >
          <Plus className="w-4 h-4" /> 新建学习空间
        </button>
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

      {/* 1. 备考与备赛空间视图 */}
      {subTab === "spaces" && (
        <div className="space-y-4">
          {/* 空间选择胶囊栏 */}
          <div className="flex flex-wrap items-center gap-2">
            {spaces.map((sp) => (
              <button
                key={sp.id}
                onClick={() => {
                  setActiveSpaceId(sp.id);
                  setJudgeQuestion("");
                  setJudgeFeedback("");
                  setJudgeHint("");
                }}
                className={`px-3.5 py-2 rounded-xl text-xs font-semibold cursor-pointer transition ${
                  activeSpaceId === sp.id
                    ? "bg-indigo-600 text-white shadow-xs"
                    : "bg-white border border-slate-200 text-slate-700 hover:bg-slate-50"
                }`}
              >
                {sp.name}
              </button>
            ))}
          </div>

          {!activeSpace ? (
            <div className="rounded-2xl bg-white border border-dashed border-slate-300 py-14 text-center text-sm text-slate-400">
              还没有创建备考或备赛空间，点右上角「+ 新建学习空间」就能按你的目标定制路线！
            </div>
          ) : (
            <>
              {/* 顶部阶段路线卡片 */}
              <section className="rounded-2xl bg-gradient-to-r from-indigo-600 to-sky-500 text-white p-5 space-y-4 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <span className="text-xs px-2.5 py-0.5 rounded-full bg-white/20 font-medium">
                      {MODE_LABELS[activeSpace.mode_type]}
                    </span>
                    <h2 className="text-lg sm:text-xl font-bold mt-1.5">{activeSpace.name}</h2>
                    {activeSpace.description && (
                      <p className="text-xs text-indigo-100 mt-1">{activeSpace.description}</p>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    {activeSpace.days_left !== null && (
                      <span className="px-3 py-1 rounded-full bg-rose-500 text-white text-xs font-bold">
                        {activeSpace.days_left >= 0
                          ? `距目标还有 ${activeSpace.days_left} 天`
                          : `已过目标日 ${Math.abs(activeSpace.days_left)} 天`}
                      </span>
                    )}
                    <button
                      onClick={async () => {
                        await api.deleteSpace(activeSpace.id);
                        setActiveSpaceId(null);
                        await loadAll();
                      }}
                      className="p-1.5 rounded-lg bg-white/15 hover:bg-white/25 cursor-pointer"
                      title="删除空间"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </div>

                {/* 4 阶段点击切换路线条 */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                  {activeSpace.stages.map((st, idx) => {
                    const num = idx + 1;
                    const isDone = num < activeSpace.current_stage;
                    const isCurrent = num === activeSpace.current_stage;
                    return (
                      <button
                        key={st}
                        onClick={() => handleChangeStage(num)}
                        className={`p-2.5 rounded-xl text-left transition cursor-pointer ${
                          isCurrent
                            ? "bg-white text-indigo-700 font-bold shadow-xs"
                            : isDone
                            ? "bg-emerald-400/25 text-white font-medium"
                            : "bg-white/10 text-indigo-100 hover:bg-white/20"
                        }`}
                      >
                        <div>{st}</div>
                        <div className="text-[11px] opacity-80 mt-0.5">
                          {isDone ? "✓ 已完成" : isCurrent ? "● 进行中（点此切换）" : "点此切换至此"}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </section>

              {/* 双栏：左侧待办清单 + 右侧 AI 模拟答辩 */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                <section className="bg-white border border-slate-200/80 rounded-2xl p-5 space-y-3.5">
                  <h3 className="font-bold text-slate-900 text-sm sm:text-base">✅ 准备清单</h3>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={newTaskTitle}
                      onChange={(e) => setNewTaskTitle(e.target.value)}
                      onKeyDown={(e) => e.key === "Enter" && handleAddTask()}
                      placeholder="加一项准备任务（如：完成灵敏度抗波动图表）"
                      className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-xs sm:text-sm"
                    />
                    <button
                      onClick={handleAddTask}
                      className="px-3.5 py-2 rounded-xl bg-indigo-600 text-white text-xs font-semibold cursor-pointer"
                    >
                      添加
                    </button>
                  </div>

                  <div className="space-y-2">
                    {activeSpace.tasks.length === 0 ? (
                      <div className="py-8 text-center text-xs text-slate-400">暂无待办任务，写一条在上面吧～</div>
                    ) : (
                      activeSpace.tasks.map((t) => (
                        <div
                          key={t.id}
                          className="rounded-xl border border-slate-200/80 px-3 py-2.5 flex items-center justify-between gap-2 text-xs sm:text-sm"
                        >
                          <button
                            onClick={async () => {
                              await api.toggleSpaceTask(t.id);
                              await loadAll();
                            }}
                            className="flex items-center gap-2.5 text-left flex-1 min-w-0 cursor-pointer"
                          >
                            {t.is_done ? (
                              <CheckCircle2 className="w-4.5 h-4.5 text-emerald-600 shrink-0" />
                            ) : (
                              <Circle className="w-4.5 h-4.5 text-slate-300 shrink-0" />
                            )}
                            <span className={t.is_done ? "line-through text-slate-400" : "text-slate-800"}>
                              {t.title}
                            </span>
                          </button>
                          <button
                            onClick={async () => {
                              await api.deleteSpaceTask(t.id);
                              await loadAll();
                            }}
                            className="p-1 text-slate-300 hover:text-rose-500 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))
                    )}
                  </div>
                </section>

                {/* 右侧：AI 模拟答辩 */}
                <section className="bg-white border border-slate-200/80 rounded-2xl p-5 space-y-3.5 flex flex-col">
                  <div className="flex items-center justify-between">
                    <h3 className="font-bold text-slate-900 text-sm sm:text-base flex items-center gap-1.5">
                      <Mic className="w-4.5 h-4.5 text-indigo-600" /> AI 模拟答辩 / 考官追问
                    </h3>
                    <button
                      onClick={() => handleDefense({})}
                      disabled={defending}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 text-xs font-medium cursor-pointer"
                    >
                      <RefreshCw className="w-3.5 h-3.5" />
                      {judgeQuestion ? "换一问" : "开始模拟提问"}
                    </button>
                  </div>

                  <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3.5 text-xs sm:text-sm text-slate-700 leading-relaxed">
                    {judgeQuestion || "点击右上角「开始模拟提问」，AI 评委就会针对你的备赛/备考内容连环发问！"}
                  </div>

                  {judgeFeedback && (
                    <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-3 text-xs text-emerald-900 leading-relaxed">
                      <b>评委点评：</b>{judgeFeedback}
                    </div>
                  )}

                  {judgeHint && (
                    <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs text-amber-900 leading-relaxed">
                      <b>💡 破题思路：</b>{judgeHint}
                    </div>
                  )}

                  <textarea
                    rows={3}
                    value={userAnswer}
                    onChange={(e) => setUserAnswer(e.target.value)}
                    placeholder="在这里输入你的回答思路，发给 AI 评委点评..."
                    className="w-full rounded-xl border border-slate-200 p-3 text-xs sm:text-sm"
                  />

                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <button
                      onClick={() => handleDefense({ askHint: true })}
                      disabled={defending || !judgeQuestion}
                      className="inline-flex items-center gap-1 px-3 py-2 rounded-xl bg-amber-50 text-amber-800 hover:bg-amber-100 text-xs font-semibold disabled:opacity-50 cursor-pointer"
                    >
                      <Lightbulb className="w-3.5 h-3.5" /> 看破题思路
                    </button>
                    <button
                      onClick={() => handleDefense({ sendReply: true })}
                      disabled={defending || !userAnswer.trim()}
                      className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs sm:text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
                    >
                      {defending ? "评委思考中..." : "提交回答"}
                    </button>
                  </div>
                </section>
              </div>
            </>
          )}
        </div>
      )}

      {/* 2. 方案 B：红绿知识地图 + 费曼教练 */}
      {subTab === "feynman" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* 左：红绿知识地图 */}
          <section className="lg:col-span-6 bg-white border border-slate-200/80 rounded-2xl p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-bold text-slate-900 flex items-center gap-1.5">
                  <Compass className="w-4.5 h-4.5 text-indigo-600" /> 红绿知识地图
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">点圆点选中知识点，滑块调掌握度自动红/蓝/绿变色</p>
              </div>
              <div className="flex gap-1.5 text-[11px]">
                <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700">● ≥80% 已稳</span>
                <span className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700">● 55-79%</span>
                <span className="px-2 py-0.5 rounded-full bg-rose-50 text-rose-700">● &lt;55% 红点</span>
              </div>
            </div>

            {/* 节点网格 + SVG 连线感视觉卡片 */}
            {nodes.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-300 py-10 text-center text-xs text-slate-400">
                还没有知识地图节点，在下方添加一个考点（比如“动态规划”“洛必达法则”）试试！
              </div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                {nodes.map((n) => {
                  const tone =
                    n.level === "strong"
                      ? "border-emerald-300 bg-emerald-50/70 text-emerald-900"
                      : n.level === "medium"
                      ? "border-indigo-300 bg-indigo-50/70 text-indigo-900"
                      : "border-rose-300 bg-rose-50/80 text-rose-900";
                  const selected = activeNode?.id === n.id;
                  return (
                    <button
                      key={n.id}
                      onClick={() => {
                        setActiveNode(n);
                        setFeynmanTopic(n.name);
                      }}
                      className={`rounded-2xl border-2 p-3 text-left transition cursor-pointer ${tone} ${
                        selected ? "ring-2 ring-offset-1 ring-indigo-500" : ""
                      }`}
                    >
                      <div className="text-[11px] opacity-75">{n.subject}</div>
                      <div className="font-bold text-xs sm:text-sm truncate mt-0.5">{n.name}</div>
                      <div className="text-xs font-semibold mt-1.5">掌握度 {n.mastery}%</div>
                    </button>
                  );
                })}
              </div>
            )}

            {/* 选中节点掌握度调节 */}
            {activeNode && (
              <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3.5 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-800">调整《{activeNode.name}》当前熟练度：{activeNode.mastery}%</span>
                  <button
                    onClick={async () => {
                      await api.deleteKnowledgeNode(activeNode.id);
                      setActiveNode(null);
                      await loadAll();
                    }}
                    className="text-rose-500 hover:underline cursor-pointer"
                  >
                    删除节点
                  </button>
                </div>
                <input
                  type="range"
                  min={0}
                  max={100}
                  value={activeNode.mastery}
                  onChange={(e) => handleUpdateMastery(activeNode, Number(e.target.value))}
                  className="w-full accent-indigo-600"
                />
              </div>
            )}

            {/* 添加新知识点节点 */}
            <div className="pt-2 border-t border-slate-100 grid grid-cols-12 gap-2 text-xs">
              <input
                type="text"
                placeholder="科目"
                value={newNodeSubj}
                onChange={(e) => setNewNodeSubj(e.target.value)}
                className="col-span-3 rounded-xl border border-slate-200 px-2.5 py-2"
              />
              <input
                type="text"
                placeholder="新知识点（如：背包问题）"
                value={newNodeName}
                onChange={(e) => setNewNodeName(e.target.value)}
                className="col-span-5 rounded-xl border border-slate-200 px-2.5 py-2"
              />
              <input
                type="number"
                min={0}
                max={100}
                value={newNodeMastery}
                onChange={(e) => setNewNodeMastery(Number(e.target.value))}
                className="col-span-2 rounded-xl border border-slate-200 px-2 py-2"
                title="初始掌握度%"
              />
              <button
                onClick={handleAddNode}
                className="col-span-2 rounded-xl bg-indigo-600 text-white font-semibold cursor-pointer"
              >
                + 添加
              </button>
            </div>
          </section>

          {/* 右：费曼教练过关舱 */}
          <section className="lg:col-span-6 bg-white border border-slate-200/80 rounded-2xl p-5 space-y-3.5">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="font-bold text-slate-900">🎙️ 费曼教练 · 你讲给 AI 听</h2>
                <p className="text-xs text-slate-500 mt-0.5">能用大白话把别人讲懂，才是真的学会了</p>
              </div>
              <button
                onClick={handleFeynmanPrompt}
                disabled={feynmanLoading}
                className="px-3 py-1.5 rounded-xl bg-indigo-50 text-indigo-700 text-xs font-semibold cursor-pointer"
              >
                让 AI 出个追问
              </button>
            </div>

            <input
              type="text"
              value={feynmanTopic}
              onChange={(e) => setFeynmanTopic(e.target.value)}
              placeholder="输入你要挑战讲解的知识点"
              className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm font-medium"
            />

            <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3 text-xs text-slate-700 leading-relaxed">
              <b className="text-indigo-700">AI 同桌问你：</b>{feynmanPrompt}
            </div>

            <textarea
              rows={4}
              value={feynmanInput}
              onChange={(e) => setFeynmanInput(e.target.value)}
              placeholder="试着不用课本原话，用你自己的大白话把这个概念和例子讲一遍..."
              className="w-full rounded-xl border border-slate-200 p-3 text-xs sm:text-sm"
            />

            <div className="flex flex-wrap gap-2">
              <button
                onClick={() => handleFeynmanSubmit(false)}
                disabled={feynmanLoading || !feynmanInput.trim()}
                className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs sm:text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
              >
                {feynmanLoading ? "AI 体检中..." : "提交给 AI 体检"}
              </button>
              <button
                onClick={() => handleFeynmanSubmit(true)}
                disabled={feynmanLoading || !feynmanInput.trim()}
                className="inline-flex items-center gap-1 px-3.5 py-2 rounded-xl bg-emerald-50 text-emerald-700 hover:bg-emerald-100 text-xs font-semibold disabled:opacity-50 cursor-pointer"
              >
                <Sparkles className="w-3.5 h-3.5" /> 体检并生成补漏闪卡
              </button>
            </div>

            {feynmanReport && (
              <div className="rounded-xl border border-slate-200 p-4 space-y-2.5 text-xs">
                <div className="font-bold text-slate-900">🩺 体检总分：{feynmanReport.score_total} 分</div>
                <div className="grid grid-cols-3 gap-2 text-center">
                  <div className="p-2 rounded-lg bg-emerald-50 text-emerald-800">
                    <div className="font-bold">{feynmanReport.score_accuracy}%</div>
                    <div>核心讲准</div>
                  </div>
                  <div className="p-2 rounded-lg bg-indigo-50 text-indigo-800">
                    <div className="font-bold">{feynmanReport.score_logic}%</div>
                    <div>逻辑连贯</div>
                  </div>
                  <div className="p-2 rounded-lg bg-amber-50 text-amber-800">
                    <div className="font-bold">{feynmanReport.score_example}%</div>
                    <div>举例贴切</div>
                  </div>
                </div>
                <p className="text-slate-600 leading-relaxed">{feynmanReport.feedback}</p>
              </div>
            )}
          </section>
        </div>
      )}

      {/* 新建学习空间弹窗 */}
      {showNewSpace && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-5 space-y-3.5 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">新建备考 / 备赛空间</h3>
              <button onClick={() => setShowNewSpace(false)} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="space-y-3 text-sm">
              <input
                type="text"
                placeholder="空间名称（如：2026 挑战杯、数据结构期末冲刺）"
                value={spName}
                onChange={(e) => setSpName(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />
              <select
                value={spMode}
                onChange={(e) => setSpMode(e.target.value as LearningSpace["mode_type"])}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 bg-white"
              >
                <option value="competition">🏆 竞赛备赛模式</option>
                <option value="exam">📚 期末 / 考证冲刺</option>
                <option value="coding">💻 编程 / 技能实战</option>
                <option value="general">🌍 通识阅读模式</option>
              </select>
              <label className="block text-xs text-slate-500">
                目标日期（考试或比赛交稿日，选填）
                <input
                  type="date"
                  value={spDate}
                  onChange={(e) => setSpDate(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                />
              </label>
              <textarea
                rows={2}
                placeholder="简单描述一下目标或需要重点准备什么"
                value={spDesc}
                onChange={(e) => setSpDesc(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button onClick={() => setShowNewSpace(false)} className="px-4 py-2 rounded-xl border border-slate-200 text-sm cursor-pointer">
                取消
              </button>
              <button
                onClick={handleCreateSpace}
                disabled={!spName.trim()}
                className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
              >
                创建空间
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
