import { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Circle, Download, Flame, Plus, RotateCcw, Sparkles, Trash2, X } from "lucide-react";
import { api } from "../api";
import type { Flashcard, WrongQuestion } from "../types";

const OFFLINE_REVIEW_QUEUE_KEY = "sp_offline_review_queue_v1";

interface Props {
  onDataChanged: () => void;
}

export function FlashcardsPage({ onDataChanged }: Props) {
  const [cards, setCards] = useState<Flashcard[]>([]);
  const [dueOnly, setDueOnly] = useState(true);
  // 阶段 4：考前急救模式（只刷高遗忘率/低稳定度闪卡）
  const [rescueMode, setRescueMode] = useState(false);
  const [subjects, setSubjects] = useState<string[]>([]);
  const [selectedSubj, setSelectedSubj] = useState("");
  const [dueCount, setDueCount] = useState(0);
  const [todayReviewed, setTodayReviewed] = useState(0);
  const [streakDays, setStreakDays] = useState(0);

  // 当前正在背的卡片索引与翻面状态
  const [currentIdx, setCurrentIdx] = useState(0);
  const [flipped, setFlipped] = useState(false);

  // 错题复盘本
  const [wrongs, setWrongs] = useState<WrongQuestion[]>([]);

  // 手动建卡弹窗
  const [showAdd, setShowAdd] = useState(false);
  const [fSubj, setFSubj] = useState("数据结构");
  const [fFront, setFFront] = useState("");
  const [fBack, setFBack] = useState("");
  const [fTip, setFTip] = useState("");

  // 顶部提示条状态：区分成功（ok）、警告（warn）与错误（err）
  const [toast, setToast] = useState<{ type: "ok" | "warn" | "err"; text: string } | null>(null);
  // 正在提交「转成闪卡」的错题 ID（防止连点并发提交）
  const [convertingId, setConvertingId] = useState<number | null>(null);
  // 记录刚刚触发过“已添加”提醒的错题 ID，直接在卡片内展示醒目提示
  const [duplicateTipId, setDuplicateTipId] = useState<number | null>(null);

  const loadData = useCallback(async () => {
    if (rescueMode) {
      const [pack, wqRes] = await Promise.all([
        api.getExamRescue(selectedSubj),
        api.listWrongQuestions("all"),
      ]);
      setCards(pack.rescue_cards);
      setWrongs(wqRes.wrong_questions);
      setCurrentIdx(0);
      setFlipped(false);
      return;
    }
    const [fcRes, wqRes] = await Promise.all([
      api.listFlashcards(dueOnly, selectedSubj),
      api.listWrongQuestions("all"),
    ]);
    setCards(fcRes.flashcards);
    setDueCount(fcRes.due_count);
    setTodayReviewed(fcRes.today_reviewed);
    setStreakDays(fcRes.streak_days);
    setSubjects(fcRes.subjects);
    setWrongs(wqRes.wrong_questions);
    setCurrentIdx(0);
    setFlipped(false);
  }, [dueOnly, rescueMode, selectedSubj]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // 阶段 4：断网期间积累的闪卡打卡，恢复联网后自动补同步回 D 盘后端
  useEffect(() => {
    const flushOfflineQueue = async () => {
      try {
        const raw = localStorage.getItem(OFFLINE_REVIEW_QUEUE_KEY);
        if (!raw) return;
        const queue: Array<{ cardId: number; rating: 1 | 2 | 3 | 4 }> = JSON.parse(raw);
        if (!Array.isArray(queue) || queue.length === 0) return;
        for (const item of queue) {
          await api.reviewFlashcard(item.cardId, item.rating);
        }
        localStorage.removeItem(OFFLINE_REVIEW_QUEUE_KEY);
        setToast({ type: "ok", text: `已连网，离线期间背的 ${queue.length} 张闪卡已自动同步到 D 盘！` });
        await loadData();
        onDataChanged();
      } catch {
        // 同步失败时保留队列等下次联网再试
      }
    };
    window.addEventListener("online", flushOfflineQueue);
    if (navigator.onLine) flushOfflineQueue();
    return () => window.removeEventListener("online", flushOfflineQueue);
  }, [loadData, onDataChanged]);

  const currentCard = cards[currentIdx] || null;

  // 提交防遗忘 4 档评分（支持断网离线暂存）
  const handleRate = async (rating: 1 | 2 | 3 | 4) => {
    if (!currentCard) return;
    try {
      const res = await api.reviewFlashcard(currentCard.id, rating);
      setToast({
        type: "ok",
        text:
          rating === 1
            ? "没关系，已把这张留在今天稍后重抽！"
            : `已安排好！这张卡片将在 ${res.interval_days} 天后提醒你复习。`,
      });
      await loadData();
      onDataChanged();
    } catch {
      // 网络断开时把打卡写入本地队列，并翻到下一张缓存卡片，不打断背卡手感
      const raw = localStorage.getItem(OFFLINE_REVIEW_QUEUE_KEY);
      const queue = raw ? JSON.parse(raw) : [];
      queue.push({ cardId: currentCard.id, rating });
      localStorage.setItem(OFFLINE_REVIEW_QUEUE_KEY, JSON.stringify(queue));
      setFlipped(false);
      setCurrentIdx((idx) => (idx + 1 < cards.length ? idx + 1 : 0));
      setToast({ type: "warn", text: "当前处于离线模式，已暂存本次打卡，恢复联网会自动同步！" });
    }
  };

  // 将错题转成记忆闪卡：同一错题在闪卡未被删除前不可重复添加
  const handleWrongToCard = async (wqId: number) => {
    // 防止网络请求尚未返回时被连续点击
    if (convertingId === wqId) return;
    setConvertingId(wqId);
    try {
      const res = await api.wrongQuestionToCard(wqId);
      if (res.already_exists) {
        // 闪卡库中已有该错题对应的卡片：弹出提醒并在该错题卡片内标记警告
        setToast({ type: "warn", text: res.message || "你已经添加过了，不可再添加" });
        setDuplicateTipId(wqId);
        // 仅同步当前项的 has_flashcard 状态，避免刷新列表打断左侧正在抽背的进度
        setWrongs((prev) => prev.map((item) => (item.id === wqId ? { ...item, has_flashcard: true } : item)));
        return;
      }
      // 成功加入闪卡库：清空重复提醒，弹出成功提示并刷新列表
      setDuplicateTipId(null);
      setToast({ type: "ok", text: res.message || "已将该错题转成记忆闪卡加入今日队列！" });
      await loadData();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "转成闪卡失败，请稍后重试" });
    } finally {
      setConvertingId(null);
    }
  };

  const handleCreateCard = async () => {
    if (!fFront.trim() || !fBack.trim()) return;
    await api.createFlashcard({
      subject: fSubj.trim() || "综合",
      front: fFront.trim(),
      back: fBack.trim(),
      tip: fTip.trim(),
    });
    setShowAdd(false);
    setFFront("");
    setFBack("");
    setFTip("");
    await loadData();
    onDataChanged();
  };

  return (
    <div className="space-y-5">
      {/* 1. 顶部打卡统计与模式筛选栏 */}
      <div className="rounded-2xl bg-white border border-slate-200/80 p-4 flex flex-wrap items-center justify-between gap-3 shadow-2xs">
        <div className="flex flex-wrap items-center gap-3 text-xs sm:text-sm">
          <span className="font-bold text-slate-900">⚡ 今日待背：{dueCount} 张</span>
          <span className="text-slate-500">今日已背：{todayReviewed} 张</span>
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-amber-50 text-amber-700 text-xs font-semibold">
            <Flame className="w-3.5 h-3.5" /> 连续打卡 {streakDays} 天
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => {
              setRescueMode(false);
              setDueOnly(true);
            }}
            className={`px-3 py-1.5 rounded-xl text-xs font-medium cursor-pointer ${
              !rescueMode && dueOnly ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
            }`}
          >
            仅看今日到期
          </button>
          <button
            onClick={() => {
              setRescueMode(false);
              setDueOnly(false);
            }}
            className={`px-3 py-1.5 rounded-xl text-xs font-medium cursor-pointer ${
              !rescueMode && !dueOnly ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
            }`}
          >
            全部卡片
          </button>
          <button
            onClick={() => setRescueMode((v) => !v)}
            className={`px-3 py-1.5 rounded-xl text-xs font-semibold cursor-pointer ${
              rescueMode ? "bg-rose-600 text-white" : "bg-rose-50 text-rose-700 hover:bg-rose-100"
            }`}
            title="只抽出最容易忘和低稳定度的卡片集中突击"
          >
            🚑 考前急救（只刷易错）
          </button>
          <select
            value={selectedSubj}
            onChange={(e) => setSelectedSubj(e.target.value)}
            className="rounded-xl border border-slate-200 px-2.5 py-1.5 text-xs bg-white"
          >
            <option value="">全部科目</option>
            {subjects.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <a
            href="/api/backup/flashcards.csv"
            download
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-slate-100 text-slate-700 hover:bg-slate-200 text-xs font-medium cursor-pointer"
            title="导出通用 CSV 闪卡，可直接导入 Anki 或用 Excel 打开"
          >
            <Download className="w-3.5 h-3.5" /> 导出 CSV
          </a>
          <button
            onClick={() => setShowAdd(true)}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" /> 新建闪卡
          </button>
        </div>
      </div>

      {toast && (
        <div
          className={`px-4 py-2.5 rounded-xl border text-xs sm:text-sm flex items-center justify-between gap-2 ${
            toast.type === "warn"
              ? "bg-amber-50 border-amber-300 text-amber-800"
              : toast.type === "err"
              ? "bg-rose-50 border-rose-200 text-rose-800"
              : "bg-emerald-50 border-emerald-200 text-emerald-800"
          }`}
        >
          <span className="inline-flex items-center gap-1.5 font-medium">
            {toast.type === "warn" && <AlertCircle className="w-4 h-4 shrink-0 text-amber-600" />}
            {toast.text}
          </span>
          <button
            onClick={() => setToast(null)}
            className="p-0.5 rounded-md hover:bg-black/5 cursor-pointer shrink-0"
            title="关闭提示"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* 2. 主双栏：左 2/3 抽背大卡片 + 右 1/3 错题复盘本 */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <section className="lg:col-span-8 bg-white border border-slate-200/80 rounded-2xl p-5 md:p-7 space-y-5 shadow-2xs">
          {!currentCard ? (
            <div className="py-16 text-center space-y-3">
              <div className="text-lg font-bold text-slate-800">
                🎉 {dueOnly ? "今日到期的闪卡全部背完啦！" : "这里还没有闪卡"}
              </div>
              <p className="text-xs text-slate-500">
                去「知识笔记」或「资料消化炉」里点一下「一键生成记忆闪卡」，或者自己点右上角加一张！
              </p>
              {dueOnly && (
                <button
                  onClick={() => setDueOnly(false)}
                  className="inline-flex items-center gap-1 px-4 py-2 rounded-xl bg-indigo-50 text-indigo-700 text-xs font-semibold cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" /> 看看全部卡片
                </button>
              )}
            </div>
          ) : (
            <>
              <div
                onClick={() => setFlipped(true)}
                className="rounded-2xl border-2 border-slate-200 hover:border-indigo-400 p-6 sm:p-8 space-y-4 cursor-pointer transition min-h-[240px] flex flex-col justify-between"
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="px-2.5 py-1 rounded-full bg-indigo-50 text-indigo-700 font-semibold">
                    {currentCard.subject}
                  </span>
                  <div className="flex items-center gap-3 text-slate-400">
                    <span>
                      第 {currentIdx + 1} / {cards.length} 张
                    </span>
                    <button
                      onClick={async (e) => {
                        e.stopPropagation();
                        await api.deleteFlashcard(currentCard.id);
                        // 删除闪卡后清空旧的重复添加提醒，允许对应错题重新转卡
                        setDuplicateTipId(null);
                        await loadData();
                        onDataChanged();
                      }}
                      className="hover:text-rose-500 cursor-pointer"
                      title="删除此卡"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                <h2 className="text-lg sm:text-xl font-bold text-slate-900 leading-snug">
                  {currentCard.front}
                </h2>

                {!flipped ? (
                  <div className="pt-6 border-t border-dashed border-slate-200 text-center text-xs text-slate-400">
                    先在脑子里回忆 3 秒，再点击卡片任意处查看答案
                  </div>
                ) : (
                  <div className="pt-4 border-t border-slate-100 space-y-3">
                    <div className="text-sm text-slate-700 leading-relaxed whitespace-pre-wrap">
                      {currentCard.back}
                    </div>
                    {currentCard.tip && (
                      <div className="rounded-xl bg-indigo-50/70 p-3 text-xs text-indigo-800 font-medium">
                        💡 {currentCard.tip}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {flipped && (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
                  <button
                    onClick={() => handleRate(1)}
                    className="py-2.5 px-2 rounded-xl bg-rose-50 text-rose-700 hover:bg-rose-100 font-semibold cursor-pointer"
                  >
                    没记住
                    <div className="font-normal opacity-80 mt-0.5">稍后再考</div>
                  </button>
                  <button
                    onClick={() => handleRate(2)}
                    className="py-2.5 px-2 rounded-xl bg-amber-50 text-amber-800 hover:bg-amber-100 font-semibold cursor-pointer"
                  >
                    有点卡壳
                    <div className="font-normal opacity-80 mt-0.5">明天复习</div>
                  </button>
                  <button
                    onClick={() => handleRate(3)}
                    className="py-2.5 px-2 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 font-semibold cursor-pointer"
                  >
                    记牢了
                    <div className="font-normal opacity-80 mt-0.5">拉长间隔</div>
                  </button>
                  <button
                    onClick={() => handleRate(4)}
                    className="py-2.5 px-2 rounded-xl bg-emerald-50 text-emerald-700 hover:bg-emerald-100 font-semibold cursor-pointer"
                  >
                    很熟练
                    <div className="font-normal opacity-80 mt-0.5">很久再看</div>
                  </button>
                </div>
              )}
            </>
          )}
        </section>

        {/* 右栏：错题复盘本 */}
        <aside className="lg:col-span-4 bg-white border border-slate-200/80 rounded-2xl p-5 space-y-3 shadow-2xs">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-slate-900 text-sm">📕 错题复盘本（{wrongs.filter((w) => w.status === "todo").length}）</h3>
          </div>
          <p className="text-xs text-slate-500">
            在笔记自测里做错的题，可以一键收进这里，也能直接转成记忆闪卡。
          </p>

          <div className="space-y-2.5 max-h-[420px] overflow-y-auto">
            {wrongs.length === 0 ? (
              <div className="py-10 text-center text-xs text-slate-400">暂无错题记录，继续保持！</div>
            ) : (
              wrongs.map((w) => {
                // 区分「已搞懂」和「标为搞懂（待复盘）」的视觉状态，避免整卡变淡导致颜色混淆
                const isDone = w.status === "done";
                return (
                  <div
                    key={w.id}
                    className={`rounded-xl border p-3 space-y-1.5 text-xs transition ${
                      isDone ? "border-emerald-200/80 bg-emerald-50/30" : "border-slate-200 bg-white"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-600">{w.subject}</span>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={async () => {
                            await api.toggleWrongQuestion(w.id);
                            await loadData();
                          }}
                          className={`px-2 py-0.5 rounded-full cursor-pointer inline-flex items-center gap-1 transition ${
                            isDone
                              ? "bg-emerald-600 text-white hover:bg-emerald-700 font-semibold"
                              : "bg-amber-50 text-amber-700 border border-amber-300 hover:bg-amber-100 font-medium"
                          }`}
                        >
                          {isDone ? <CheckCircle2 className="w-3.5 h-3.5" /> : <Circle className="w-3 h-3" />}
                          {isDone ? "已搞懂" : "标为搞懂"}
                        </button>
                        <button
                          onClick={async () => {
                            await api.deleteWrongQuestion(w.id);
                            await loadData();
                          }}
                          className="text-rose-500 hover:text-rose-600 cursor-pointer"
                          title="删除错题"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                    <div className={`font-semibold leading-snug ${isDone ? "text-slate-500" : "text-slate-900"}`}>
                      {w.question}
                    </div>
                    <div className="text-slate-500">
                      正解：{w.correct_answer} · {w.explanation}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 pt-0.5">
                      <button
                        onClick={() => handleWrongToCard(w.id)}
                        disabled={convertingId === w.id}
                        title={
                          w.has_flashcard
                            ? "该题已在闪卡库中，删除对应闪卡后可重新添加"
                            : "将该错题转成记忆闪卡加入今日队列"
                        }
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md cursor-pointer transition disabled:opacity-50 ${
                          w.has_flashcard
                            ? "bg-slate-100 text-slate-500 hover:bg-amber-50 hover:text-amber-700 font-medium"
                            : "bg-indigo-50 text-indigo-600 hover:bg-indigo-100 font-semibold"
                        }`}
                      >
                        <Sparkles className="w-3 h-3" />
                        {convertingId === w.id ? "添加中..." : w.has_flashcard ? "已转闪卡" : "转成闪卡"}
                      </button>
                      {duplicateTipId === w.id && (
                        <div className="inline-flex items-center gap-1 text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-md px-2 py-0.5">
                          <AlertCircle className="w-3 h-3 shrink-0" />
                          你已经添加过了，不可再添加
                        </div>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </aside>
      </div>

      {/* 手动建卡弹窗 */}
      {showAdd && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-5 space-y-3.5 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">新建一张记忆闪卡</h3>
              <button onClick={() => setShowAdd(false)} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="space-y-3 text-sm">
              <input
                type="text"
                placeholder="科目（如：高等数学）"
                value={fSubj}
                onChange={(e) => setFSubj(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />
              <textarea
                rows={2}
                placeholder="正面问题"
                value={fFront}
                onChange={(e) => setFFront(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />
              <textarea
                rows={3}
                placeholder="背面答案与大白话解析"
                value={fBack}
                onChange={(e) => setFBack(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />
              <input
                type="text"
                placeholder="一句话口诀或避坑提示（选填）"
                value={fTip}
                onChange={(e) => setFTip(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button onClick={() => setShowAdd(false)} className="px-4 py-2 rounded-xl border border-slate-200 text-sm cursor-pointer">
                取消
              </button>
              <button
                onClick={handleCreateCard}
                disabled={!fFront.trim() || !fBack.trim()}
                className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
              >
                保存卡片
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
