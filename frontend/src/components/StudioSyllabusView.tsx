import { useMemo, useRef, useState } from "react";
import {
  BookMarked,
  Camera,
  CheckSquare,
  FileText,
  FileUp,
  Loader2,
  Pencil,
  Plus,
  SlidersHorizontal,
  Trash2,
} from "lucide-react";
import { RecipeEditorModal } from "./StudioModals";
import type { StudioSection, SyllabusChapter, TextbookSyllabus } from "../types";

interface Props {
  syllabi: TextbookSyllabus[];
  activeSyllabus: TextbookSyllabus | null;
  busy: boolean;
  onSelectSyllabus: (id: number) => void;
  onDeleteSyllabus: (id: number) => Promise<void>;
  onGenerateBook: (bookTitle: string) => Promise<void>;
  onUploadSyllabusFile: (bookTitle: string, file: File) => Promise<void>;
  onScanPhoto: (scanKind: "catalog" | "teacher_key" | "homework", file: File) => Promise<void>;
  onUpdateChapters: (chapters: SyllabusChapter[]) => Promise<void>;
  onLaunchExam: (payload: {
    timer_minutes: number;
    include_know: boolean;
    exam_mode: "practice" | "exam";
    pass_score: number;
    sections?: StudioSection[];
    export_word?: boolean;
  }) => Promise<void>;
}

const DEFAULT_SYLLABUS_SECTIONS: StudioSection[] = [
  { id: "syl_def_1", name: "一、范围单选", atomType: "choice", count: 5, pointsEach: 6 },
  { id: "syl_def_2", name: "二、范围填空", atomType: "blank", count: 4, pointsEach: 10 },
  { id: "syl_def_3", name: "三、综合大题", atomType: "essay", count: 2, pointsEach: 15 },
];

/**
 * 解析小节标题里的「章.节」编号（如 "5.2 微积分基本公式" → { ch: 5, sec: 2 }）
 */
function parseSectionCode(title: string): { ch: number; sec: number } | null {
  const m = title.trim().match(/^(\d+)\.(\d+)/);
  if (!m) return null;
  return { ch: Number(m[1]), sec: Number(m[2]) };
}

/**
 * 解析章标题里的章号（如 "第 3 章 ..." → 3），未写明则回退序号
 */
function parseChapterNumber(name: string, fallbackIdx: number): number {
  const m = name.match(/第?\s*(\d+)\s*章/);
  if (m) return Number(m[1]);
  return fallbackIdx + 1;
}

/**
 * 无电子版教材拼图器 2.0：
 * 1. 左栏：多教材切换、报书名建完整目录、上传考纲文件、拍目录/重点/习题；
 * 2. 右栏：自由圈定考试范围（章级勾选、小节三态分段胶囊、范围速选框如 "1-3, 5.1-5.2"、手动增删改章节）；
 * 3. 吸底条：选定是否抽考了解节、模考/刷题模式、时长与自定义题型出卷。
 */
