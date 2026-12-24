import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Award,
  Camera,
  CheckSquare,
  FileDown,
  Flag,
  Loader2,
  Play,
  Plus,
  RotateCcw,
  Send,
  Sparkles,
  Trash2,
  Volume2,
} from "lucide-react";
import { api } from "../api";
import {
  ClozeAtomView,
  ExamReportModal,
  ListeningAudioPlayer,
  NewStudioToolModal,
  SafeVisualSvg,
} from "../components/StudioExamWidgets";
import {
  BlueprintJsonModal,
  DurationPickerPanel,
  RecipeEditorModal,
  StudioAdjustDrawer,
} from "../components/StudioModals";
import { StudioSyllabusView } from "../components/StudioSyllabusView";
import type {
  StudioBlueprintTemplate,
  StudioFeatures,
  StudioItem,
  StudioSection,
  StudioToolDetail,
  StudioToolSummary,
  StudioUsageStats,
  SyllabusChapter,
  TextbookSyllabus,
} from "../types";

interface Props {
  onDataChanged: () => void;
}

const ATOM_LABELS: Record<string, string> = {
  choice: "单选",
  multi_choice: "多选",
  judge: "判断",
  blank: "填空",
  listening: "听力",
  reading: "阅读",
  cloze: "选词填空",
  code: "代码",
  essay: "写作/大题",
  flashcard: "翻卡",
};

function formatMMSS(sec: number): string {
  const m = String(Math.floor(sec / 60)).padStart(2, "0");
  const s = String(sec % 60).padStart(2, "0");
  return `${m}:${s}`;
}

function readImageAsBase64(file: File): Promise<{ base64: string; mime: string }> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = String(reader.result || "");
      const idx = dataUrl.indexOf(",");
      if (idx === -1) reject(new Error("图片读取失败"));
      else resolve({ base64: dataUrl.slice(idx + 1), mime: file.type || "image/png" });
    };
    reader.onerror = () => reject(new Error("图片读取失败"));
    reader.readAsDataURL(file);
  });
}

/**
 * 判断一道题是否已经填写/作答（用于答题卡进度与交卷前未答提示）
 */
function isItemAnswered(item: StudioItem): boolean {
  if (!item.loaded) return false;
  const st = item.user_state || {};
  switch (item.atom_type) {
    case "choice":
    case "reading":
    case "listening":
      return st.selectedIdx !== undefined && st.selectedIdx !== null;
    case "multi_choice":
      return Array.isArray(st.selectedIndices) && st.selectedIndices.length > 0;
    case "judge":
      return st.judgePicked !== undefined && st.judgePicked !== null;
    case "blank": {
      const br = st.blankResult as { inputVal?: string } | undefined;
      const v = String(st.blankInput ?? br?.inputVal ?? "").trim();
      return v.length > 0;
    }
    case "cloze": {
      const ans = st.clozeAnswers as Record<string, string> | undefined;
      return Boolean(ans && Object.values(ans).some((v) => String(v).trim().length > 0));
    }
    case "code":
      return Boolean(st.codeResult) || String(st.codeText || "").trim().length > 0;
    case "essay": {
      const arr = st.essayTexts as string[] | undefined;
      return Boolean(st.photoGraded) || Boolean(arr && arr.some((t) => String(t).trim().length > 0));
    }
    case "flashcard":
      return Boolean(st.gradeStatus);
    default:
      return false;
  }
}

/**
 * 统计英文单词数或中文字符数，用于作文/翻译字数目标条
 */
function countTextLength(text: string, unit: "words" | "chars"): number {
  const cleaned = text.trim();
  if (!cleaned) return 0;
  if (unit === "words") {
    return cleaned.split(/\s+/).filter(Boolean).length;
  }
  return cleaned.replace(/\s+/g, "").length;
}

/**
 * 阶段 4 升级版：万能动态学习画布 2.0
 * 支持 10 种通用原子、全真模拟考模式（交卷判分/710分制/成绩单/错题联动）、
 * 以及完整教材目录树自由圈定考试范围。
 */
