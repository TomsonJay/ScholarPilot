import { useCallback, useEffect, useState, type ChangeEvent } from "react";
import {
  BookOpen,
  CalendarPlus,
  Check,
  ChevronDown,
  ChevronUp,
  FileSearch,
  FileUp,
  MessageSquare,
  Plus,
  RotateCcw,
  Save,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import type { DiffChange, DigestResult, NoteItem, QuizQuestion } from "../types";

interface Props {
  onDataChanged: () => void;
}

type SubTab = "library" | "digest" | "diff";

export function NotesPage({ onDataChanged }: Props) {
  const [subTab, setSubTab] = useState<SubTab>("library");
  const [notes, setNotes] = useState<NoteItem[]>([]);
  const [subjects, setSubjects] = useState<string[]>([]);
  const [selectedSubject, setSelectedSubject] = useState("");
  const [searchQ, setSearchQ] = useState("");
  const [activeNote, setActiveNote] = useState<NoteItem | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editSubject, setEditSubject] = useState("综合");
  const [editContent, setEditContent] = useState("");
  const [saving, setSaving] = useState(false);

  // 新建笔记弹窗状态
  const [showNewModal, setShowNewModal] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newSubject, setNewSubject] = useState("数据结构");
  const [newContent, setNewContent] = useState("");

  // 翻笔记提问状态
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [ragResult, setRagResult] = useState<{ answer: string; cited_titles: string[] } | null>(null);

  // 一键出题弹窗/面板状态
  const [quizList, setQuizList] = useState<QuizQuestion[]>([]);
  const [quizAnswers, setQuizAnswers] = useState<Record<number, string>>({});
  // 控制随堂自测面板是否收起，方便随时折叠继续看笔记
  const [quizCollapsed, setQuizCollapsed] = useState(false);
  const [generatingCards, setGeneratingCards] = useState(false);
  const [generatingQuiz, setGeneratingQuiz] = useState(false);

  // 方案 A：资料消化炉状态
  const [digestSubject, setDigestSubject] = useState("");
  const [digesting, setDigesting] = useState(false);
  const [digestResult, setDigestResult] = useState<DigestResult | null>(null);
  const [addedEvents, setAddedEvents] = useState<Record<number, boolean>>({});

  // 方案 A：新旧文件找不同状态
  const [oldName, setOldName] = useState("去年版本");
  const [oldText, setOldText] = useState("");
  const [newName, setNewName] = useState("今年版本");
  const [newText, setNewText] = useState("");
  const [diffing, setDiffing] = useState(false);
  const [diffResult, setDiffResult] = useState<{ summary: string; changes: DiffChange[] } | null>(null);

  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const loadNotesList = useCallback(async () => {
    const res = await api.listNotes(selectedSubject, searchQ);
    setNotes(res.notes);
    setSubjects(res.subjects);
    if (!activeNote && res.notes.length > 0) {
      const detail = await api.getNoteDetail(res.notes[0].id);
      setActiveNote(detail);
      setEditTitle(detail.title);
      setEditSubject(detail.subject || "综合");
      setEditContent(detail.content || "");
    }
  }, [selectedSubject, searchQ, activeNote]);

  useEffect(() => {
    loadNotesList();
  }, [loadNotesList]);

  // 选中某篇笔记并从 D 盘读取正文
  const handleSelectNote = async (id: number) => {
    setQuizList([]);
    setQuizAnswers({});
    setQuizCollapsed(false);
    const detail = await api.getNoteDetail(id);
    setActiveNote(detail);
    setEditTitle(detail.title);
    setEditSubject(detail.subject || "综合");
    setEditContent(detail.content || "");
  };

  // 保存笔记正文修改回 D 盘 .md 文件
  const handleSaveNote = async () => {
    if (!activeNote || !editTitle.trim()) return;
    setSaving(true);
    setToast(null);
    try {
      const updated = await api.updateNote(activeNote.id, {
        title: editTitle.trim(),
        subject: editSubject.trim() || "综合",
        content: editContent,
      });
      setActiveNote(updated);
      setToast({ type: "ok", text: `已保存并同步写入 D 盘笔记文件：${updated.file_path}` });
      await loadNotesList();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "保存失败" });
    } finally {
      setSaving(false);
    }
  };

  // 新建笔记
  const handleCreateNote = async () => {
    if (!newTitle.trim() || !newContent.trim()) return;
    try {
      const created = await api.createNote({
        title: newTitle.trim(),
        subject: newSubject.trim() || "综合",
        tags: [newSubject.trim() || "综合"],
        summary: newContent.trim().slice(0, 120),
        content: newContent.trim(),
      });
      setShowNewModal(false);
      setNewTitle("");
      setNewContent("");
      setActiveNote(created);
      setEditTitle(created.title);
      setEditSubject(created.subject || "综合");
      setEditContent(created.content || "");
      setToast({ type: "ok", text: "新笔记已存入 D 盘并加入列表！" });
      await loadNotesList();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "新建笔记失败" });
    }
  };

  const handleDeleteNote = async (id: number) => {
    await api.deleteNote(id);
    if (activeNote?.id === id) {
      setActiveNote(null);
      setEditTitle("");
      setEditContent("");
      // 删除当前打开的笔记时，同步清空并恢复自测题面板状态
      setQuizList([]);
      setQuizAnswers({});
      setQuizCollapsed(false);
    }
    await loadNotesList();
    onDataChanged();
  };

  // 翻笔记提问
  const handleAskNotes = async () => {
    if (!question.trim()) return;
    setAsking(true);
    setToast(null);
    try {
      const res = await api.askNotes(question.trim(), selectedSubject);
      setRagResult(res);
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "提问失败" });
    } finally {
      setAsking(false);
    }
  };

  // 一键生成记忆闪卡
  const handleMakeCards = async () => {
    if (!activeNote) return;
    setGeneratingCards(true);
    setToast(null);
    try {
      const res = await api.generateCardsFromNote(activeNote.id);
      setToast({ type: "ok", text: `✨ 已从这篇笔记生成 ${res.count} 张记忆闪卡，去「记忆闪卡」就能开背啦！` });
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "生成闪卡失败" });
    } finally {
      setGeneratingCards(false);
    }
  };

  // 一键出 5 道自测题
  const handleMakeQuiz = async () => {
    if (!activeNote) return;
    setGeneratingQuiz(true);
    setToast(null);
    try {
      const res = await api.generateQuizFromNote(activeNote.id);
      setQuizList(res.quiz);
      setQuizAnswers({});
      // 每次新生成自测题时默认展开面板
      setQuizCollapsed(false);
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "出题失败" });
    } finally {
      setGeneratingQuiz(false);
    }
  };

  // 重置当前自测题作答记录（不切换频道即可重做本组题目）
  const handleResetQuiz = () => {
    setQuizAnswers({});
    setQuizCollapsed(false);
  };

  // 清空并关闭自测题面板（无需切换频道即可重置自测区）
  const handleClearQuiz = () => {
    setQuizList([]);
    setQuizAnswers({});
    setQuizCollapsed(false);
  };

  // 自测答错时一键收进错题复盘本
  const handleSaveWrong = async (q: QuizQuestion, picked: string) => {
    await api.addWrongQuestion({
      subject: activeNote?.subject || "综合",
      question: q.question,
      options: q.options,
      correct_answer: q.answer,
      user_answer: picked,
      explanation: q.explanation,
    });
    setToast({ type: "ok", text: "已收进「错题复盘本」，可在记忆闪卡页右栏随时巩固！" });
  };

  // 方案 A：上传 PDF/Word/PPT/板书照片，一次性消化成 4 合 1 复习包
  const handleDigestUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setDigesting(true);
    setToast(null);
    setAddedEvents({});
    try {
      const res = await api.digestMaterial(file, digestSubject.trim());
      setDigestResult(res);
      setToast({ type: "ok", text: `已消化《${file.name}》！笔记和 ${res.flashcards.length} 张闪卡已自动入库。` });
      await loadNotesList();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "资料解析失败" });
    } finally {
      setDigesting(false);
      e.target.value = "";
    }
  };

  // 方案 A：新旧文本对比
  const handleRunDiffText = async () => {
    if (!oldText.trim() || !newText.trim()) return;
    setDiffing(true);
    setToast(null);
    try {
      const res = await api.diffTexts({
        old_name: oldName.trim() || "旧版文件",
        old_text: oldText.trim(),
        new_name: newName.trim() || "新版文件",
        new_text: newText.trim(),
      });
      setDiffResult({ summary: res.summary, changes: res.changes });
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "对比失败" });
    } finally {
      setDiffing(false);
    }
  };

  // 方案 A：上传两份文档直接找不同
  const handleDiffFiles = async (e: ChangeEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const oldInput = form.elements.namedItem("oldFile") as HTMLInputElement | null;
    const newInput = form.elements.namedItem("newFile") as HTMLInputElement | null;
    const oldFile = oldInput?.files?.[0];
    const newFile = newInput?.files?.[0];
    if (!oldFile || !newFile) {
      setToast({ type: "err", text: "请同时选择旧版和新版两份文件（PDF / Word / TXT）" });
      return;
    }
    setDiffing(true);
    setToast(null);
    try {
      const res = await api.diffFiles(oldFile, newFile);
      setDiffResult({ summary: res.summary, changes: res.changes });
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "文件对比失败" });
    } finally {
      setDiffing(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* 顶部模式切换栏 */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white border border-slate-200/80 rounded-2xl p-3.5 shadow-2xs">
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              ["library", "📘 知识笔记 & 翻笔记提问"],
              ["digest", "📸 全能资料消化炉（PDF / PPT / 板书）"],
              ["diff", "🔍 新旧文件找不同"],
            ] as Array<[SubTab, string]>
          ).map(([k, label]) => (
            <button
              key={k}
              onClick={() => setSubTab(k)}
              className={`px-3.5 py-2 rounded-xl text-xs sm:text-sm font-medium transition cursor-pointer ${
                subTab === k ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <button
          onClick={() => setShowNewModal(true)}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs sm:text-sm font-semibold cursor-pointer"
        >
          <Plus className="w-4 h-4" /> 新建笔记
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

      {/* 1. 知识笔记三栏工作台 */}
      {subTab === "library" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* 左栏：列表与筛选 */}
          <aside className="lg:col-span-3 bg-white border border-slate-200/80 rounded-2xl p-4 space-y-3">
            <input
              type="text"
              value={searchQ}
              onChange={(e) => setSearchQ(e.target.value)}
              placeholder="搜索标题、标签..."
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />
            <div className="flex flex-wrap gap-1">
              <button
                onClick={() => setSelectedSubject("")}
                className={`px-2 py-1 rounded-lg text-[11px] cursor-pointer ${
                  selectedSubject === "" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                }`}
              >
                全部
              </button>
              {subjects.map((s) => (
                <button
                  key={s}
                  onClick={() => setSelectedSubject(s)}
                  className={`px-2 py-1 rounded-lg text-[11px] cursor-pointer ${
                    selectedSubject === s ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>

            <div className="space-y-2 max-h-[420px] overflow-y-auto">
              {notes.length === 0 ? (
                <div className="py-8 text-center text-xs text-slate-400">
                  还没有笔记，点右上角新建或用“资料消化炉”导入一份课件试试！
                </div>
              ) : (
                notes.map((n) => (
                  <div
                    key={n.id}
                    onClick={() => handleSelectNote(n.id)}
                    className={`p-3 rounded-xl border cursor-pointer transition group relative ${
                      activeNote?.id === n.id
                        ? "border-indigo-500 bg-indigo-50/60"
                        : "border-slate-200/80 hover:bg-slate-50"
                    }`}
                  >
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDeleteNote(n.id);
                      }}
                      className="opacity-0 group-hover:opacity-100 absolute top-2 right-2 p-1 text-slate-400 hover:text-rose-600 cursor-pointer"
                      title="删除笔记"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                    <div className="font-semibold text-xs text-slate-900 pr-5 truncate">{n.title}</div>
                    <div className="text-[11px] text-slate-500 mt-1 flex items-center justify-between">
                      <span>{n.subject || "综合"}</span>
                      <span>{n.created_at.slice(0, 10)}</span>
                    </div>
                  </div>
                ))
              )}
            </div>
          </aside>

          {/* 中栏：读写编辑区 + 一键制卡/出题 */}
          <section className="lg:col-span-5 bg-white border border-slate-200/80 rounded-2xl p-4 md:p-5 space-y-3">
            {!activeNote ? (
              <div className="py-20 text-center text-sm text-slate-400">
                在左侧选择一篇笔记即可阅读或编辑，所有内容实时保存在你的 D 盘 `.md` 文件里。
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-100">
                  <input
                    type="text"
                    value={editSubject}
                    onChange={(e) => setEditSubject(e.target.value)}
                    className="text-xs px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 font-semibold w-28"
                  />
                  <span className="text-[11px] text-slate-400 truncate max-w-[240px]" title={activeNote.file_path}>
                    D 盘同步：{activeNote.file_path.split("\\").pop()}
                  </span>
                </div>

                <input
                  type="text"
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="w-full font-bold text-base text-slate-900 border-b border-transparent focus:border-indigo-300 focus:outline-none py-1"
                />

                <textarea
                  rows={12}
                  value={editContent}
                  onChange={(e) => setEditContent(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50/60 p-3 text-xs sm:text-sm leading-relaxed font-sans focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:bg-white"
                />

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <div className="flex flex-wrap gap-2">
                    <button
                      onClick={handleMakeCards}
                      disabled={generatingCards}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
                    >
                      <Sparkles className="w-3.5 h-3.5" />
                      {generatingCards ? "制卡中..." : "一键生成记忆闪卡"}
                    </button>
                    <button
                      onClick={handleMakeQuiz}
                      disabled={generatingQuiz}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-sky-50 text-sky-700 hover:bg-sky-100 text-xs font-medium disabled:opacity-50 cursor-pointer"
                    >
                      <BookOpen className="w-3.5 h-3.5" />
                      {generatingQuiz ? "出题中..." : "出 5 道自测题"}
                    </button>
                  </div>

                  <button
                    onClick={handleSaveNote}
                    disabled={saving}
                    className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-xl bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700 disabled:opacity-50 cursor-pointer"
                  >
                    <Save className="w-3.5 h-3.5" />
                    {saving ? "保存中..." : "保存修改"}
                  </button>
                </div>

                {/* 内置随堂自测面板（支持随时收起、重置作答与清空关闭） */}
                {quizList.length > 0 && (
                  <div className="mt-4 pt-4 border-t border-slate-100 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="text-xs font-bold text-slate-800">
                        📝 随堂自测（已答 {Object.keys(quizAnswers).length} / {quizList.length} 题
                        {quizCollapsed ? " · 已收起" : ""}）
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                        {/* 随时收起/展开按钮 */}
                        <button
                          onClick={() => setQuizCollapsed((v) => !v)}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200 font-medium cursor-pointer transition"
                        >
                          {quizCollapsed ? (
                            <>
                              <ChevronDown className="w-3.5 h-3.5" /> 展开
                            </>
                          ) : (
                            <>
                              <ChevronUp className="w-3.5 h-3.5" /> 收起
                            </>
                          )}
                        </button>
                        {/* 清空作答状态，方便直接重做本轮自测题 */}
                        <button
                          onClick={handleResetQuiz}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-sky-50 text-sky-700 hover:bg-sky-100 font-medium cursor-pointer transition"
                        >
                          <RotateCcw className="w-3 h-3" /> 重置作答
                        </button>
                        {/* 清空关闭整个自测面板，无需切换频道即可重置 */}
                        <button
                          onClick={handleClearQuiz}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-rose-50 text-rose-600 hover:bg-rose-100 font-medium cursor-pointer transition"
                        >
                          <X className="w-3.5 h-3.5" /> 清空关闭
                        </button>
                      </div>
                    </div>

                    {!quizCollapsed && (
                      <>
                        {quizList.map((q, idx) => {
                          const picked = quizAnswers[idx];
                          const isRight = picked === q.answer;
                          return (
                            <div key={idx} className="rounded-xl bg-slate-50 border border-slate-200/70 p-3 space-y-2 text-xs">
                              <div className="font-semibold text-slate-900">
                                {idx + 1}. {q.question}
                              </div>
                              <div className="space-y-1">
                                {q.options.map((opt) => {
                                  const letter = opt.trim().slice(0, 1).toUpperCase();
                                  const selected = picked === letter;
                                  return (
                                    <button
                                      key={opt}
                                      onClick={() => setQuizAnswers((prev) => ({ ...prev, [idx]: letter }))}
                                      className={`w-full text-left px-2.5 py-1.5 rounded-lg border transition cursor-pointer ${
                                        selected
                                          ? letter === q.answer
                                            ? "bg-emerald-50 border-emerald-400 text-emerald-800"
                                            : "bg-rose-50 border-rose-400 text-rose-800"
                                          : "bg-white border-slate-200 hover:bg-slate-100"
                                      }`}
                                    >
                                      {opt}
                                    </button>
                                  );
                                })}
                              </div>
                              {picked && (
                                <div className={`p-2 rounded-lg ${isRight ? "bg-emerald-50 text-emerald-800" : "bg-rose-50 text-rose-800"}`}>
                                  <div>
                                    <b>{isRight ? "✅ 答对啦！" : `❌ 正确答案是 ${q.answer}。`}</b>
                                    {q.explanation}
                                  </div>
                                  {!isRight && (
                                    <button
                                      onClick={() => handleSaveWrong(q, picked)}
                                      className="mt-1.5 text-[11px] font-semibold underline cursor-pointer"
                                    >
                                      + 收进错题复盘本
                                    </button>
                                  )}
                                </div>
                              )}
                            </div>
                          );
                        })}

                        {/* 底部快捷操作栏：做完最后一道题无需回滚到顶部即可收起或重置 */}
                        <div className="flex items-center justify-end gap-2 pt-1 text-[11px]">
                          <button
                            onClick={() => setQuizCollapsed(true)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200 font-medium cursor-pointer transition"
                          >
                            <ChevronUp className="w-3.5 h-3.5" /> 收起自测
                          </button>
                          <button
                            onClick={handleResetQuiz}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-sky-50 text-sky-700 hover:bg-sky-100 font-medium cursor-pointer transition"
                          >
                            <RotateCcw className="w-3 h-3" /> 重置作答
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                )}
              </>
            )}
          </section>

          {/* 右栏：翻笔记提问（本地 RAG） */}
          <section className="lg:col-span-4 bg-white border border-slate-200/80 rounded-2xl p-4 space-y-3 flex flex-col">
            <div>
              <h3 className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                <MessageSquare className="w-4 h-4 text-indigo-600" /> 翻笔记提问
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                AI 只翻你自己的笔记本回答问题，每句都有出处，不胡编。
              </p>
            </div>

            <textarea
              rows={3}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="例如：快速排序什么时候会退化？我之前记的优化办法是什么？"
              className="w-full rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:bg-white"
            />
            <button
              onClick={handleAskNotes}
              disabled={asking || !question.trim()}
              className="w-full py-2 rounded-xl bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
            >
              {asking ? "正在翻你的笔记..." : "帮我翻笔记解答"}
            </button>

            {ragResult && (
              <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3.5 space-y-2 text-xs">
                {ragResult.cited_titles.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {ragResult.cited_titles.map((t, i) => (
                      <span key={i} className="px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 font-medium">
                        📖 引用：《{t}》
                      </span>
                    ))}
                  </div>
                )}
                <div className="text-slate-700 whitespace-pre-wrap leading-relaxed">{ragResult.answer}</div>
              </div>
            )}
          </section>
        </div>
      )}

      {/* 2. 方案 A：全能资料消化炉 */}
      {subTab === "digest" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-5 bg-white border border-slate-200/80 rounded-2xl p-5 space-y-4">
            <div>
              <h2 className="font-bold text-slate-900 text-base">📸 全能资料消化炉</h2>
              <p className="text-xs text-slate-500 mt-1">
                把整份 PDF 课件、Word 通知、PPT 或课堂板书照片扔进来，一次吐出：<b>笔记 + 闪卡 + 自测题 + 关键日期</b>！
              </p>
            </div>

            <input
              type="text"
              value={digestSubject}
              onChange={(e) => setDigestSubject(e.target.value)}
              placeholder="指定科目（可选，如：数据结构；留空由 AI 自动判断）"
              className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm"
            />

            <label className="block rounded-2xl border-2 border-dashed border-indigo-200 bg-indigo-50/30 hover:bg-indigo-50/60 p-8 text-center cursor-pointer transition">
              <FileUp className="w-9 h-9 text-indigo-600 mx-auto mb-2" />
              <div className="text-sm font-semibold text-slate-800">
                {digesting ? "正在拆解资料并生成 4 合 1 复习包..." : "点击选择 PDF / DOCX / PPTX / 图片"}
              </div>
              <div className="text-xs text-slate-400 mt-1">
                板书照片与扫描版 PDF 自动走你的 DeepSeek 识图
              </div>
              <input
                type="file"
                accept=".pdf,.docx,.pptx,.txt,.md,.csv,image/*"
                onChange={handleDigestUpload}
                disabled={digesting}
                className="hidden"
              />
            </label>
          </div>

          <div className="lg:col-span-7 bg-white border border-slate-200/80 rounded-2xl p-5 space-y-4">
            {!digestResult ? (
              <div className="py-16 text-center text-sm text-slate-400">
                左边上传任意课件或板书截图后，这里会直接展示生成的全套复习包。
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-100">
                  <div>
                    <span className="text-xs px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 font-medium">
                      {digestResult.note.subject}
                    </span>
                    <h3 className="font-bold text-slate-900 mt-1">{digestResult.note.title}</h3>
                  </div>
                  <span className="text-xs text-emerald-600 font-medium">✓ 已自动存进知识笔记 & 闪卡库</span>
                </div>

                <div className="rounded-xl bg-slate-50 p-3.5 text-xs text-slate-700 leading-relaxed whitespace-pre-wrap max-h-48 overflow-y-auto">
                  {digestResult.note.content}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div className="rounded-xl border border-slate-200 p-3 space-y-1.5">
                    <div className="font-bold text-indigo-700">✨ 已生成闪卡（{digestResult.flashcards.length} 张）</div>
                    {digestResult.flashcards.slice(0, 3).map((c) => (
                      <div key={c.id} className="bg-slate-50 p-2 rounded-lg text-slate-700 truncate">
                        问：{c.front}
                      </div>
                    ))}
                  </div>

                  <div className="rounded-xl border border-slate-200 p-3 space-y-1.5">
                    <div className="font-bold text-sky-700">📝 自测题预览（{digestResult.quiz.length} 题）</div>
                    {digestResult.quiz.slice(0, 2).map((q, i) => (
                      <div key={i} className="bg-slate-50 p-2 rounded-lg text-slate-700 truncate">
                        {i + 1}. {q.question}
                      </div>
                    ))}
                  </div>
                </div>

                {digestResult.extracted_events.length > 0 && (
                  <div className="space-y-2">
                    <div className="text-xs font-bold text-amber-800">⏰ 顺手揪出的关键日期：</div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {digestResult.extracted_events.map((ev, i) => (
                        <div key={i} className="rounded-xl bg-amber-50 border border-amber-200 p-2.5 flex items-center justify-between gap-2 text-xs">
                          <div className="min-w-0">
                            <div className="font-semibold truncate">{ev.title}</div>
                            <div className="text-amber-800">{ev.event_date}</div>
                          </div>
                          <button
                            disabled={addedEvents[i]}
                            onClick={async () => {
                              await api.createEvent({
                                title: ev.title,
                                category: ev.category || "homework",
                                event_date: ev.event_date,
                                priority: ev.priority || "high",
                                description: ev.description || "",
                              });
                              setAddedEvents((prev) => ({ ...prev, [i]: true }));
                              onDataChanged();
                            }}
                            className="shrink-0 px-2.5 py-1 rounded-lg bg-amber-600 text-white font-medium cursor-pointer disabled:opacity-50"
                          >
                            {addedEvents[i] ? <Check className="w-3.5 h-3.5" /> : <CalendarPlus className="w-3.5 h-3.5" />}
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {/* 3. 方案 A：新旧文件找不同 */}
      {subTab === "diff" && (
        <div className="bg-white border border-slate-200/80 rounded-2xl p-5 space-y-5">
          <div>
            <h2 className="font-bold text-slate-900 flex items-center gap-2">
              <FileSearch className="w-5 h-5 text-indigo-600" /> 新旧文件自动找不同
            </h2>
            <p className="text-xs text-slate-500 mt-1">
              把去年和今年的竞赛章程、奖学金办法贴进来（或直接传两份 PDF/Word 文件），一眼标出到底改了哪几条！
            </p>
          </div>

          <form onSubmit={handleDiffFiles} className="rounded-xl bg-slate-50 border border-slate-200/80 p-4 flex flex-wrap items-center gap-3 text-xs">
            <label className="flex-1 min-w-[180px]">
              <span className="font-medium text-slate-700 block mb-1">旧版文件（PDF/DOCX/TXT）</span>
              <input name="oldFile" type="file" accept=".pdf,.docx,.txt,.md" className="w-full text-xs" />
            </label>
            <label className="flex-1 min-w-[180px]">
              <span className="font-medium text-slate-700 block mb-1">新版文件（PDF/DOCX/TXT）</span>
              <input name="newFile" type="file" accept=".pdf,.docx,.txt,.md" className="w-full text-xs" />
            </label>
            <button
              type="submit"
              disabled={diffing}
              className="px-4 py-2 rounded-xl bg-indigo-600 text-white font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
            >
              {diffing ? "正在对比..." : "对比这两份文件"}
            </button>
          </form>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <div className="space-y-2">
              <input
                type="text"
                value={oldName}
                onChange={(e) => setOldName(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-1.5 font-medium"
              />
              <textarea
                rows={5}
                value={oldText}
                onChange={(e) => setOldText(e.target.value)}
                placeholder="或者直接在这里粘贴旧版通知正文..."
                className="w-full rounded-xl border border-slate-200 p-3"
              />
            </div>
            <div className="space-y-2">
              <input
                type="text"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-1.5 font-medium"
              />
              <textarea
                rows={5}
                value={newText}
                onChange={(e) => setNewText(e.target.value)}
                placeholder="这里粘贴新版通知正文..."
                className="w-full rounded-xl border border-slate-200 p-3"
              />
            </div>
          </div>

          <button
            onClick={handleRunDiffText}
            disabled={diffing || !oldText.trim() || !newText.trim()}
            className="px-4 py-2 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold disabled:opacity-50 cursor-pointer"
          >
            {diffing ? "正在抓差异..." : "对比上面两段文本"}
          </button>

          {diffResult && (
            <div className="space-y-3 pt-2 border-t border-slate-100">
              <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs text-amber-900">
                <b>总结：</b>{diffResult.summary}
              </div>
              {diffResult.changes.map((ch, idx) => (
                <div key={idx} className="rounded-xl border border-slate-200 p-3.5 space-y-1.5 text-xs">
                  <div className="font-bold text-slate-900">
                    变化 {idx + 1} · {ch.title}
                  </div>
                  <div className="px-2.5 py-1.5 rounded-lg bg-rose-50 text-rose-800">旧版：{ch.old_detail}</div>
                  <div className="px-2.5 py-1.5 rounded-lg bg-emerald-50 text-emerald-800">新版：{ch.new_detail}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 新建笔记弹窗 */}
      {showNewModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-lg w-full p-5 space-y-3.5 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">新建一篇知识笔记</h3>
              <button onClick={() => setShowNewModal(false)} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="grid grid-cols-3 gap-2.5 text-sm">
              <input
                type="text"
                placeholder="笔记标题"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                className="col-span-2 rounded-xl border border-slate-200 px-3 py-2"
              />
              <input
                type="text"
                placeholder="科目"
                value={newSubject}
                onChange={(e) => setNewSubject(e.target.value)}
                className="rounded-xl border border-slate-200 px-3 py-2"
              />
            </div>
            <textarea
              rows={8}
              placeholder="写下你的知识点总结（支持 Markdown 语法，自动存入 D 盘 notes 目录）"
              value={newContent}
              onChange={(e) => setNewContent(e.target.value)}
              className="w-full rounded-xl border border-slate-200 p-3 text-sm"
            />
            <div className="flex justify-end gap-2">
              <button onClick={() => setShowNewModal(false)} className="px-4 py-2 rounded-xl border border-slate-200 text-sm cursor-pointer">
                取消
              </button>
              <button
                onClick={handleCreateNote}
                disabled={!newTitle.trim() || !newContent.trim()}
                className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
              >
                保存进 D 盘
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