export function StudioSyllabusView({
  syllabi,
  activeSyllabus,
  busy,
  onSelectSyllabus,
  onDeleteSyllabus,
  onGenerateBook,
  onUploadSyllabusFile,
  onScanPhoto,
  onUpdateChapters,
  onLaunchExam,
}: Props) {
  const [bookName, setBookName] = useState("同济第七版《高等数学》上册");
  const [scanKind, setScanKind] = useState<"catalog" | "teacher_key" | "homework">("catalog");
  const photoRef = useRef<HTMLInputElement | null>(null);
  const docRef = useRef<HTMLInputElement | null>(null);

  // 范围速选与手动新增/重命名状态
  const [rangeInput, setRangeInput] = useState("");
  const [rangeTip, setRangeTip] = useState("");
  const [addingChapter, setAddingChapter] = useState(false);
  const [newChapterName, setNewChapterName] = useState("");
  const [addingSecChIdx, setAddingSecChIdx] = useState<number | null>(null);
  const [newSecTitle, setNewSecTitle] = useState("");
  const [editingSec, setEditingSec] = useState<{ chIdx: number; secIdx: number; text: string } | null>(null);

  // 出卷配置状态
  const [includeKnow, setIncludeKnow] = useState(false);
  const [examMode, setExamMode] = useState<"exam" | "practice">("exam");
  const [timerMinutes, setTimerMinutes] = useState(90);
  const [customRecipeOpen, setCustomRecipeOpen] = useState(false);

  const chapters = activeSyllabus?.chapters || [];

  // 实时统计各状态小节数量与选定章节数
  const stats = useMemo(() => {
    let mustCount = 0;
    let knowCount = 0;
    let skipCount = 0;
    let mustChars = 0;
    let selectedChapterCount = 0;
    chapters.forEach((ch) => {
      let chHasSelected = false;
      ch.sections.forEach((sec) => {
        if (sec.status === "must") {
          mustCount += 1;
          mustChars += Number(sec.chars || 100);
          chHasSelected = true;
        } else if (sec.status === "know") {
          knowCount += 1;
          if (includeKnow) chHasSelected = true;
        } else {
          skipCount += 1;
        }
      });
      if (chHasSelected) selectedChapterCount += 1;
    });
    return { mustCount, knowCount, skipCount, mustChars, selectedChapterCount };
  }, [chapters, includeKnow]);

  // 直接将某小节切换为指定状态（必考 / 了解 / 不考）
  const setSectionStatus = async (chIdx: number, secIdx: number, status: "must" | "know" | "skip") => {
    const next = chapters.map((ch, ci) =>
      ci !== chIdx
        ? ch
        : {
            ...ch,
            sections: ch.sections.map((sec, si) => (si !== secIdx ? sec : { ...sec, status })),
          }
    );
    await onUpdateChapters(next);
  };

  // 一键设置整章所有小节状态
  const setChapterStatus = async (chIdx: number, status: "must" | "know" | "skip") => {
    const next = chapters.map((ch, ci) =>
      ci !== chIdx
        ? ch
        : {
            ...ch,
            sections: ch.sections.map((sec) => ({ ...sec, status })),
          }
    );
    await onUpdateChapters(next);
  };

  // 全局一键全选 / 全不考 / 仅选前 3 章
  const setAllStatus = async (mode: "all_must" | "all_skip" | "first_3") => {
    const next = chapters.map((ch, ci) => ({
      ...ch,
      sections: ch.sections.map((sec) => ({
        ...sec,
        status:
          mode === "all_must"
            ? ("must" as const)
            : mode === "all_skip"
            ? ("skip" as const)
            : ci < 3
            ? ("must" as const)
            : ("skip" as const),
      })),
    }));
    setRangeTip("");
    await onUpdateChapters(next);
  };

  /**
   * 0 Token 自然范围速选解析器：
   * 支持输入如 "1-3"、"1, 2, 5.1-5.2"、"第1章、第3章"，自动把命中章节设为必考，其余设为不考。
   */
  const handleApplyRangeExpr = async () => {
    const raw = rangeInput.trim();
    if (!raw) return;

    const chRanges: Array<[number, number]> = [];
    const secRanges: Array<{ ch: number; from: number; to: number }> = [];

    const tokens = raw.split(/[,，、;；\s]+/).filter(Boolean);
    for (const tk of tokens) {
      const cleanTk = tk.replace(/第|章|节/g, "");
      // 匹配 "5.1-5.3" 或 "5.1-3"
      const sm = cleanTk.match(/^(\d+)\.(\d+)\s*[-~至到]\s*(?:(\d+)\.)?(\d+)$/);
      if (sm) {
        const ch = Number(sm[1]);
        const s1 = Number(sm[2]);
        const s2 = Number(sm[4]);
        secRanges.push({ ch, from: Math.min(s1, s2), to: Math.max(s1, s2) });
        continue;
      }
      // 匹配单节 "5.2"
      const sSingle = cleanTk.match(/^(\d+)\.(\d+)$/);
      if (sSingle) {
        const ch = Number(sSingle[1]);
        const s = Number(sSingle[2]);
        secRanges.push({ ch, from: s, to: s });
        continue;
      }
      // 匹配章范围 "1-3"
      const cm = cleanTk.match(/^(\d+)\s*[-~至到]\s*(\d+)$/);
      if (cm) {
        const c1 = Number(cm[1]);
        const c2 = Number(cm[2]);
        chRanges.push([Math.min(c1, c2), Math.max(c1, c2)]);
        continue;
      }
      // 匹配单章 "2"
      const cSingle = cleanTk.match(/^(\d+)$/);
      if (cSingle) {
        const c = Number(cSingle[1]);
        chRanges.push([c, c]);
      }
    }

    if (chRanges.length === 0 && secRanges.length === 0) {
      setRangeTip("未识别到范围，请输入如：1-3 或 1, 2, 5.1-5.2");
      return;
    }

    let hitCount = 0;
    const next = chapters.map((ch, ci) => {
      const chNum = parseChapterNumber(ch.name, ci);
      const chMatched = chRanges.some(([a, b]) => chNum >= a && chNum <= b);
      return {
        ...ch,
        sections: ch.sections.map((sec, si) => {
          const code = parseSectionCode(sec.title);
          const secNum = code ? code.sec : si + 1;
          const codeCh = code ? code.ch : chNum;
          const secMatched = secRanges.some((r) => r.ch === codeCh && secNum >= r.from && secNum <= r.to);
          const hit = chMatched || secMatched;
          if (hit) hitCount += 1;
          return { ...sec, status: hit ? ("must" as const) : ("skip" as const) };
        }),
      };
    });

    setRangeTip(hitCount > 0 ? `已圈定 ${hitCount} 个必考小节` : "未匹配到对应章节编号");
    await onUpdateChapters(next);
  };

  // 手动增删改章节/小节
  const handleAddChapter = async () => {
    if (!newChapterName.trim()) return;
    const next: SyllabusChapter[] = [
      ...chapters,
      {
        name: newChapterName.trim(),
        sections: [{ title: "1. 核心考点", status: "must", chars: 100 }],
      },
    ];
    setNewChapterName("");
    setAddingChapter(false);
    await onUpdateChapters(next);
  };

  const handleDeleteChapter = async (chIdx: number) => {
    const next = chapters.filter((_, ci) => ci !== chIdx);
    await onUpdateChapters(next);
  };

  const handleAddSection = async (chIdx: number) => {
    if (!newSecTitle.trim()) return;
    const next = chapters.map((ch, ci) =>
      ci !== chIdx
        ? ch
        : {
            ...ch,
            sections: [...ch.sections, { title: newSecTitle.trim(), status: "must" as const, chars: 100 }],
          }
    );
    setNewSecTitle("");
    setAddingSecChIdx(null);
    await onUpdateChapters(next);
  };

  const handleDeleteSection = async (chIdx: number, secIdx: number) => {
    const next = chapters.map((ch, ci) =>
      ci !== chIdx ? ch : { ...ch, sections: ch.sections.filter((_, si) => si !== secIdx) }
    );
    await onUpdateChapters(next);
  };

  const handleSaveRenameSection = async () => {
    if (!editingSec || !editingSec.text.trim()) {
      setEditingSec(null);
      return;
    }
    const next = chapters.map((ch, ci) =>
      ci !== editingSec.chIdx
        ? ch
        : {
            ...ch,
            sections: ch.sections.map((sec, si) =>
              si !== editingSec.secIdx ? sec : { ...sec, title: editingSec.text.trim() }
            ),
          }
    );
    setEditingSec(null);
    await onUpdateChapters(next);
  };

  const launchableCount = stats.mustCount + (includeKnow ? stats.knowCount : 0);

  return (
    <div className="space-y-4 pb-20">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* 左栏：我的教材书架 + 导入/识图 */}
        <aside className="lg:col-span-4 space-y-4">
          {syllabi.length > 0 && (
            <div className="rounded-2xl bg-white border border-slate-200/80 p-4 shadow-2xs space-y-2">
              <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900">
                <BookMarked className="w-3.5 h-3.5 text-indigo-600" />
                <span>我的教材目录 ({syllabi.length})</span>
              </div>
              <div className="space-y-1 max-h-44 overflow-y-auto">
                {syllabi.map((s) => {
                  const active = activeSyllabus?.id === s.id;
                  return (
                    <div key={s.id} className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => onSelectSyllabus(s.id)}
                        className={`flex-1 min-w-0 text-left px-3 py-1.5 rounded-xl text-xs font-semibold truncate cursor-pointer transition ${
                          active ? "bg-indigo-50 text-indigo-700" : "text-slate-600 hover:bg-slate-100"
                        }`}
                      >
                        {s.book_title}
                      </button>
                      {syllabi.length > 1 && (
                        <button
                          type="button"
                          onClick={() => onDeleteSyllabus(s.id)}
                          className="p-1 text-slate-300 hover:text-rose-600 cursor-pointer"
                          title="删除此教材"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          <div className="rounded-2xl bg-white border border-slate-200/80 p-4 shadow-2xs space-y-3">
            <h3 className="font-bold text-slate-900 text-sm">导入新教材 / 考纲</h3>
            <input
              type="text"
              value={bookName}
              onChange={(e) => setBookName(e.target.value)}
              placeholder="输入教材书名或考纲名称..."
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
            />
            <button
              type="button"
              disabled={busy}
              onClick={() => onGenerateBook(bookName)}
              className="w-full py-2 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              {busy ? "生成中..." : "报书名生成完整目录"}
            </button>

            <input
              ref={docRef}
              type="file"
              accept=".pdf,.docx,.txt,.md,.csv"
              className="hidden"
              onChange={async (e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (f) await onUploadSyllabusFile(bookName, f);
              }}
            />
            <button
              type="button"
              disabled={busy}
              onClick={() => docRef.current?.click()}
              className="w-full inline-flex items-center justify-center gap-1.5 py-2 rounded-xl border border-slate-200 bg-slate-50 hover:border-indigo-400 text-xs font-semibold text-slate-700 cursor-pointer disabled:opacity-50"
            >
              <FileUp className="w-3.5 h-3.5 text-indigo-600" />
              上传考纲/目录文档 (.pdf/.docx/.txt)
            </button>

            <input
              ref={photoRef}
              type="file"
              accept="image/*"
              className="hidden"
              onChange={async (e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (f) await onScanPhoto(scanKind, f);
              }}
            />

            <div className="grid grid-cols-3 gap-2 pt-1">
              {[
                { kind: "catalog" as const, label: "拍目录" },
                { kind: "teacher_key" as const, label: "拍重点" },
                { kind: "homework" as const, label: "拍习题" },
              ].map((btn) => (
                <button
                  key={btn.kind}
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setScanKind(btn.kind);
                    photoRef.current?.click();
                  }}
                  className="flex flex-col items-center gap-1 py-2.5 px-1 rounded-xl border border-slate-200 bg-slate-50 hover:border-indigo-300 hover:bg-indigo-50 text-xs font-semibold text-slate-700 cursor-pointer disabled:opacity-50"
                >
                  <Camera className="w-4 h-4 text-indigo-600" />
                  <span>{btn.label}</span>
                </button>
              ))}
            </div>

            {activeSyllabus?.style_notes && (
              <div className="rounded-xl bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-800">
                {activeSyllabus.style_notes}
              </div>
            )}
          </div>
        </aside>

        {/* 右栏：自由圈定考试范围交互式目录树 */}
        <section className="lg:col-span-8 rounded-2xl bg-white border border-slate-200/80 p-4 md:p-5 shadow-2xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-extrabold text-slate-900 text-base">
                {activeSyllabus?.book_title || "教材目录"}
              </h3>
              <div className="text-[11px] text-slate-500 mt-0.5">
                自由勾选或点击三态标签圈定考试范围：
                <span className="text-rose-600 font-bold ml-1">必考 {stats.mustCount} 节</span> ·{" "}
                <span className="text-amber-600 font-bold">了解 {stats.knowCount} 节</span> ·{" "}
                <span className="text-slate-400">不考 {stats.skipCount} 节</span>
              </div>
            </div>
            {busy && <Loader2 className="w-4 h-4 animate-spin text-indigo-600" />}
          </div>

          {/* 顶部考试范围快捷工具栏 */}
          <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 space-y-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => setAllStatus("all_must")}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white border border-slate-200 hover:border-indigo-400 text-xs font-semibold text-slate-700 cursor-pointer"
              >
                <CheckSquare className="w-3.5 h-3.5 text-rose-600" /> 全选必考
              </button>
              <button
                type="button"
                onClick={() => setAllStatus("all_skip")}
                className="px-2.5 py-1 rounded-lg bg-white border border-slate-200 hover:border-slate-400 text-xs font-semibold text-slate-600 cursor-pointer"
              >
                全部不考
              </button>
              <button
                type="button"
                onClick={() => setAllStatus("first_3")}
                className="px-2.5 py-1 rounded-lg bg-white border border-slate-200 hover:border-indigo-400 text-xs font-semibold text-slate-700 cursor-pointer"
              >
                仅选前 3 章（期中范围）
              </button>
              <button
                type="button"
                onClick={() => setAddingChapter((v) => !v)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold cursor-pointer ml-auto"
              >
                <Plus className="w-3.5 h-3.5" /> 新增章节
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={rangeInput}
                onChange={(e) => setRangeInput(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleApplyRangeExpr()}
                placeholder="输入考试范围速选，如：1-3 或 1, 2, 5.1-5.2"
                className="flex-1 min-w-52 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs"
              />
              <button
                type="button"
                onClick={handleApplyRangeExpr}
                className="px-3.5 py-1.5 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer"
              >
                圈定范围
              </button>
              {rangeTip && <span className="text-[11px] font-semibold text-indigo-600">{rangeTip}</span>}
            </div>

            {addingChapter && (
              <div className="flex gap-2 pt-1">
                <input
                  type="text"
                  value={newChapterName}
                  onChange={(e) => setNewChapterName(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && handleAddChapter()}
                  placeholder="新章节名称，如：第 8 章 空间解析几何"
                  className="flex-1 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs"
                />
                <button
                  type="button"
                  onClick={handleAddChapter}
                  className="px-3 py-1.5 rounded-xl bg-indigo-600 text-white text-xs font-semibold cursor-pointer"
                >
                  添加
                </button>
              </div>
            )}
          </div>

          {/* 章节与小节树 */}
          <div className="space-y-3.5">
            {chapters.map((ch, chIdx) => {
              const allMust = ch.sections.length > 0 && ch.sections.every((s) => s.status === "must");
              const someSelected = ch.sections.some((s) => s.status === "must");
              return (
                <div key={ch.name + chIdx} className="rounded-xl border border-slate-200/80 p-3 space-y-2 bg-slate-50/40">
                  {/* 章标题与章级批量操作 */}
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={allMust}
                        ref={(el) => {
                          if (el) el.indeterminate = !allMust && someSelected;
                        }}
                        onChange={() => setChapterStatus(chIdx, allMust ? "skip" : "must")}
                        className="w-4 h-4 accent-indigo-600 cursor-pointer"
                      />
                      <span className="text-xs font-extrabold text-slate-800">{ch.name}</span>
                    </label>
                    <div className="flex items-center gap-1.5 text-[11px]">
                      <button
                        type="button"
                        onClick={() => setChapterStatus(chIdx, "must")}
                        className="px-2 py-0.5 rounded-md bg-white border border-slate-200 hover:border-rose-300 text-slate-600 hover:text-rose-700 font-semibold cursor-pointer"
                      >
                        整章必考
                      </button>
                      <button
                        type="button"
                        onClick={() => setChapterStatus(chIdx, "skip")}
                        className="px-2 py-0.5 rounded-md bg-white border border-slate-200 hover:border-slate-400 text-slate-500 font-semibold cursor-pointer"
                      >
                        整章不考
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setAddingSecChIdx(addingSecChIdx === chIdx ? null : chIdx);
                          setNewSecTitle("");
                        }}
                        className="px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 font-semibold cursor-pointer"
                      >
                        ＋加小节
                      </button>
                      {chapters.length > 1 && (
                        <button
                          type="button"
                          onClick={() => handleDeleteChapter(chIdx)}
                          className="p-1 text-slate-300 hover:text-rose-600 cursor-pointer"
                          title="删除本章"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  {addingSecChIdx === chIdx && (
                    <div className="flex gap-2 pl-6">
                      <input
                        type="text"
                        value={newSecTitle}
                        onChange={(e) => setNewSecTitle(e.target.value)}
                        onKeyDown={(e) => e.key === "Enter" && handleAddSection(chIdx)}
                        placeholder="输入小节名称，如：1.7 无穷小的比较"
                        className="flex-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs"
                      />
                      <button
                        type="button"
                        onClick={() => handleAddSection(chIdx)}
                        className="px-3 py-1 rounded-lg bg-indigo-600 text-white text-xs font-semibold cursor-pointer"
                      >
                        确认
                      </button>
                    </div>
                  )}

                  {/* 小节列表：勾选框 + 可编辑标题 + 明确三态胶囊 [必考 | 了解 | 不考] */}
                  <div className="space-y-1.5">
                    {ch.sections.map((sec, secIdx) => {
                      const isEditing = editingSec?.chIdx === chIdx && editingSec?.secIdx === secIdx;
                      return (
                        <div
                          key={sec.title + secIdx}
                          className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl border border-slate-200/80 text-xs bg-white"
                        >
                          <div className="flex items-center gap-2 flex-1 min-w-44">
                            <input
                              type="checkbox"
                              checked={sec.status === "must"}
                              onChange={() =>
                                setSectionStatus(chIdx, secIdx, sec.status === "must" ? "skip" : "must")
                              }
                              className="w-3.5 h-3.5 accent-indigo-600 cursor-pointer shrink-0"
                            />
                            {isEditing ? (
                              <input
                                type="text"
                                autoFocus
                                value={editingSec.text}
                                onChange={(e) => setEditingSec({ ...editingSec, text: e.target.value })}
                                onBlur={handleSaveRenameSection}
                                onKeyDown={(e) => e.key === "Enter" && handleSaveRenameSection()}
                                className="flex-1 rounded-lg border border-indigo-400 px-2 py-0.5 text-xs"
                              />
                            ) : (
                              <span
                                className={
                                  sec.status === "skip"
                                    ? "line-through text-slate-400"
                                    : sec.status === "know"
                                    ? "text-amber-900"
                                    : "text-slate-900 font-medium"
                                }
                              >
                                {sec.title}
                              </span>
                            )}
                            <button
                              type="button"
                              onClick={() => setEditingSec({ chIdx, secIdx, text: sec.title })}
                              className="p-0.5 text-slate-300 hover:text-indigo-600 cursor-pointer"
                              title="重命名小节"
                            >
                              <Pencil className="w-3 h-3" />
                            </button>
                            {ch.sections.length > 1 && (
                              <button
                                type="button"
                                onClick={() => handleDeleteSection(chIdx, secIdx)}
                                className="p-0.5 text-slate-300 hover:text-rose-600 cursor-pointer"
                                title="删除小节"
                              >
                                <Trash2 className="w-3 h-3" />
                              </button>
                            )}
                          </div>

                          {/* 三态分段切换胶囊 */}
                          <div className="inline-flex rounded-lg bg-slate-100 p-0.5 gap-0.5 shrink-0">
                            {[
                              { val: "must" as const, label: "必考", activeCls: "bg-rose-600 text-white shadow-2xs" },
                              { val: "know" as const, label: "了解", activeCls: "bg-amber-500 text-white shadow-2xs" },
                              { val: "skip" as const, label: "不考", activeCls: "bg-slate-600 text-white shadow-2xs" },
                            ].map((opt) => (
                              <button
                                key={opt.val}
                                type="button"
                                onClick={() => setSectionStatus(chIdx, secIdx, opt.val)}
                                className={`px-2 py-0.5 rounded-md text-[11px] font-bold cursor-pointer transition ${
                                  sec.status === opt.val
                                    ? opt.activeCls
                                    : "text-slate-500 hover:text-slate-800"
                                }`}
                              >
                                {opt.label}
                              </button>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      </div>

      {/* 吸底出卷配置操作条 */}
      <div className="fixed bottom-16 md:bottom-0 left-0 md:left-64 right-0 z-20 bg-white/95 backdrop-blur-md border-t border-slate-200 px-4 py-2.5">
        <div className="max-w-5xl mx-auto flex flex-wrap items-center justify-between gap-2.5 text-xs font-bold text-slate-700">
          <div className="flex flex-wrap items-center gap-3">
            <span>
              已圈定 {stats.selectedChapterCount} 章 · 必考 {stats.mustCount} 节
              {includeKnow && stats.knowCount > 0 ? ` + 了解 ${stats.knowCount} 节` : ""}
            </span>
            <label className="inline-flex items-center gap-1.5 font-semibold text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={includeKnow}
                onChange={(e) => setIncludeKnow(e.target.checked)}
                className="w-3.5 h-3.5 accent-indigo-600 cursor-pointer"
              />
              抽考「了解」节
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={examMode}
              onChange={(e) => setExamMode(e.target.value as "exam" | "practice")}
              className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-semibold"
            >
              <option value="exam">模拟考（交卷出分）</option>
              <option value="practice">刷题（即做即判）</option>
            </select>
            <select
              value={timerMinutes}
              onChange={(e) => setTimerMinutes(Number(e.target.value))}
              className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-semibold"
            >
              <option value={45}>45 分钟</option>
              <option value={60}>60 分钟</option>
              <option value={90}>90 分钟</option>
              <option value={125}>125 分钟</option>
            </select>
            <button
              type="button"
              disabled={busy || launchableCount === 0}
              onClick={() => setCustomRecipeOpen(true)}
              className="inline-flex items-center gap-1 px-3 py-2 rounded-xl border border-slate-200 bg-white hover:border-indigo-400 text-slate-700 text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              <SlidersHorizontal className="w-3.5 h-3.5" /> 自定义题型出卷
            </button>
            <button
              type="button"
              disabled={busy || launchableCount === 0}
              onClick={() =>
                onLaunchExam({
                  timer_minutes: timerMinutes,
                  include_know: includeKnow,
                  exam_mode: examMode,
                  pass_score: 60,
                  export_word: true,
                })
              }
              className="inline-flex items-center gap-1 px-3 py-2 rounded-xl border border-emerald-200 bg-emerald-50 hover:bg-emerald-100 text-emerald-800 text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              <FileText className="w-3.5 h-3.5" /> 出卷并下 Word
            </button>
            <button
              type="button"
              disabled={busy || launchableCount === 0}
              onClick={() =>
                onLaunchExam({
                  timer_minutes: timerMinutes,
                  include_know: includeKnow,
                  exam_mode: examMode,
                  pass_score: 60,
                })
              }
              className="px-4 py-2 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              {busy ? "组卷中..." : "按选定范围出卷"}
            </button>
          </div>
        </div>
      </div>

      {/* 按选定范围自定义题型配方出卷弹窗 */}
      <RecipeEditorModal
        open={customRecipeOpen}
        sections={DEFAULT_SYLLABUS_SECTIONS}
        busy={busy}
        confirmLabel="按此配方出卷"
        onClose={() => setCustomRecipeOpen(false)}
        onApply={async (payload) => {
          setCustomRecipeOpen(false);
          await onLaunchExam({
            timer_minutes: timerMinutes,
            include_know: includeKnow,
            exam_mode: examMode,
            pass_score: 60,
            sections: payload.sections,
          });
        }}
      />
    </div>
  );
}