export function StudioPage({ onDataChanged }: Props) {
  const [subView, setSubView] = useState<"practice" | "syllabus">("practice");
  const [tools, setTools] = useState<StudioToolSummary[]>([]);
  const [templates, setTemplates] = useState<StudioBlueprintTemplate[]>([]);
  const [activeTool, setActiveTool] = useState<StudioToolDetail | null>(null);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  // Token 统计（真实数据库账单 + 本次本地 0 Token 操作数）
  const [usage, setUsage] = useState<StudioUsageStats>({ today_tokens: 0, total_tokens: 0, estimated_cost_yuan: 0 });
  const [localOps, setLocalOps] = useState(0);
  const [tokenPopOpen, setTokenPopOpen] = useState(false);

  // 弹窗与抽屉状态
  const [newModalOpen, setNewModalOpen] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [sheetFilter, setSheetFilter] = useState<"all" | "unanswered" | "flagged" | "wrong">("all");
  const [recipeOpen, setRecipeOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [jsonOpen, setJsonOpen] = useState(false);
  const [reportOpen, setReportOpen] = useState(false);
  const [confirmSubmitOpen, setConfirmSubmitOpen] = useState(false);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [exportFillAll, setExportFillAll] = useState(false);

  // 整卷共用计时器状态（换题绝不重置）
  const [timerRemaining, setTimerRemaining] = useState(0);
  const [timerRunning, setTimerRunning] = useState(false);
  const [durPanelOpen, setDurPanelOpen] = useState(false);

  // 局部交互状态
  const [blankInput, setBlankInput] = useState("");
  const [readingFontSize, setReadingFontSize] = useState<"sm" | "base" | "lg">("base");
  const [listeningPlaysMap, setListeningPlaysMap] = useState<Record<string, number>>({});
  const writes = useRef(new Map<number,Promise<void>>());
  const failedWrites = useRef(new Map<number,()=>Promise<void>>());
  const [unsaved,setUnsaved] = useState(0);
  const [toast, setToast] = useState<string | null>(null);
  const photoInputRef = useRef<HTMLInputElement | null>(null);
  const autoNextTimerRef = useRef<number | null>(null);
  const prefetchingRef = useRef<Set<string>>(new Set());

  // 教材目录树状态（支持多教材切换）
  const [syllabi, setSyllabi] = useState<TextbookSyllabus[]>([]);
  const [activeSyllabusId, setActiveSyllabusId] = useState<number | null>(null);
  const activeSyllabus = useMemo(
    () => syllabi.find((s) => s.id === activeSyllabusId) || syllabi[0] || null,
    [syllabi, activeSyllabusId]
  );

  const notify = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 2600);
  }, []);

  const triggerDownload = useCallback((url: string) => {
    const a = document.createElement("a");
    a.href = url;
    a.target = "_blank";
    a.rel = "noreferrer";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setLocalOps((n) => n + 1);
  }, []);

  const refreshUsage = useCallback(async () => {
    try {
      const u = await api.getStudioUsage();
      setUsage(u);
    } catch {
      // 离线保留旧值
    }
  }, []);

  const selectToolById = useCallback(async (toolId: number, resetClock = true) => {
    const detail = await api.getStudioTool(toolId);
    setActiveTool(detail);
    setCurrentIdx(0);
    setSheetOpen(false);
    setSheetFilter("all");
    setConfirmSubmitOpen(false);
    setBlankInput("");
    setListeningPlaysMap({});
    if (resetClock) {
      setTimerRunning(false);
      setDurPanelOpen(false);
      setTimerRemaining(Number(detail.features?.timerSeconds || 0));
    }
  }, []);

  const initLoad = useCallback(async () => {
    setLoading(true);
    try {
      const [toolRes, sylRes, tplRes] = await Promise.all([
        api.listStudioTools(),
        api.listSyllabi(),
        api.listStudioTemplates(),
      ]);
      setTools(toolRes.tools);
      setSyllabi(sylRes.syllabi);
      setTemplates(tplRes.templates);
      if (sylRes.syllabi.length > 0) {
        setActiveSyllabusId(sylRes.syllabi[0].id);
      }
      if (toolRes.tools.length > 0) {
        await selectToolById(toolRes.tools[0].id, true);
      }
      await refreshUsage();
    } finally {
      setLoading(false);
    }
  }, [refreshUsage, selectToolById]);

  useEffect(() => {
    initLoad();
  }, [initLoad]);

  const currentItem: StudioItem | null = activeTool?.items[currentIdx] || null;
  const features: StudioFeatures = activeTool?.features || {
    timerSeconds: 0,
    tts: false,
    hint: true,
    photoUpload: false,
    sympyVerified: false,
    examMode: "practice",
    passScore: 60,
    autoNext: false,
    strictListening: false,
    scoreScale: 0,
  };
  const examMode: "practice" | "exam" = features.examMode === "exam" ? "exam" : "practice";
  const examSubmitted = Boolean(activeTool?.exam_state?.submitted);
  // 刷题模式即时反馈；模拟考模式在交卷前隐藏答案与正误，交卷后全部解锁
  const revealFeedback = examMode === "practice" || examSubmitted;

  const answeredCount = useMemo(
    () => (activeTool ? activeTool.items.filter((it) => isItemAnswered(it)).length : 0),
    [activeTool]
  );

  // 提交整卷交卷判分
  const handleSubmitExam = useCallback(
    async (skipConfirm = false) => {
      if (!activeTool || busy) return;
      if (writes.current.size || failedWrites.current.size) {
        notify("请等作答保存成功后再交卷。");
        return;
      }
      const total = activeTool.items.length;
      if (!skipConfirm && answeredCount < total) {
        setConfirmSubmitOpen(true);
        return;
      }
      setConfirmSubmitOpen(false);
      setBusy(true);
      try {
        const totalSec = Number(activeTool.features?.timerSeconds || 0);
        const elapsed = totalSec > 0 ? Math.max(0, totalSec - timerRemaining) : 0;
        const res = await api.submitStudioExam(activeTool.id, elapsed, true);
        setActiveTool(res.tool);
        setTools((prev) => prev.map((t) => (t.id === res.tool.id ? res.tool : t)));
        setTimerRunning(false);
        setReportOpen(true);
        await refreshUsage();
        onDataChanged();
        notify("已完成阅卷，请查看成绩单");
      } catch (err) {
        notify(err instanceof Error ? err.message : "交卷失败");
      } finally {
        setBusy(false);
      }
    },
    [activeTool, answeredCount, busy, notify, onDataChanged, refreshUsage, timerRemaining]
  );

  // 整卷计时器：每秒倒数 1 秒，模考模式下归 0 自动交卷
  useEffect(() => {
    if (!timerRunning) return;
    const id = window.setInterval(() => {
      setTimerRemaining((prev) => {
        if (prev <= 1) {
          setTimerRunning(false);
          if (examMode === "exam" && !examSubmitted) {
            void handleSubmitExam(true);
          } else {
            notify("时间到，交卷吧");
          }
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [examMode, examSubmitted, handleSubmitExam, notify, timerRunning]);

  // 切换题目时同步本地填空输入
  useEffect(() => {
    const cur = activeTool?.items[currentIdx];
    const br = cur?.user_state?.blankResult as { inputVal?: string } | undefined;
    setBlankInput(String(cur?.user_state?.blankInput ?? br?.inputVal ?? ""));
  }, [currentIdx, activeTool]);

  // 清理自动跳题定时器
  useEffect(() => {
    return () => {
      if (autoNextTimerRef.current) window.clearTimeout(autoNextTimerRef.current);
    };
  }, []);

  // 静默预加载：切到距已加载批次末尾 2 题内时自动预加载下一批 10 题，防止做 100 题卡顿
  useEffect(() => {
    if (!activeTool) return;
    const nextBatchStart = (Math.floor(currentIdx / 10) + 1) * 10;
    if (nextBatchStart >= activeTool.items.length) return;
    const nearBoundary = currentIdx % 10 >= 8;
    const nextUnloaded = activeTool.items[nextBatchStart] && !activeTool.items[nextBatchStart].loaded;
    if (!nearBoundary || !nextUnloaded) return;

    const lockKey = `${activeTool.id}:${nextBatchStart}`;
    if (prefetchingRef.current.has(lockKey)) return;
    prefetchingRef.current.add(lockKey);

    api
      .loadStudioBatch(activeTool.id, nextBatchStart)
      .then((res) => {
        if (res.loaded_count > 0) {
          setActiveTool((prev) => (prev && prev.id === res.tool.id ? res.tool : prev));
        }
      })
      .catch(() => {
        prefetchingRef.current.delete(lockKey);
      });
  }, [activeTool, currentIdx]);

  // 更新单题交互状态并持久化到 D 盘 SQLite
  const patchItemState = useCallback(
    async (
      item: StudioItem,
      patch: Record<string, unknown>,
      activityKind: "" | "quiz" | "flashcard" = ""
    ) => {
      const nextState = { ...(item.user_state || {}), ...patch };
      setActiveTool((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((it) => (it.id === item.id ? { ...it, user_state: nextState } : it)),
            }
          : prev
      );
      setLocalOps((n) => n + 1);
      // Keep each item's writes in order and retry only the latest failed snapshot.
      const save = async () => {
        try {
          await api.saveStudioItemState(item.id, nextState, activityKind);
          failedWrites.current.delete(item.id);
          if (activityKind) onDataChanged();
        } catch {
          failedWrites.current.set(item.id,save);
        } finally {
          setUnsaved(failedWrites.current.size);
        }
      };
      const pending = (writes.current.get(item.id) || Promise.resolve()).then(save);
      writes.current.set(item.id,pending);
      await pending;
      if (writes.current.get(item.id)===pending) writes.current.delete(item.id);
    },
    [onDataChanged]
  );

  // 自动跳题封装（仅开启 autoNext 且未到最后一题时生效）
  const scheduleAutoNext = useCallback(() => {
    if (!features.autoNext || !activeTool) return;
    if (currentIdx >= activeTool.items.length - 1) return;
    if (autoNextTimerRef.current) window.clearTimeout(autoNextTimerRef.current);
    autoNextTimerRef.current = window.setTimeout(() => {
      setCurrentIdx((idx) => (activeTool && idx < activeTool.items.length - 1 ? idx + 1 : idx));
    }, 280);
  }, [activeTool, currentIdx, features.autoNext]);

  // 选中单选 / 阅读 / 听力选项
  const handleSelectChoiceOption = useCallback(
    (item: StudioItem, oIdx: number) => {
      const correctIdx = Number(item.content.correct_index ?? 0);
      const ok = oIdx === correctIdx;
      if (revealFeedback) {
        patchItemState(item, { selectedIdx: oIdx, gradeStatus: ok ? "correct" : "wrong" }, "quiz");
        notify(ok ? "本地判分 · 正确" : "回答有误");
      } else {
        patchItemState(item, { selectedIdx: oIdx }, "");
      }
      scheduleAutoNext();
    },
    [notify, patchItemState, revealFeedback, scheduleAutoNext]
  );

  // 选中判断选项
  const handleSelectJudge = useCallback(
    (item: StudioItem, val: boolean) => {
      const expected = Boolean(item.content.correct_judge);
      const ok = val === expected;
      if (revealFeedback) {
        patchItemState(item, { judgePicked: val, gradeStatus: ok ? "correct" : "wrong" }, "quiz");
        notify(ok ? "本地判分 · 正确" : "判断有误");
      } else {
        patchItemState(item, { judgePicked: val }, "");
      }
      scheduleAutoNext();
    },
    [notify, patchItemState, revealFeedback, scheduleAutoNext]
  );

  // 键盘快捷键（切题 ←/→、1-4/A-D 选答、S 标星存疑）
  useEffect(() => {
    if (subView !== "practice") return;
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) || target.isContentEditable)) {
        return;
      }
      if (newModalOpen || recipeOpen || drawerOpen || jsonOpen || reportOpen || confirmSubmitOpen) return;
      if (!activeTool) return;

      if (e.key === "ArrowLeft") {
        e.preventDefault();
        setCurrentIdx((idx) => (idx - 1 + activeTool.items.length) % activeTool.items.length);
        return;
      }
      if (e.key === "ArrowRight") {
        e.preventDefault();
        setCurrentIdx((idx) => (idx + 1) % activeTool.items.length);
        return;
      }
      if (!currentItem || !currentItem.loaded || currentItem.content.answer_status === "pending") return;

      if (e.key.toLowerCase() === "s" && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        patchItemState(currentItem, { flagged: !currentItem.user_state?.flagged });
        return;
      }

      if (["choice", "reading", "listening"].includes(currentItem.atom_type) && !e.ctrlKey && !e.metaKey) {
        const opts = (currentItem.content.options as string[]) || [];
        const keyMap: Record<string, number> = { "1": 0, "2": 1, "3": 2, "4": 3, a: 0, b: 1, c: 2, d: 3 };
        const picked = keyMap[e.key.toLowerCase()];
        if (picked !== undefined && picked < opts.length) {
          e.preventDefault();
          handleSelectChoiceOption(currentItem, picked);
        }
      } else if (currentItem.atom_type === "judge" && !e.ctrlKey && !e.metaKey) {
        const k = e.key.toLowerCase();
        if (k === "1" || k === "t") {
          e.preventDefault();
          handleSelectJudge(currentItem, true);
        } else if (k === "2" || k === "f") {
          e.preventDefault();
          handleSelectJudge(currentItem, false);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    activeTool,
    confirmSubmitOpen,
    currentItem,
    drawerOpen,
    handleSelectChoiceOption,
    handleSelectJudge,
    jsonOpen,
    newModalOpen,
    patchItemState,
    recipeOpen,
    reportOpen,
    subView,
  ]);

  // 辅助：创建/更新工具后统一激活
  const activateNewTool = async (created: StudioToolDetail, msg: string) => {
    setTools((prev) => [...prev, created]);
    setActiveTool(created);
    setCurrentIdx(0);
    setSheetOpen(false);
    setTimerRunning(false);
    setTimerRemaining(Number(created.features?.timerSeconds || 0));
    setNewModalOpen(false);
    await refreshUsage();
    notify(msg);
  };

  const handleApplyRecipe = async (payload: { sections?: StudioSection[]; quick_text?: string }) => {
    if (!activeTool || busy) return;
    setBusy(true);
    try {
      const updated = await api.updateStudioRecipe(activeTool.id, payload);
      setActiveTool(updated);
      setTools((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
      setCurrentIdx(0);
      setRecipeOpen(false);
      setTimerRunning(false);
      setTimerRemaining(Number(updated.features?.timerSeconds || 0));
      await refreshUsage();
      notify(`已重组 ${updated.items.length} 题`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "配方更新失败");
    } finally {
      setBusy(false);
    }
  };

  const handleSetTimerMinutes = async (mins: number) => {
    if (!activeTool) return;
    const secs = mins * 60;
    const updatedSummary = await api.updateStudioFeatures(activeTool.id, { timerSeconds: secs });
    setActiveTool((prev) =>
      prev ? { ...prev, features: updatedSummary.features, subtitle: updatedSummary.subtitle } : prev
    );
    setTools((prev) => prev.map((t) => (t.id === updatedSummary.id ? updatedSummary : t)));
    setTimerRunning(false);
    setTimerRemaining(secs);
    setDurPanelOpen(false);
    setLocalOps((n) => n + 1);
    notify(`时长已设为 ${mins} 分钟`);
  };

  const handleToggleFeature = async (key: keyof StudioFeatures, nextVal: unknown) => {
    if (!activeTool) return;
    const updatedSummary = await api.updateStudioFeatures(activeTool.id, { [key]: nextVal });
    setActiveTool((prev) =>
      prev ? { ...prev, features: updatedSummary.features, subtitle: updatedSummary.subtitle } : prev
    );
    setTools((prev) => prev.map((t) => (t.id === updatedSummary.id ? updatedSummary : t)));
    if (key === "timerSeconds") {
      setTimerRunning(false);
      setTimerRemaining(Number(nextVal || 0));
    }
    setLocalOps((n) => n + 1);
    notify("考场规则已更新");
  };

  const handleMutate = async (instruction: string) => {
    if (!activeTool) return;
    const updatedSummary = await api.mutateStudioFeatures(activeTool.id, instruction);
    setActiveTool((prev) =>
      prev ? { ...prev, features: updatedSummary.features, subtitle: updatedSummary.subtitle } : prev
    );
    setTools((prev) => prev.map((t) => (t.id === updatedSummary.id ? updatedSummary : t)));
    setTimerRunning(false);
    setTimerRemaining(Number(updatedSummary.features?.timerSeconds || 0));
    setLocalOps((n) => n + 1);
    notify("已调整界面");
  };

  const handleLoadBatch = async (startIndex: number) => {
    if (!activeTool || busy) return;
    setBusy(true);
    try {
      const res = await api.loadStudioBatch(activeTool.id, startIndex);
      setActiveTool(res.tool);
      await refreshUsage();
      notify(`已加载 ${res.loaded_count} 题`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "加载失败");
    } finally {
      setBusy(false);
    }
  };

  const handleResetExam = async () => {
    if (!activeTool || busy) return;
    setBusy(true);
    try {
      const res = await api.resetStudioTool(activeTool.id);
      setActiveTool(res.tool);
      setTools((prev) => prev.map((t) => (t.id === res.tool.id ? res.tool : t)));
      setCurrentIdx(0);
      setReportOpen(false);
      setSheetFilter("all");
      setListeningPlaysMap({});
      setTimerRunning(false);
      setTimerRemaining(Number(res.tool.features?.timerSeconds || 0));
      setLocalOps((n) => n + 1);
      notify("已清空答卷，可重新开始");
    } finally {
      setBusy(false);
    }
  };

  const handleGradePhotoFile = async (item: StudioItem, file: File) => {
    setBusy(true);
    try {
      const { base64, mime } = await readImageAsBase64(file);
      const res = await api.gradeStudioItemPhoto(item.id, base64, mime);
      setActiveTool((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((it) => (it.id === item.id ? { ...it, user_state: res.user_state } : it)),
            }
          : prev
      );
      await refreshUsage();
      notify("已完成步骤批改");
    } catch (err) {
      notify(err instanceof Error ? err.message : "识图批改失败");
    } finally {
      setBusy(false);
    }
  };

  const handleGradeTextEssay = async (item: StudioItem) => {
    if (busy) return;
    const arr = (item.user_state?.essayTexts as string[]) || [];
    const joined = arr.map((s) => String(s || "").trim()).filter(Boolean).join("\n\n");
    if (!joined) {
      notify("请先输入作答内容再请 AI 批改");
      return;
    }
    setBusy(true);
    try {
      const res = await api.gradeStudioItemText(item.id, joined);
      setActiveTool((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((it) => (it.id === item.id ? { ...it, user_state: res.user_state } : it)),
            }
          : prev
      );
      await refreshUsage();
      notify(`AI 阅卷完成：${res.result.score_text}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "AI 文本阅卷失败");
    } finally {
      setBusy(false);
    }
  };

  const handleSpeak = (text: string) => {
    if (!("speechSynthesis" in window)) {
      notify("当前浏览器不支持语音合成");
      return;
    }
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = /[a-zA-Z]/.test(text) ? "en-US" : "zh-CN";
    window.speechSynthesis.speak(u);
    setLocalOps((n) => n + 1);
  };

  // 同篇阅读或同组听力的兄弟小题列表（用于考场分屏快捷跳转）
  const groupSiblings = useMemo(() => {
    if (!activeTool || !currentItem?.loaded) return [];
    const gid = String(currentItem.content.group_id || "");
    if (!gid) return [currentItem];
    return activeTool.items.filter(
      (it) => it.loaded && it.atom_type === currentItem.atom_type && String(it.content.group_id || "") === gid
    );
  }, [activeTool, currentItem]);

  if (loading) {
    return <div className="py-16 text-center text-sm text-slate-400">正在加载万能学习画布...</div>;
  }

  // 阅读理解与选词填空自动切换到宽屏模式，呈现真实左右分屏考场体验
  const isWideAtom = Boolean(
    currentItem?.loaded && (currentItem.atom_type === "reading" || currentItem.atom_type === "cloze")
  );

  return (
    <div className="space-y-4">
      {/* 顶部模式切换 + 实时 Token 小胶囊 */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white border border-slate-200/80 rounded-2xl px-4 py-2.5 shadow-2xs">
        <div className="inline-flex bg-slate-100 p-1 rounded-xl gap-1">
          <button
            type="button"
            onClick={() => setSubView("practice")}
            className={`px-4 py-1.5 rounded-lg text-xs font-bold cursor-pointer transition ${
              subView === "practice" ? "bg-white text-indigo-600 shadow-xs" : "text-slate-500 hover:text-slate-800"
            }`}
          >
            模考 / 练习
          </button>
          <button
            type="button"
            onClick={() => setSubView("syllabus")}
            className={`px-4 py-1.5 rounded-lg text-xs font-bold cursor-pointer transition ${
              subView === "syllabus" ? "bg-white text-indigo-600 shadow-xs" : "text-slate-500 hover:text-slate-800"
            }`}
          >
            教材目录选范围
          </button>
        </div>

        <div className="flex items-center gap-2">
          <span className="hidden md:inline text-[11px] text-slate-400">
            快捷键：←/→ 切题 · 1-4/A-D 选答 · S 标星
          </span>
          <div className="relative">
            <button
              type="button"
              onClick={() => setTokenPopOpen((v) => !v)}
              className="px-3 py-1.5 rounded-full border border-slate-200 bg-white hover:border-indigo-400 text-xs font-bold text-slate-700 cursor-pointer"
            >
              Token {usage.total_tokens.toLocaleString()}
            </button>
            {tokenPopOpen && (
              <div className="absolute right-0 mt-2 w-56 bg-white border border-slate-200 rounded-xl shadow-lg p-3 text-xs space-y-1.5 z-30">
                <div className="flex justify-between text-slate-500">
                  <span>本地操作</span>
                  <strong className="text-emerald-600">{localOps} 次（0 token）</strong>
                </div>
                <div className="flex justify-between text-slate-500">
                  <span>今日 AI</span>
                  <strong className="text-slate-800">{usage.today_tokens.toLocaleString()} tokens</strong>
                </div>
                <div className="flex justify-between text-slate-500">
                  <span>累计约花</span>
                  <strong className="text-slate-800">¥{usage.estimated_cost_yuan.toFixed(4)}</strong>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {unsaved>0 && <div role="alert" data-unsaved-study="true" className="rounded-xl p-3 bg-amber-50 text-amber-900">
        {unsaved} 道题未保存。<button className="underline p-2" onClick={()=>{for(const save of failedWrites.current.values())void save()}}>重试保存</button>
      </div>}
      {toast && (
        <div className="px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold w-fit mx-auto shadow-md">
          {toast}
        </div>
      )}

      {subView === "syllabus" ? (
        <StudioSyllabusView
          syllabi={syllabi}
          activeSyllabus={activeSyllabus}
          busy={busy}
          onSelectSyllabus={(id) => setActiveSyllabusId(id)}
          onDeleteSyllabus={async (id) => {
            await api.deleteSyllabus(id);
            const nextList = syllabi.filter((s) => s.id !== id);
            setSyllabi(nextList);
            if (activeSyllabusId === id) {
              setActiveSyllabusId(nextList[0]?.id ?? null);
            }
            notify("已删除教材目录");
          }}
          onGenerateBook={async (bookTitle) => {
            setBusy(true);
            try {
              const res = await api.createSyllabusFromBook(bookTitle);
              setSyllabi((prev) => [res.syllabus, ...prev]);
              setActiveSyllabusId(res.syllabus.id);
              await refreshUsage();
              notify("已生成完整目录");
            } catch (err) {
              notify(err instanceof Error ? err.message : "建目录失败");
            } finally {
              setBusy(false);
            }
          }}
          onUploadSyllabusFile={async (bookTitle, file) => {
            setBusy(true);
            try {
              const res = await api.createSyllabusFromFile(bookTitle, file);
              setSyllabi((prev) => [res.syllabus, ...prev]);
              setActiveSyllabusId(res.syllabus.id);
              await refreshUsage();
              notify("已从文档导入目录");
            } catch (err) {
              notify(err instanceof Error ? err.message : "文档解析失败");
            } finally {
              setBusy(false);
            }
          }}
          onScanPhoto={async (scanKind, file) => {
            if (!activeSyllabus) return;
            setBusy(true);
            try {
              const { base64, mime } = await readImageAsBase64(file);
              const res = await api.scanSyllabusPhoto(activeSyllabus.id, scanKind, base64, mime);
              setSyllabi((prev) => prev.map((s) => (s.id === res.syllabus.id ? res.syllabus : s)));
              await refreshUsage();
              notify("教材目录已更新");
            } catch (err) {
              notify(err instanceof Error ? err.message : "识图失败");
            } finally {
              setBusy(false);
            }
          }}
          onUpdateChapters={async (chapters: SyllabusChapter[]) => {
            if (!activeSyllabus) return;
            setSyllabi((prev) => prev.map((s) => (s.id === activeSyllabus.id ? { ...s, chapters } : s)));
            setLocalOps((n) => n + 1);
            await api.updateSyllabus(activeSyllabus.id, { chapters });
          }}
          onLaunchExam={async (payload) => {
            if (!activeSyllabus) return;
            setBusy(true);
            try {
              const res = await api.generateExamFromSyllabus(activeSyllabus.id, payload);
              setTools((prev) => [...prev, res.tool]);
              setActiveTool(res.tool);
              setCurrentIdx(0);
              setTimerRunning(false);
              setTimerRemaining(Number(res.tool.features?.timerSeconds || payload.timer_minutes * 60));
              setSubView("practice");
              await refreshUsage();
              if (payload.export_word) {
                triggerDownload(api.getStudioDocxDownloadUrl(res.tool.id, "paper", false));
                notify("已生成模拟卷并开始下载 Word 试卷");
              } else {
                notify("已按选定范围生成模拟卷");
              }
            } catch (err) {
              notify(err instanceof Error ? err.message : "出卷失败");
            } finally {
              setBusy(false);
            }
          }}
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* 左侧栏：我的学习工具 */}
          <aside className="lg:col-span-3 rounded-2xl bg-white border border-slate-200/80 p-3.5 shadow-2xs space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-slate-900">我的模拟考 / 工具</span>
              <button
                type="button"
                onClick={() => setNewModalOpen(true)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" /> 新建
              </button>
            </div>

            <div className="flex lg:flex-col gap-1 overflow-x-auto pb-1">
              {tools.map((t) => {
                const active = activeTool?.id === t.id;
                return (
                  <div key={t.id} className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => {
                        if (activeTool?.id !== t.id) {
                          selectToolById(t.id, true);
                          setLocalOps((n) => n + 1);
                        }
                      }}
                      className={`flex-1 min-w-0 text-left px-3 py-2 rounded-xl text-xs font-semibold truncate cursor-pointer transition flex items-center justify-between gap-1 ${
                        active
                          ? "bg-indigo-50 text-indigo-700"
                          : "text-slate-600 hover:bg-slate-100"
                      }`}
                    >
                      <span className="truncate">{t.nav_label || t.title}</span>
                      {t.exam_state?.submitted && (
                        <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-700 shrink-0">
                          {t.exam_state.full_score ? t.exam_state.scaled_score+"分":"待核对"}
                        </span>
                      )}
                    </button>
                    {!t.is_preset && (
                      <button
                        type="button"
                        onClick={async () => {
                          await api.deleteStudioTool(t.id);
                          const nextList = tools.filter((x) => x.id !== t.id);
                          setTools(nextList);
                          if (activeTool?.id === t.id && nextList.length > 0) {
                            await selectToolById(nextList[0].id, true);
                          }
                        }}
                        className="p-1.5 text-slate-300 hover:text-rose-600 cursor-pointer"
                        title="删除"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </aside>

          {/* 中间主区：考场 / 练习画布 */}
          <section className="lg:col-span-9 flex justify-center">
            {activeTool && (
              <article
                className={`w-full ${
                  isWideAtom ? "max-w-5xl" : "max-w-3xl"
                } rounded-2xl bg-white border border-slate-200/80 p-5 md:p-6 shadow-2xs space-y-4 transition-all`}
              >
                {/* 1. 卡头 */}
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 flex-wrap">
                      <h1 className="text-base md:text-lg font-extrabold text-slate-900">{activeTool.title}</h1>
                      <button
                        type="button"
                        onClick={() => setSheetOpen((v) => !v)}
                        className="px-2.5 py-0.5 rounded-full bg-indigo-50 border border-indigo-200 text-indigo-700 text-xs font-bold cursor-pointer"
                      >
                        {currentIdx + 1} / {activeTool.items.length} ▾
                      </button>
                      <button
                        type="button"
                        onClick={() => handleToggleFeature("examMode", examMode === "exam" ? "practice" : "exam")}
                        className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border cursor-pointer ${
                          examMode === "exam"
                            ? "bg-amber-50 border-amber-200 text-amber-800"
                            : "bg-emerald-50 border-emerald-200 text-emerald-800"
                        }`}
                        title="点击切换模拟考与刷题模式"
                      >
                        {examMode === "exam" ? "📝 模拟考模式" : "⚡ 刷题模式"}
                      </button>
                    </div>
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {examMode === "exam" && !examSubmitted && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleSubmitExam(false)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-bold cursor-pointer disabled:opacity-50"
                        >
                          <Send className="w-3.5 h-3.5" /> 交卷阅卷
                        </button>
                      )}
                      {examSubmitted && (
                        <>
                          <button
                            type="button"
                            onClick={() => setReportOpen(true)}
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-emerald-600 text-white hover:bg-emerald-700 text-xs font-bold cursor-pointer"
                          >
                            <Award className="w-3.5 h-3.5" /> 成绩单 ({activeTool.exam_state?.full_score ? activeTool.exam_state?.scaled_score+"分":"待核对"})
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={handleResetExam}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-700 hover:border-indigo-400 cursor-pointer"
                          >
                            <RotateCcw className="w-3.5 h-3.5" /> 重考
                          </button>
                        </>
                      )}
                      <div className="relative">
                        <button
                          type="button"
                          onClick={() => setExportMenuOpen((v) => !v)}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-700 hover:border-indigo-400 cursor-pointer"
                        >
                          <FileDown className="w-3.5 h-3.5 text-indigo-600" /> 导出 ▾
                        </button>
                        {exportMenuOpen && (
                          <div className="absolute right-0 mt-1.5 w-60 bg-white border border-slate-200 rounded-xl shadow-xl p-2 space-y-1 z-30 text-xs">
                            <label className="flex items-center gap-1.5 px-2 py-1 text-[11px] text-slate-600 border-b border-slate-100 pb-1.5 cursor-pointer">
                              <input
                                type="checkbox"
                                checked={exportFillAll}
                                onChange={(e) => setExportFillAll(e.target.checked)}
                                className="w-3.5 h-3.5 accent-indigo-600 cursor-pointer"
                              />
                              导出前自动补齐未加载题（至多20题）
                            </label>
                            {[
                              { label: "📄 学生打印考卷 (.docx)", variant: "paper" as const },
                              { label: "✅ 标准答案与解析 (.docx)", variant: "answers" as const },
                              { label: "📚 试卷 + 答案合订版 (.docx)", variant: "combined" as const },
                            ].map((opt) => (
                              <button
                                key={opt.variant}
                                type="button"
                                onClick={() => {
                                  setExportMenuOpen(false);
                                  triggerDownload(
                                    api.getStudioDocxDownloadUrl(activeTool.id, opt.variant, exportFillAll)
                                  );
                                  notify("正在生成并下载 Word 文档...");
                                }}
                                className="w-full text-left px-2.5 py-1.5 rounded-lg hover:bg-indigo-50 text-slate-700 font-semibold cursor-pointer"
                              >
                                {opt.label}
                              </button>
                            ))}
                            <button
                              type="button"
                              onClick={() => {
                                setExportMenuOpen(false);
                                triggerDownload(api.getStudioPackDownloadUrl(activeTool.id));
                                notify("正在导出离线题库包 (.spexam.json)");
                              }}
                              className="w-full text-left px-2.5 py-1.5 rounded-lg hover:bg-emerald-50 text-emerald-700 font-semibold cursor-pointer border-t border-slate-100 pt-1.5"
                            >
                              📦 导出离线题库包 (.json)
                            </button>
                          </div>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => setRecipeOpen(true)}
                        className="px-2.5 py-1.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-700 hover:border-indigo-400 cursor-pointer"
                      >
                        📋 题量
                      </button>
                      <button
                        type="button"
                        onClick={() => setDrawerOpen(true)}
                        className="px-2.5 py-1.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-700 hover:border-indigo-400 cursor-pointer"
                      >
                        ⚙ 调整
                      </button>
                      <button
                        type="button"
                        onClick={() => setJsonOpen(true)}
                        className="px-2.5 py-1.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-700 hover:border-indigo-400 cursor-pointer"
                      >
                        {"{ }"}
                      </button>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
                    <span>{activeTool.subtitle}</span>
                    <span>
                      已答 {answeredCount} / {activeTool.items.length} 题
                    </span>
                  </div>

                  {/* 交卷未作答二次确认提示条 */}
                  {confirmSubmitOpen && (
                    <div className="rounded-xl bg-amber-50 border border-amber-300 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="font-semibold text-amber-900">
                        还有 {activeTool.items.length - answeredCount} 道题未作答，确定现在交卷阅卷吗？
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => setConfirmSubmitOpen(false)}
                          className="px-3 py-1 rounded-lg bg-white border border-amber-200 text-slate-700 font-semibold cursor-pointer"
                        >
                          继续做题
                        </button>
                        <button
                          type="button"
                          onClick={() => handleSubmitExam(true)}
                          className="px-3 py-1 rounded-lg bg-indigo-600 text-white font-semibold cursor-pointer"
                        >
                          确认交卷
                        </button>
                      </div>
                    </div>
                  )}

                  <div className="w-full h-1 bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-indigo-600 rounded-full transition-all"
                      style={{ width: `${((currentIdx + 1) / Math.max(1, activeTool.items.length)) * 100}%` }}
                    />
                  </div>

                  {/* 可折叠答题卡（支持按全部/未答/标星/错题过滤） */}
                  {sheetOpen && (
                    <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 space-y-2.5 max-h-64 overflow-y-auto">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="inline-flex gap-1 bg-white p-0.5 rounded-lg border border-slate-200">
                          {[
                            { id: "all" as const, label: "全部" },
                            { id: "unanswered" as const, label: "未答" },
                            { id: "flagged" as const, label: "标星" },
                            { id: "wrong" as const, label: "错题" },
                          ].map((f) => (
                            <button
                              key={f.id}
                              type="button"
                              onClick={() => setSheetFilter(f.id)}
                              className={`px-2.5 py-0.5 rounded-md text-[11px] font-bold cursor-pointer ${
                                sheetFilter === f.id ? "bg-indigo-600 text-white" : "text-slate-500"
                              }`}
                            >
                              {f.label}
                            </button>
                          ))}
                        </div>
                        <span className="text-[11px] text-slate-400">橙点=标星存疑 · 虚线=待加载</span>
                      </div>

                      {activeTool.sections.map((sec) => {
                        const secItems = activeTool.items.filter((i) => {
                          if (i.section_id !== sec.id) return false;
                          if (sheetFilter === "unanswered") return !isItemAnswered(i);
                          if (sheetFilter === "flagged") return Boolean(i.user_state?.flagged);
                          if (sheetFilter === "wrong") return i.user_state?.gradeStatus === "wrong";
                          return true;
                        });
                        if (secItems.length === 0) return null;
                        return (
                          <div key={sec.id} className="space-y-1">
                            <div className="text-[11px] font-bold text-slate-500">
                              {sec.name}（{ATOM_LABELS[sec.atomType] || sec.atomType} · {sec.count} 题）
                            </div>
                            <div className="flex flex-wrap gap-1.5">
                              {secItems.map((it) => {
                                const gs = String(it.user_state?.gradeStatus || "");
                                const answered = isItemAnswered(it);
                                const flagged = Boolean(it.user_state?.flagged);
                                const isCur = it.global_index === currentIdx;
                                let cls = "bg-white border-slate-200 text-slate-600";
                                if (isCur) cls = "bg-indigo-600 border-indigo-600 text-white";
                                else if (revealFeedback && gs === "correct")
                                  cls = "bg-emerald-50 border-emerald-300 text-emerald-700";
                                else if (revealFeedback && gs === "wrong")
                                  cls = "bg-rose-50 border-rose-300 text-rose-700";
                                else if (answered) cls = "bg-indigo-50 border-indigo-200 text-indigo-700";
                                else if (!it.loaded) cls = "bg-slate-50 border-dashed border-slate-300 text-slate-400";
                                return (
                                  <button
                                    key={it.id}
                                    type="button"
                                    onClick={() => {
                                      setCurrentIdx(it.global_index);
                                      setLocalOps((n) => n + 1);
                                    }}
                                    className={`relative w-7 h-7 rounded-lg border text-[11px] font-bold cursor-pointer ${cls}`}
                                  >
                                    {it.global_index + 1}
                                    {flagged && (
                                      <span className="absolute -top-1 -right-1 w-2 h-2 rounded-full bg-amber-500" />
                                    )}
                                  </button>
                                );
                              })}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                {/* 2. 整卷共用计时条 */}
                {(features.timerSeconds || 0) > 0 && (
                  <div className="rounded-xl bg-slate-50 border border-slate-200 px-3.5 py-2.5 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-baseline gap-2">
                        <span
                          className={`text-2xl font-extrabold font-mono tabular-nums ${
                            timerRemaining <= 0 ? "text-rose-600" : "text-indigo-600"
                          }`}
                        >
                          {formatMMSS(timerRemaining)}
                        </span>
                        {timerRemaining <= 0 && (
                          <span className="text-xs font-bold px-2 py-0.5 rounded-full bg-rose-100 text-rose-700">
                            时间到
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            if (!timerRunning && timerRemaining <= 0) {
                              setTimerRemaining(Number(features.timerSeconds || 600));
                            }
                            setTimerRunning((v) => !v);
                            setLocalOps((n) => n + 1);
                          }}
                          className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer"
                        >
                          {timerRunning ? "暂停" : "开始计时"}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setTimerRunning(false);
                            setTimerRemaining(Number(features.timerSeconds || 600));
                            setLocalOps((n) => n + 1);
                          }}
                          className="px-3 py-1.5 rounded-lg bg-slate-200/70 text-slate-700 hover:bg-slate-200 text-xs font-semibold cursor-pointer"
                        >
                          重置
                        </button>
                        <button
                          type="button"
                          onClick={() => setDurPanelOpen((v) => !v)}
                          className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-slate-700 hover:border-indigo-400 text-xs font-semibold cursor-pointer"
                        >
                          ⏱ 时长
                        </button>
                      </div>
                    </div>
                    {durPanelOpen && (
                      <DurationPickerPanel
                        currentMinutes={Math.max(1, Math.round(features.timerSeconds / 60))}
                        onSelectMinutes={handleSetTimerMinutes}
                      />
                    )}
                  </div>
                )}

                {/* 3~5. 当前题目动态渲染区 */}
                {currentItem && (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-700 text-xs font-bold">
                        {currentItem.section_name} · {ATOM_LABELS[currentItem.atom_type] || currentItem.atom_type} ·{" "}
                        {currentItem.points} 分
                      </span>
                      {currentItem.loaded && (
                        <button
                          type="button"
                          onClick={() =>
                            patchItemState(currentItem, { flagged: !currentItem.user_state?.flagged })
                          }
                          className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-xs font-semibold cursor-pointer ${
                            currentItem.user_state?.flagged
                              ? "bg-amber-50 border-amber-300 text-amber-800"
                              : "bg-white border-slate-200 text-slate-500 hover:text-amber-700"
                          }`}
                        >
                          <Flag className="w-3.5 h-3.5" />
                          {currentItem.user_state?.flagged ? "已标星存疑" : "标星存疑"}
                        </button>
                      )}
                    </div>

                    {!currentItem.loaded ? (
                      <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-7 text-center space-y-3">
                        <div className="text-xs text-slate-500">
                          第 {Math.floor(currentIdx / 10) * 10 + 1}–
                          {Math.min(activeTool.items.length, Math.floor(currentIdx / 10) * 10 + 10)} 题尚未加载
                        </div>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleLoadBatch(currentIdx)}
                          className="px-4 py-2 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer disabled:opacity-50"
                        >
                          {busy ? "加载中..." : "加载本批 10 题"}
                        </button>
                      </div>
                    ) : currentItem.content.answer_status === "pending" ? (
                      <div className="space-y-3">
                        <div className="rounded-xl bg-amber-50 text-amber-900 p-3">待核对 · {String(currentItem.content.review_reason || "答案无效")}，仅供自测，不判分。</div>
                        <p className="text-lg whitespace-pre-wrap">{String(currentItem.content.prompt || "")}</p>
                        {(currentItem.content.options as string[] || []).map((opt, i) => <p key={i}>{String.fromCharCode(65+i)}. {opt}</p>)}
                        <textarea className="w-full p-3 border rounded-xl" placeholder="写下自己的答案"
                          value={String(currentItem.user_state?.selfTest || "")} onChange={e=>patchItemState(currentItem,{selfTest:e.target.value})} />
                      </div>
                    ) : currentItem.atom_type === "cloze" ? (
                      /* === 原子：选词填空（左右宽屏分屏） === */
                      <ClozeAtomView
                        item={currentItem}
                        examMode={examMode}
                        examSubmitted={examSubmitted}
                        onPatchAnswers={(nextAns) => patchItemState(currentItem, { clozeAnswers: nextAns })}
                        onCheckPractice={(nextAns, allOk) => {
                          patchItemState(
                            currentItem,
                            {
                              clozeAnswers: nextAns,
                              clozeChecked: true,
                              gradeStatus: allOk ? "correct" : "wrong",
                            },
                            "quiz"
                          );
                          notify(allOk ? "全部填对！" : "存在错空，请对照解析");
                        }}
                      />
                    ) : currentItem.atom_type === "reading" ? (
                      /* === 原子：阅读理解（真考场左右分屏联动） === */
                      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
                        <div className="lg:col-span-7 rounded-xl bg-slate-50 border border-slate-200 p-4 space-y-2.5 max-h-[27rem] overflow-y-auto">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-extrabold text-slate-800">
                              {String(currentItem.content.passage_title || currentItem.section_name)}
                            </span>
                            <div className="inline-flex gap-1">
                              {(["sm", "base", "lg"] as const).map((sz) => (
                                <button
                                  key={sz}
                                  type="button"
                                  onClick={() => setReadingFontSize(sz)}
                                  className={`px-2 py-0.5 rounded text-[11px] font-bold cursor-pointer ${
                                    readingFontSize === sz
                                      ? "bg-indigo-600 text-white"
                                      : "bg-white border border-slate-200 text-slate-600"
                                  }`}
                                >
                                  {sz === "sm" ? "A-" : sz === "base" ? "A" : "A+"}
                                </button>
                              ))}
                            </div>
                          </div>
                          <div
                            className={`text-slate-800 whitespace-pre-wrap leading-relaxed ${
                              readingFontSize === "sm"
                                ? "text-xs"
                                : readingFontSize === "lg"
                                ? "text-base"
                                : "text-sm"
                            }`}
                          >
                            {String(currentItem.content.passage || "")}
                          </div>
                        </div>

                        <div className="lg:col-span-5 space-y-3">
                          {groupSiblings.length > 1 && (
                            <div className="flex flex-wrap gap-1.5">
                              {groupSiblings.map((sib) => (
                                <button
                                  key={sib.id}
                                  type="button"
                                  onClick={() => setCurrentIdx(sib.global_index)}
                                  className={`px-2.5 py-1 rounded-lg border text-xs font-bold cursor-pointer ${
                                    sib.global_index === currentIdx
                                      ? "bg-indigo-600 border-indigo-600 text-white"
                                      : isItemAnswered(sib)
                                      ? "bg-indigo-50 border-indigo-200 text-indigo-700"
                                      : "bg-white border-slate-200 text-slate-600"
                                  }`}
                                >
                                  第 {sib.global_index + 1} 题
                                </button>
                              ))}
                            </div>
                          )}

                          <div className="text-sm md:text-base font-bold text-slate-900 whitespace-pre-wrap">
                            {String(currentItem.content.prompt || "")}
                          </div>

                          <div className="space-y-2">
                            {((currentItem.content.options as string[]) || []).map((opt, oIdx) => {
                              const picked = currentItem.user_state?.selectedIdx as number | undefined;
                              const correctIdx = Number(currentItem.content.correct_index ?? 0);
                              let cls = "bg-white border-slate-200 hover:border-indigo-400 hover:bg-indigo-50/40";
                              if (picked !== undefined && picked !== null) {
                                if (revealFeedback) {
                                  if (oIdx === correctIdx)
                                    cls = "bg-emerald-50 border-emerald-400 text-emerald-900 font-bold";
                                  else if (oIdx === picked) cls = "bg-rose-50 border-rose-400 text-rose-900";
                                } else if (oIdx === picked) {
                                  cls = "bg-indigo-50 border-indigo-500 text-indigo-900 font-bold";
                                }
                              }
                              return (
                                <button
                                  key={oIdx}
                                  type="button"
                                  onClick={() => handleSelectChoiceOption(currentItem, oIdx)}
                                  className={`w-full text-left px-3.5 py-2.5 rounded-xl border text-xs md:text-sm cursor-pointer transition ${cls}`}
                                >
                                  {opt}
                                </button>
                              );
                            })}
                          </div>

                          {revealFeedback &&
                            currentItem.user_state?.selectedIdx !== undefined &&
                            currentItem.user_state?.selectedIdx !== null && (
                              <div
                                className={`rounded-xl p-3 text-xs border ${
                                  currentItem.user_state.gradeStatus === "correct"
                                    ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                                    : "bg-rose-50 border-rose-200 text-rose-900"
                                }`}
                              >
                                <div className="font-bold">
                                  {currentItem.user_state.gradeStatus === "correct" ? "✅ 回答正确" : "❌ 回答有误"}
                                </div>
                                <div className="mt-1">{String(currentItem.content.answer || "")}</div>
                              </div>
                            )}
                        </div>
                      </div>
                    ) : (
                      /* === 其余 8 种标准原子渲染 === */
                      <>
                        {/* 听力播放器（支持多小题共用 group_id 限播计数） */}
                        {currentItem.atom_type === "listening" && (
                          <div className="space-y-2">
                            {groupSiblings.length > 1 && (
                              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                                <span className="text-slate-500 font-semibold">本段音频小题：</span>
                                {groupSiblings.map((sib) => (
                                  <button
                                    key={sib.id}
                                    type="button"
                                    onClick={() => setCurrentIdx(sib.global_index)}
                                    className={`px-2.5 py-0.5 rounded-lg border font-bold cursor-pointer ${
                                      sib.global_index === currentIdx
                                        ? "bg-indigo-600 border-indigo-600 text-white"
                                        : isItemAnswered(sib)
                                        ? "bg-indigo-50 border-indigo-200 text-indigo-700"
                                        : "bg-white border-slate-200 text-slate-600"
                                    }`}
                                  >
                                    第 {sib.global_index + 1} 题
                                  </button>
                                ))}
                              </div>
                            )}
                            <ListeningAudioPlayer
                              groupId={String(currentItem.content.group_id || currentItem.id)}
                              audioTitle={String(currentItem.content.audio_title || currentItem.section_name)}
                              audioScript={String(currentItem.content.audio_script || "")}
                              maxPlays={Number(currentItem.content.max_plays || 1)}
                              strictListening={Boolean(features.strictListening)}
                              examSubmitted={examSubmitted}
                              playsUsed={
                                listeningPlaysMap[String(currentItem.content.group_id || currentItem.id)] || 0
                              }
                              onPlayRecorded={() => {
                                const gid = String(currentItem.content.group_id || currentItem.id);
                                setListeningPlaysMap((prev) => ({ ...prev, [gid]: (prev[gid] || 0) + 1 }));
                                setLocalOps((n) => n + 1);
                              }}
                            />
                          </div>
                        )}

                        {/* 交通标志 / 安全内联 SVG 图示 */}
                        <SafeVisualSvg
                          signCode={currentItem.content.sign_code as string | undefined}
                          visualSvg={currentItem.content.visual_svg as string | undefined}
                          caption={currentItem.content.visual_caption as string | undefined}
                        />

                        <div className="flex items-start justify-between gap-3">
                          <div className="text-base font-bold text-slate-900 whitespace-pre-wrap flex-1">
                            {String(currentItem.content.prompt || "")}
                          </div>
                          {features.tts && currentItem.atom_type !== "listening" && (
                            <button
                              type="button"
                              onClick={() =>
                                handleSpeak(
                                  String(currentItem.content.tts_text || currentItem.content.prompt || "")
                                )
                              }
                              className="p-2 rounded-xl border border-slate-200 text-indigo-600 hover:bg-indigo-50 cursor-pointer shrink-0"
                              title="朗读"
                            >
                              <Volume2 className="w-4 h-4" />
                            </button>
                          )}
                        </div>

                        {Boolean(currentItem.content.math) && (
                          <div className="rounded-xl bg-slate-100 px-3.5 py-2.5 font-serif text-sm text-slate-800">
                            {String(currentItem.content.math)}
                          </div>
                        )}

                        {/* 提示仅在刷题模式或已交卷后显示（或者 features.hint 开启时） */}
                        {features.hint && revealFeedback && (
                          <div className="space-y-1.5">
                            <button
                              type="button"
                              onClick={() =>
                                patchItemState(currentItem, {
                                  hintExpanded: !currentItem.user_state?.hintExpanded,
                                })
                              }
                              className="text-xs font-bold text-amber-600 hover:underline cursor-pointer"
                            >
                              {currentItem.user_state?.hintExpanded ? "💡 收起提示" : "💡 提示"}
                            </button>
                            {Boolean(currentItem.user_state?.hintExpanded) && (
                              <div className="rounded-xl bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-900">
                                {String(currentItem.content.hint || "先抓题干核心条件再作答。")}
                              </div>
                            )}
                          </div>
                        )}

                        {/* choice & listening */}
                        {(currentItem.atom_type === "choice" || currentItem.atom_type === "listening") && (
                          <div className="space-y-2">
                            {((currentItem.content.options as string[]) || []).map((opt, oIdx) => {
                              const picked = currentItem.user_state?.selectedIdx as number | undefined;
                              const correctIdx = Number(currentItem.content.correct_index ?? 0);
                              let cls = "bg-white border-slate-200 hover:border-indigo-400 hover:bg-indigo-50/40";
                              if (picked !== undefined && picked !== null) {
                                if (revealFeedback) {
                                  if (oIdx === correctIdx)
                                    cls = "bg-emerald-50 border-emerald-400 text-emerald-900 font-bold";
                                  else if (oIdx === picked) cls = "bg-rose-50 border-rose-400 text-rose-900";
                                } else if (oIdx === picked) {
                                  cls = "bg-indigo-50 border-indigo-500 text-indigo-900 font-bold";
                                }
                              }
                              return (
                                <button
                                  key={oIdx}
                                  type="button"
                                  onClick={() => handleSelectChoiceOption(currentItem, oIdx)}
                                  className={`w-full text-left px-3.5 py-2.5 rounded-xl border text-xs md:text-sm cursor-pointer transition ${cls}`}
                                >
                                  {opt}
                                </button>
                              );
                            })}
                            {revealFeedback &&
                              currentItem.user_state?.selectedIdx !== undefined &&
                              currentItem.user_state?.selectedIdx !== null && (
                                <div
                                  className={`rounded-xl p-3 text-xs border ${
                                    currentItem.user_state.gradeStatus === "correct"
                                      ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                                      : "bg-rose-50 border-rose-200 text-rose-900"
                                  }`}
                                >
                                  <div className="font-bold">
                                    {currentItem.user_state.gradeStatus === "correct" ? "✅ 回答正确" : "❌ 回答有误"}
                                  </div>
                                  <div className="mt-1">{String(currentItem.content.answer || "")}</div>
                                </div>
                              )}
                          </div>
                        )}

                        {/* multi_choice */}
                        {currentItem.atom_type === "multi_choice" && (
                          <div className="space-y-2">
                            {((currentItem.content.options as string[]) || []).map((opt, oIdx) => {
                              const pickedArr = (currentItem.user_state?.selectedIndices as number[]) || [];
                              const expectedArr = (currentItem.content.correct_indices as number[]) || [];
                              const checked =
                                Boolean(currentItem.user_state?.multiChecked) ||
                                (examMode === "exam" && examSubmitted);
                              const isPicked = pickedArr.includes(oIdx);
                              const isExpected = expectedArr.includes(oIdx);
                              let cls = "bg-white border-slate-200 hover:border-indigo-400";
                              if (checked && revealFeedback) {
                                if (isExpected) cls = "bg-emerald-50 border-emerald-400 text-emerald-900 font-bold";
                                else if (isPicked) cls = "bg-rose-50 border-rose-400 text-rose-900";
                              } else if (isPicked) {
                                cls = "bg-indigo-50 border-indigo-500 text-indigo-900 font-bold";
                              }
                              return (
                                <button
                                  key={oIdx}
                                  type="button"
                                  onClick={() => {
                                    const next = isPicked
                                      ? pickedArr.filter((x) => x !== oIdx)
                                      : [...pickedArr, oIdx].sort((a, b) => a - b);
                                    patchItemState(currentItem, { selectedIndices: next, multiChecked: false });
                                  }}
                                  className={`w-full text-left px-3.5 py-2.5 rounded-xl border text-xs md:text-sm cursor-pointer transition flex items-center gap-2 ${cls}`}
                                >
                                  <CheckSquare
                                    className={`w-4 h-4 shrink-0 ${isPicked ? "text-indigo-600" : "text-slate-300"}`}
                                  />
                                  <span>{opt}</span>
                                </button>
                              );
                            })}
                            {examMode === "practice" && (
                              <button
                                type="button"
                                onClick={() => {
                                  const pickedArr = [...((currentItem.user_state?.selectedIndices as number[]) || [])].sort(
                                    (a, b) => a - b
                                  );
                                  const expectedArr = [...((currentItem.content.correct_indices as number[]) || [])].sort(
                                    (a, b) => a - b
                                  );
                                  const ok =
                                    pickedArr.length === expectedArr.length &&
                                    pickedArr.every((v, i) => v === expectedArr[i]);
                                  patchItemState(
                                    currentItem,
                                    { multiChecked: true, gradeStatus: ok ? "correct" : "wrong" },
                                    "quiz"
                                  );
                                  notify(ok ? "多选正确！" : "多选有误或漏选");
                                }}
                                className="px-4 py-1.5 rounded-xl bg-indigo-600 text-white text-xs font-semibold cursor-pointer"
                              >
                                确认多选答案
                              </button>
                            )}
                            {revealFeedback &&
                              (Boolean(currentItem.user_state?.multiChecked) || examSubmitted) && (
                                <div
                                  className={`rounded-xl p-3 text-xs border ${
                                    currentItem.user_state.gradeStatus === "correct"
                                      ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                                      : "bg-rose-50 border-rose-200 text-rose-900"
                                  }`}
                                >
                                  <div className="font-bold">
                                    {currentItem.user_state.gradeStatus === "correct"
                                      ? "✅ 多选正确"
                                      : `❌ 正解：${((currentItem.content.correct_indices as number[]) || [])
                                          .map((i) => String.fromCharCode(65 + i))
                                          .join("、")}`}
                                  </div>
                                  <div className="mt-1">{String(currentItem.content.answer || "")}</div>
                                </div>
                              )}
                          </div>
                        )}

                        {/* judge */}
                        {currentItem.atom_type === "judge" && (
                          <div className="space-y-2">
                            <div className="grid grid-cols-2 gap-2.5">
                              {[
                                { val: true, label: "✓ 正确" },
                                { val: false, label: "✕ 错误" },
                              ].map((opt) => {
                                const picked = currentItem.user_state?.judgePicked as boolean | undefined;
                                const expected = Boolean(currentItem.content.correct_judge);
                                let cls = "bg-white border-slate-200 hover:border-indigo-400";
                                if (picked !== undefined && picked !== null) {
                                  if (revealFeedback) {
                                    if (opt.val === expected) cls = "bg-emerald-50 border-emerald-400 text-emerald-900";
                                    else if (opt.val === picked) cls = "bg-rose-50 border-rose-400 text-rose-900";
                                  } else if (opt.val === picked) {
                                    cls = "bg-indigo-50 border-indigo-500 text-indigo-900";
                                  }
                                }
                                return (
                                  <button
                                    key={String(opt.val)}
                                    type="button"
                                    onClick={() => handleSelectJudge(currentItem, opt.val)}
                                    className={`py-3 rounded-xl border text-xs font-bold cursor-pointer transition ${cls}`}
                                  >
                                    {opt.label}
                                  </button>
                                );
                              })}
                            </div>
                            {revealFeedback &&
                              currentItem.user_state?.judgePicked !== undefined &&
                              currentItem.user_state?.judgePicked !== null && (
                                <div
                                  className={`rounded-xl p-3 text-xs border ${
                                    currentItem.user_state.gradeStatus === "correct"
                                      ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                                      : "bg-rose-50 border-rose-200 text-rose-900"
                                  }`}
                                >
                                  {String(currentItem.content.answer || "")}
                                </div>
                              )}
                          </div>
                        )}

                        {/* blank */}
                        {currentItem.atom_type === "blank" && (
                          <div className="space-y-2">
                            <div className="flex gap-2">
                              <input
                                type="text"
                                value={blankInput}
                                onChange={(e) => {
                                  const v = e.target.value;
                                  setBlankInput(v);
                                  if (examMode === "exam" && !examSubmitted) {
                                    patchItemState(currentItem, { blankInput: v });
                                  }
                                }}
                                placeholder="输入答案"
                                className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-xs"
                              />
                              {examMode === "practice" && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    const expected = String(currentItem.content.blank_answer || "").trim();
                                    const val = blankInput.trim();
                                    const ok = Boolean(
                                      val &&
                                        (val.toLowerCase() === expected.toLowerCase() ||
                                          expected.toLowerCase().includes(val.toLowerCase()))
                                    );
                                    patchItemState(
                                      currentItem,
                                      {
                                        blankInput: val,
                                        blankResult: { ok, expected, inputVal: val },
                                        gradeStatus: ok ? "correct" : "wrong",
                                      },
                                      "quiz"
                                    );
                                    notify(ok ? "本地判分 · 正确" : "回答有误");
                                  }}
                                  className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs font-semibold cursor-pointer"
                                >
                                  核对
                                </button>
                              )}
                            </div>
                            {revealFeedback &&
                              (Boolean(currentItem.user_state?.blankResult) || examSubmitted) && (
                                <div
                                  className={`rounded-xl p-3 text-xs border ${
                                    currentItem.user_state.gradeStatus === "correct"
                                      ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                                      : "bg-rose-50 border-rose-200 text-rose-900"
                                  }`}
                                >
                                  <div className="font-bold">
                                    {currentItem.user_state.gradeStatus === "correct"
                                      ? "✅ 正确"
                                      : `❌ 正解：${String(currentItem.content.blank_answer || "")}`}
                                  </div>
                                  <div className="mt-1">{String(currentItem.content.answer || "")}</div>
                                </div>
                              )}
                          </div>
                        )}

                        {/* code */}
                        {currentItem.atom_type === "code" && (
                          <div className="space-y-2.5">
                            <textarea
                              rows={5}
                              value={String(
                                currentItem.user_state?.codeText ?? currentItem.content.starter_code ?? ""
                              )}
                              onChange={(e) => patchItemState(currentItem, { codeText: e.target.value })}
                              className="w-full rounded-xl bg-slate-900 text-slate-100 border border-slate-700 p-3 font-mono text-xs"
                            />
                            <button
                              type="button"
                              onClick={() => {
                                const codeStr = String(
                                  currentItem.user_state?.codeText ?? currentItem.content.starter_code ?? ""
                                ).trim();
                                let passed = false;
                                let detail = "请补全有效代码";
                                try {
                                  const fn = new Function(
                                    `${codeStr}; return typeof solve === 'function' ? solve : null;`
                                  )();
                                  if (fn) {
                                    const r1 = fn([1, -2, 3]);
                                    const r2 = fn([-5, 0]);
                                    passed = r1 === 4 && r2 === 0;
                                    detail = passed ? "用例 [1,-2,3]→4，[-5,0]→0 通过" : `期望 4，实际返回 ${r1}`;
                                  } else {
                                    passed = codeStr.length > 18;
                                    detail = passed ? "语法格式有效" : "代码过短";
                                  }
                                } catch (err) {
                                  detail = `报错：${err instanceof Error ? err.message : String(err)}`;
                                }
                                patchItemState(
                                  currentItem,
                                  { codeResult: { passed, detail }, gradeStatus: passed ? "correct" : "wrong" },
                                  "quiz"
                                );
                              }}
                              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-indigo-600 text-white text-xs font-semibold cursor-pointer"
                            >
                              <Play className="w-3.5 h-3.5" /> 试运行
                            </button>
                            {Boolean(currentItem.user_state?.codeResult) && (
                              <div
                                className={`rounded-xl p-3 text-xs border ${
                                  (currentItem.user_state.codeResult as { passed?: boolean }).passed
                                    ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                                    : "bg-rose-50 border-rose-200 text-rose-900"
                                }`}
                              >
                                {(currentItem.user_state.codeResult as { detail?: string }).detail}
                              </div>
                            )}
                          </div>
                        )}

                        {/* flashcard */}
                        {currentItem.atom_type === "flashcard" && (
                          <div className="space-y-2">
                            <button
                              type="button"
                              onClick={() =>
                                patchItemState(currentItem, {
                                  revealedFlip: !currentItem.user_state?.revealedFlip,
                                  gradeStatus: "done",
                                })
                              }
                              className="px-3.5 py-1.5 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold cursor-pointer"
                            >
                              {currentItem.user_state?.revealedFlip ? "收起答案" : "显示答案"}
                            </button>
                            {Boolean(currentItem.user_state?.revealedFlip) && (
                              <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-3 text-xs text-emerald-900 whitespace-pre-wrap">
                                {String(currentItem.content.answer || "")}
                              </div>
                            )}
                          </div>
                        )}

                        {/* essay（写作 / 翻译 / 计算证明 / 案例分析） */}
                        {currentItem.atom_type === "essay" && (
                          <div className="space-y-2.5">
                            {((currentItem.content.sections as string[]) || ["完整作答"]).map((secTitle, sIdx) => {
                              const arr = (currentItem.user_state?.essayTexts as string[]) || [];
                              return (
                                <div key={secTitle + sIdx} className="space-y-1">
                                  <div className="text-xs font-bold text-slate-500">{secTitle}</div>
                                  <textarea
                                    rows={4}
                                    value={arr[sIdx] || ""}
                                    onChange={(e) => {
                                      const nextArr = [...arr];
                                      nextArr[sIdx] = e.target.value;
                                      patchItemState(currentItem, {
                                        essayTexts: nextArr,
                                        ...(examMode === "practice" ? { gradeStatus: "done" } : {}),
                                      });
                                    }}
                                    placeholder={`填写${secTitle}...`}
                                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs leading-relaxed"
                                  />
                                </div>
                              );
                            })}

                            {/* 实时字数/英文词数统计条 */}
                            {(() => {
                              const wt = currentItem.content.word_target as
                                | { min?: number; max?: number; unit?: "words" | "chars" }
                                | undefined;
                              const unit = wt?.unit || "chars";
                              const arr = (currentItem.user_state?.essayTexts as string[]) || [];
                              const len = countTextLength(arr.join(" "), unit);
                              const min = wt?.min || 0;
                              const max = wt?.max || 0;
                              const inRange = min > 0 && len >= min && (max === 0 || len <= max);
                              return (
                                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                                  <span>
                                    当前字数：<strong className={inRange ? "text-emerald-600" : "text-slate-700"}>{len}</strong>{" "}
                                    {unit === "words" ? "words" : "字"}
                                    {min > 0 && `（建议 ${min}${max > 0 ? `–${max}` : "+"} ${unit === "words" ? "words" : "字"}）`}
                                  </span>
                                  <div className="flex items-center gap-2">
                                    <button
                                      type="button"
                                      disabled={busy}
                                      onClick={() => handleGradeTextEssay(currentItem)}
                                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-indigo-50 border border-indigo-200 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold cursor-pointer disabled:opacity-50"
                                    >
                                      <Sparkles className="w-3.5 h-3.5" /> AI 文本阅卷
                                    </button>
                                    {features.photoUpload && (
                                      <button
                                        type="button"
                                        disabled={busy}
                                        onClick={() => photoInputRef.current?.click()}
                                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 hover:bg-amber-100 text-xs font-semibold cursor-pointer disabled:opacity-50"
                                      >
                                        {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Camera className="w-3.5 h-3.5" />}
                                        拍照交卷
                                      </button>
                                    )}
                                  </div>
                                </div>
                              );
                            })()}

                            {features.photoUpload && (
                              <input
                                ref={photoInputRef}
                                type="file"
                                accept="image/*"
                                className="hidden"
                                onChange={async (e) => {
                                  const f = e.target.files?.[0];
                                  e.target.value = "";
                                  if (f) await handleGradePhotoFile(currentItem, f);
                                }}
                              />
                            )}

                            {/* AI 文本阅卷点评卡片 */}
                            {Boolean(currentItem.user_state?.textGradeResult) && (
                              <div className="rounded-xl bg-indigo-50/70 border border-indigo-200 p-3.5 text-xs text-slate-800 space-y-1.5">
                                {(() => {
                                  const tr = currentItem.user_state.textGradeResult as {
                                    score_text?: string;
                                    dimensions?: string[];
                                    feedback?: string;
                                    improved_sample?: string;
                                  };
                                  return (
                                    <>
                                      <div className="font-extrabold text-indigo-800">
                                        AI 文本阅卷：{tr.score_text}
                                      </div>
                                      {tr.dimensions && tr.dimensions.length > 0 && (
                                        <div className="flex flex-wrap gap-1.5">
                                          {tr.dimensions.map((d, di) => (
                                            <span key={di} className="px-2 py-0.5 rounded bg-white border border-indigo-100 text-[11px]">
                                              {d}
                                            </span>
                                          ))}
                                        </div>
                                      )}
                                      {tr.feedback && <div>{tr.feedback}</div>}
                                      {tr.improved_sample && (
                                        <div className="rounded-lg bg-white p-2 border border-indigo-100 text-emerald-800">
                                          <strong>升格参考：</strong>{tr.improved_sample}
                                        </div>
                                      )}
                                    </>
                                  );
                                })()}
                              </div>
                            )}

                            {Boolean(currentItem.user_state?.photoResult) && (
                              <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs text-amber-900 space-y-1">
                                <div className="font-bold">
                                  步骤批改：{(currentItem.user_state.photoResult as { score_text?: string }).score_text}
                                </div>
                                <div>{(currentItem.user_state.photoResult as { feedback?: string }).feedback}</div>
                              </div>
                            )}
                          </div>
                        )}

                        {/* 采分点与一键加入错题本（刷题模式或已交卷后显示） */}
                        {revealFeedback && (currentItem.atom_type === "essay" || currentItem.atom_type === "code") && (
                          <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 space-y-2 text-xs">
                            <div className="flex items-center justify-between">
                              <strong className="text-slate-800">采分点</strong>
                              {features.sympyVerified && (
                                <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 font-bold text-[11px]">
                                  ✓ 已验算
                                </span>
                              )}
                            </div>
                            <ul className="list-disc list-inside text-slate-600 space-y-0.5">
                              {((currentItem.content.rubric as string[]) || ["结构完整 (+50%)", "要点准确 (+50%)"]).map(
                                (r, rIdx) => (
                                  <li key={rIdx}>{r}</li>
                                )
                              )}
                            </ul>
                            {Boolean(currentItem.content.answer) && (
                              <div className="text-emerald-800 whitespace-pre-wrap">
                                参考答案：{String(currentItem.content.answer)}
                              </div>
                            )}
                            <button
                              type="button"
                              onClick={async () => {
                                await api.studioItemToWrongBook(currentItem.id);
                                await patchItemState(currentItem, { gradeStatus: "wrong" });
                                onDataChanged();
                                notify("已加入错题本");
                              }}
                              className="px-3 py-1 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 hover:bg-rose-100 font-semibold cursor-pointer"
                            >
                              加入错题本
                            </button>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                )}

                {/* 卡底：FSRS 与翻题 */}
                <div className="pt-3 border-t border-slate-100 space-y-2.5">
                  {currentItem?.loaded && currentItem.atom_type === "flashcard" && (
                    <div className="grid grid-cols-4 gap-2">
                      {[
                        { label: "忘了", status: "wrong", cls: "bg-rose-50 text-rose-700 border-rose-200" },
                        { label: "模糊", status: "done", cls: "bg-amber-50 text-amber-800 border-amber-200" },
                        { label: "记得", status: "correct", cls: "bg-indigo-50 text-indigo-700 border-indigo-200" },
                        { label: "秒答", status: "correct", cls: "bg-emerald-50 text-emerald-700 border-emerald-200" },
                      ].map((f) => (
                        <button
                          key={f.label}
                          type="button"
                          onClick={() => {
                            patchItemState(currentItem, { gradeStatus: f.status }, "flashcard");
                            setCurrentIdx((idx) => (idx + 1) % activeTool.items.length);
                            notify(`${f.label} · 已打卡`);
                          }}
                          className={`py-1.5 rounded-xl border text-xs font-semibold cursor-pointer ${f.cls}`}
                        >
                          {f.label}
                        </button>
                      ))}
                    </div>
                  )}

                  <div className="flex items-center justify-between">
                    <button
                      type="button"
                      onClick={() => {
                        setCurrentIdx((idx) => (idx - 1 + activeTool.items.length) % activeTool.items.length);
                        setLocalOps((n) => n + 1);
                      }}
                      className="px-3.5 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:border-indigo-400 cursor-pointer"
                    >
                      上一题
                    </button>
                    {currentItem &&
                      currentItem.loaded && currentItem.content.answer_status !== "pending" &&
                      currentItem.atom_type !== "essay" &&
                      currentItem.atom_type !== "code" &&
                      revealFeedback && (
                        <button
                          type="button"
                          onClick={async () => {
                            await api.studioItemToWrongBook(currentItem.id);
                            await patchItemState(currentItem, { gradeStatus: "wrong" });
                            onDataChanged();
                            notify("已加入错题本");
                          }}
                          className="text-xs text-rose-600 hover:underline font-semibold cursor-pointer"
                        >
                          加入错题本
                        </button>
                      )}
                    <button
                      type="button"
                      onClick={() => {
                        setCurrentIdx((idx) => (idx + 1) % activeTool.items.length);
                        setLocalOps((n) => n + 1);
                      }}
                      className="px-3.5 py-1.5 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold cursor-pointer"
                    >
                      下一题
                    </button>
                  </div>
                </div>
              </article>
            )}
          </section>
        </div>
      )}

      {/* 通用建卷中心 4-Tab 弹窗 */}
      <NewStudioToolModal
        open={newModalOpen}
        templates={templates}
        busy={busy}
        onClose={() => setNewModalOpen(false)}
        onPlanBlueprint={async (payload) => {
          setBusy(true);
          try {
            const res = await api.planStudioBlueprint(payload);
            await refreshUsage();
            return res.blueprint;
          } finally {
            setBusy(false);
          }
        }}
        onCreateFromBlueprint={async (bp) => {
          setBusy(true);
          try {
            const created = await api.createStudioToolFromBlueprint(bp);
            await activateNewTool(created, `已生成：${created.title}`);
          } catch (err) {
            notify(err instanceof Error ? err.message : "按蓝图出卷失败");
          } finally {
            setBusy(false);
          }
        }}
        onAnalyzeSample={async (payload) => {
          setBusy(true);
          try {
            const res = await api.analyzeSamplePaper(payload);
            await refreshUsage();
            return res.blueprint;
          } finally {
            setBusy(false);
          }
        }}
        onImportPack={async (file) => {
          setBusy(true);
          try {
            const created = await api.importStudioExamPack(file);
            await activateNewTool(created, `已 0 Token 导入题库：${created.title}`);
          } finally {
            setBusy(false);
          }
        }}
        onCreateFromTemplate={async (payload) => {
          setBusy(true);
          try {
            const created = await api.createStudioToolFromTemplate(payload);
            await activateNewTool(created, `已创建：${created.title}`);
          } catch (err) {
            notify(err instanceof Error ? err.message : "模板建卷失败");
          } finally {
            setBusy(false);
          }
        }}
        onCompilePrompt={async (prompt) => {
          setBusy(true);
          try {
            const created = await api.compileStudioTool(prompt);
            await activateNewTool(created, `已生成 ${created.items.length} 题`);
          } catch (err) {
            notify(err instanceof Error ? err.message : "生成失败");
          } finally {
            setBusy(false);
          }
        }}
        onImportExam={async (payload) => {
          setBusy(true);
          try {
            const created = await api.createStudioToolFromImport(payload);
            await activateNewTool(created, `已导入 ${created.items.length} 题`);
          } catch (err) {
            notify(err instanceof Error ? err.message : "导入建卷失败");
          } finally {
            setBusy(false);
          }
        }}
      />

      {/* 模拟考成绩单弹窗 */}
      <ExamReportModal
        open={reportOpen}
        toolTitle={activeTool?.title || ""}
        report={activeTool?.exam_state}
        busy={busy}
        onClose={() => setReportOpen(false)}
        onBatchWrongs={async () => {
          if (!activeTool) return;
          setBusy(true);
          try {
            const res = await api.batchStudioWrongsToBook(activeTool.id);
            onDataChanged();
            notify(`已收入 ${res.added_count} 道错题${res.skipped_count > 0 ? `（跳过 ${res.skipped_count} 道重复）` : ""}`);
          } catch (err) {
            notify(err instanceof Error ? err.message : "批量收错题失败");
          } finally {
            setBusy(false);
          }
        }}
        onSyncScore={async () => {
          if (!activeTool?.exam_state) return;
          setBusy(true);
          try {
            const rep = activeTool.exam_state;
            const todayStr = new Date().toISOString().slice(0, 10);
            await api.createExamScore({
              subject_name: activeTool.title.slice(0, 20),
              exam_name: "万能画布模拟考",
              raw_score: rep.scaled_score,
              full_score: rep.scale_max || rep.full_score || 100,
              exam_date: todayStr,
              note: `答对 ${rep.correct_count}/${rep.total_count} 题`,
            });
            onDataChanged();
            notify("已同步本次成绩到【成绩追踪】");
          } catch (err) {
            notify(err instanceof Error ? err.message : "同步成绩失败");
          } finally {
            setBusy(false);
          }
        }}
        onFilterWrongs={() => {
          setReportOpen(false);
          setSheetOpen(true);
          setSheetFilter("wrong");
          const firstWrong = activeTool?.items.find((it) => it.user_state?.gradeStatus === "wrong");
          if (firstWrong) setCurrentIdx(firstWrong.global_index);
        }}
        onResetExam={handleResetExam}
      />

      {/* 配方编辑器 / 考场规则抽屉 / 蓝图 JSON */}
      <RecipeEditorModal
        open={recipeOpen}
        sections={activeTool?.sections || []}
        busy={busy}
        onClose={() => setRecipeOpen(false)}
        onApply={handleApplyRecipe}
      />

      <StudioAdjustDrawer
        open={drawerOpen}
        features={features}
        onClose={() => setDrawerOpen(false)}
        onToggleFeature={handleToggleFeature}
        onSetMinutes={handleSetTimerMinutes}
        onMutate={handleMutate}
      />

      <BlueprintJsonModal open={jsonOpen} tool={activeTool} onClose={() => setJsonOpen(false)} />
    </div>
  );
}
