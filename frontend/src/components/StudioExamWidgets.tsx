import { useEffect, useMemo, useRef, useState } from "react";
import {
  Award,
  BookOpen,
  CheckCircle2,
  FileUp,
  Globe,
  Headphones,
  PackageOpen,
  Pause,
  Play,
  RotateCcw,
  Sparkles,
  Upload,
  Volume2,
  Wand2,
  X,
  XCircle,
} from "lucide-react";
import type {
  StudioAtomType,
  StudioBlueprintTemplate,
  StudioExamReport,
  StudioItem,
  StudioPlannedBlueprint,
  StudioSection,
} from "../types";

/**
 * 1. 安全内联图示组件：
 * 内置 10 种国标道路交通标志高清彩色 SVG（供驾照科目一图文题使用），
 * 同时支持对自定义 visual_svg 剥离脚本与事件属性后安全渲染。
 */
export function SafeVisualSvg({
  signCode,
  visualSvg,
  caption,
}: {
  signCode?: string;
  visualSvg?: string;
  caption?: string;
}) {
  if (!signCode && !visualSvg) return null;

  // 渲染内置交通标志矢量图
  const renderBuiltInSign = (code: string) => {
    switch (code) {
      case "no_entry":
        return (
          <svg viewBox="0 0 100 100" className="w-24 h-24">
            <circle cx="50" cy="50" r="44" fill="#DC2626" stroke="#991B1B" strokeWidth="3" />
            <rect x="20" y="42" width="60" height="16" rx="3" fill="#FFFFFF" />
          </svg>
        );
      case "no_left_turn":
        return (
          <svg viewBox="0 0 100 100" className="w-24 h-24">
            <circle cx="50" cy="50" r="44" fill="#FFFFFF" stroke="#DC2626" strokeWidth="9" />
            <path d="M58 72 V44 Q58 34 46 34 H32" fill="none" stroke="#1E293B" strokeWidth="8" strokeLinecap="round" />
            <polygon points="34,24 20,34 34,44" fill="#1E293B" />
            <line x1="20" y1="20" x2="80" y2="80" stroke="#DC2626" strokeWidth="8" strokeLinecap="round" />
          </svg>
        );
      case "speed_limit_60":
        return (
          <svg viewBox="0 0 100 100" className="w-24 h-24">
            <circle cx="50" cy="50" r="44" fill="#FFFFFF" stroke="#DC2626" strokeWidth="9" />
            <text x="50" y="62" textAnchor="middle" fontSize="34" fontWeight="900" fill="#0F172A">
              60
            </text>
          </svg>
        );
      case "yield":
        return (
          <svg viewBox="0 0 100 100" className="w-24 h-24">
            <polygon points="10,18 90,18 50,88" fill="#FFFFFF" stroke="#DC2626" strokeWidth="8" strokeLinejoin="round" />
            <text x="50" y="48" textAnchor="middle" fontSize="22" fontWeight="900" fill="#0F172A">
              让
            </text>
          </svg>
        );
      case "stop":
        return (
          <svg viewBox="0 0 100 100" className="w-24 h-24">
            <polygon
              points="32,8 68,8 92,32 92,68 68,92 32,92 8,68 8,32"
              fill="#DC2626"
              stroke="#FFFFFF"
              strokeWidth="4"
            />
            <text x="50" y="61" textAnchor="middle" fontSize="34" fontWeight="900" fill="#FFFFFF">
              停
            </text>
          </svg>
        );
      case "school_zone":
        return (
          <svg viewBox="0 0 100 100" className="w-24 h-24">
            <polygon points="50,10 92,86 8,86" fill="#FACC15" stroke="#0F172A" strokeWidth="5" strokeLinejoin="round" />
            <circle cx="42" cy="46" r="5" fill="#0F172A" />
            <circle cx="58" cy="50" r="4.5" fill="#0F172A" />
            <path d="M42 52 V68 M42 57 L34 64 M42 57 L52 60 M36 78 L42 68 L48 78" stroke="#0F172A" strokeWidth="3.5" strokeLinecap="round" fill="none" />
            <path d="M58 55 V69 M58 60 L52 60 M58 60 L65 65 M54 78 L58 69 L64 78" stroke="#0F172A" strokeWidth="3.5" strokeLinecap="round" fill="none" />
          </svg>
        );
      case "sharp_turn":
        return (
          <svg viewBox="0 0 100 100" className="w-24 h-24">
            <polygon points="50,10 92,86 8,86" fill="#FACC15" stroke="#0F172A" strokeWidth="5" strokeLinejoin="round" />
            <path d="M42 76 V52 L60 40 V28" fill="none" stroke="#0F172A" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
            <polygon points="53,32 60,20 67,32" fill="#0F172A" />
          </svg>
        );
      case "no_overtaking":
        return (
          <svg viewBox="0 0 100 100" className="w-24 h-24">
            <circle cx="50" cy="50" r="44" fill="#FFFFFF" stroke="#DC2626" strokeWidth="9" />
            <rect x="26" y="44" width="18" height="16" rx="3" fill="#DC2626" />
            <rect x="54" y="44" width="18" height="16" rx="3" fill="#1E293B" />
            <line x1="20" y1="20" x2="80" y2="80" stroke="#DC2626" strokeWidth="7" strokeLinecap="round" />
          </svg>
        );
      case "roundabout":
        return (
          <svg viewBox="0 0 100 100" className="w-24 h-24">
            <circle cx="50" cy="50" r="44" fill="#2563EB" />
            <circle cx="50" cy="50" r="24" fill="none" stroke="#FFFFFF" strokeWidth="6" strokeDasharray="34 10" />
            <polygon points="62,23 76,30 64,38" fill="#FFFFFF" />
          </svg>
        );
      case "crosswalk":
        return (
          <svg viewBox="0 0 100 100" className="w-24 h-24">
            <rect x="10" y="10" width="80" height="80" rx="10" fill="#2563EB" />
            <polygon points="50,20 82,78 18,78" fill="#FFFFFF" />
            <circle cx="50" cy="40" r="5" fill="#0F172A" />
            <path d="M50 46 V60 M42 54 L50 49 L58 55 M44 72 L50 60 L56 72" stroke="#0F172A" strokeWidth="3.5" strokeLinecap="round" fill="none" />
          </svg>
        );
      default:
        return null;
    }
  };

  // 若传入自定义 SVG，先清洗脚本、事件属性和外链协议，保障 XSS 安全
  const sanitizedSvg = useMemo(() => {
    if (!visualSvg) return "";
    return visualSvg
      .replace(/<script[\s\S]*?>[\s\S]*?<\/script>/gi, "")
      .replace(/\son\w+\s*=\s*(['"]).*?\1/gi, "")
      .replace(/javascript:/gi, "");
  }, [visualSvg]);

  return (
    <div className="flex flex-col items-center justify-center gap-1.5 rounded-xl bg-slate-50 border border-slate-200 p-3.5 my-1">
      {signCode ? (
        renderBuiltInSign(signCode)
      ) : (
        <div
          className="max-w-xs flex justify-center"
          dangerouslySetInnerHTML={{ __html: sanitizedSvg }}
        />
      )}
      {caption && <span className="text-[11px] font-semibold text-slate-500">{caption}</span>}
    </div>
  );
}

/**
 * 2. 听力考场播放器组件：
 * - 解析 "M: ... / W: ... / Narrator: ..." 多角色台词并按不同音调双声道朗读；
 * - 支持倍速切换（0.8x / 1.0x / 1.2x）、本地真题 MP3/WAV 上传播放；
 * - 支持严格听力模式（限制重播次数，未交卷前隐藏听力原文）。
 */
export function ListeningAudioPlayer({
  groupId,
  audioTitle,
  audioScript,
  maxPlays = 1,
  strictListening = false,
  examSubmitted = false,
  playsUsed = 0,
  onPlayRecorded,
}: {
  groupId: string;
  audioTitle: string;
  audioScript: string;
  maxPlays?: number;
  strictListening?: boolean;
  examSubmitted?: boolean;
  playsUsed?: number;
  onPlayRecorded: () => void;
}) {
  const [playing, setPlaying] = useState(false);
  const [rate, setRate] = useState<number>(1.0);
  const [lineIndex, setLineIndex] = useState(0);
  const [showScript, setShowScript] = useState(false);
  const [localAudioUrl, setLocalAudioUrl] = useState<string>("");
  const audioElRef = useRef<HTMLAudioElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const playingRef = useRef(false);

  // 将台词文本拆解为带角色标签的句子列表
  const lines = useMemo(() => {
    return (audioScript || "")
      .split(/\n+/)
      .map((raw) => raw.trim())
      .filter(Boolean)
      .map((line) => {
        const m = line.match(/^(M|Man|Male|W|Woman|Female|Narrator)\s*[:：]\s*(.+)$/i);
        if (!m) return { speaker: "N", text: line };
        const tag = m[1].toUpperCase();
        const speaker = tag.startsWith("M") ? "M" : tag.startsWith("W") ? "W" : "N";
        return { speaker, text: m[2] };
      });
  }, [audioScript]);

  // 切换题目组或卸载时自动停掉语音合成
  useEffect(() => {
    setPlaying(false);
    playingRef.current = false;
    setLineIndex(0);
    setShowScript(false);
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    return () => {
      playingRef.current = false;
      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, [groupId]);

  const stopAll = () => {
    playingRef.current = false;
    setPlaying(false);
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    if (audioElRef.current) {
      audioElRef.current.pause();
    }
  };

  // 逐句推进朗读，按男声/女声切换 pitch
  const speakFrom = (idx: number) => {
    if (!playingRef.current || idx >= lines.length) {
      playingRef.current = false;
      setPlaying(false);
      setLineIndex(0);
      return;
    }
    setLineIndex(idx);
    const cur = lines[idx];
    const u = new SpeechSynthesisUtterance(cur.text);
    u.lang = /[a-zA-Z]/.test(cur.text) ? "en-US" : "zh-CN";
    u.rate = rate;
    // 男声略低沉，女声略清亮，提升对话辨识度
    u.pitch = cur.speaker === "M" ? 0.86 : cur.speaker === "W" ? 1.18 : 1.0;
    u.onend = () => {
      if (playingRef.current) speakFrom(idx + 1);
    };
    u.onerror = () => {
      playingRef.current = false;
      setPlaying(false);
    };
    window.speechSynthesis.speak(u);
  };

  const canPlayMore = !strictListening || examSubmitted || playsUsed < maxPlays;
  const canViewScript = !strictListening || examSubmitted;

  const handleTogglePlay = () => {
    if (playing) {
      stopAll();
      return;
    }
    if (!canPlayMore) return;

    // 若用户导入了本地音频文件，优先走本地音频轨道
    if (localAudioUrl && audioElRef.current) {
      onPlayRecorded();
      audioElRef.current.playbackRate = rate;
      audioElRef.current.currentTime = 0;
      audioElRef.current.play().catch(() => {});
      setPlaying(true);
      return;
    }

    if (!("speechSynthesis" in window) || lines.length === 0) return;
    window.speechSynthesis.cancel();
    onPlayRecorded();
    playingRef.current = true;
    setPlaying(true);
    speakFrom(0);
  };

  return (
    <div className="rounded-xl bg-indigo-50/70 border border-indigo-200 p-3.5 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-bold text-indigo-900">
          <Headphones className="w-4 h-4 text-indigo-600" />
          <span>{audioTitle || "听力材料"}</span>
          {strictListening && !examSubmitted && (
            <span className="px-2 py-0.5 rounded-full bg-white border border-indigo-200 text-[11px] text-indigo-700">
              限播 {playsUsed} / {maxPlays} 次
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {[0.8, 1.0, 1.2].map((r) => (
            <button
              key={r}
              type="button"
              onClick={() => {
                setRate(r);
                if (audioElRef.current) audioElRef.current.playbackRate = r;
              }}
              className={`px-2 py-0.5 rounded-md text-[11px] font-bold cursor-pointer ${
                rate === r ? "bg-indigo-600 text-white" : "bg-white text-slate-600 border border-slate-200"
              }`}
            >
              {r.toFixed(1)}x
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={!playing && !canPlayMore}
          onClick={handleTogglePlay}
          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer disabled:opacity-45"
        >
          {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
          {playing ? "停止播放" : canPlayMore ? (localAudioUrl ? "播放本地真题音频" : "播放双声道听力") : "已达播音上限"}
        </button>

        {/* 导入本地 mp3/wav 原声真题 */}
        <input
          ref={fileRef}
          type="file"
          accept="audio/*"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            if (localAudioUrl) URL.revokeObjectURL(localAudioUrl);
            setLocalAudioUrl(URL.createObjectURL(f));
          }}
        />
        <button
          type="button"
          onClick={() => fileRef.current?.click()}
          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-white border border-slate-200 text-slate-700 hover:border-indigo-400 text-xs font-semibold cursor-pointer"
        >
          <Upload className="w-3.5 h-3.5" />
          {localAudioUrl ? "更换音频" : "导入真题音频"}
        </button>

        {canViewScript ? (
          <button
            type="button"
            onClick={() => setShowScript((v) => !v)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-white border border-slate-200 text-indigo-700 text-xs font-semibold cursor-pointer"
          >
            <Volume2 className="w-3.5 h-3.5" />
            {showScript ? "收起原文" : "查看听力原文"}
          </button>
        ) : (
          <span className="text-[11px] text-slate-500">🔒 模考交卷后自动解锁原文</span>
        )}
      </div>

      {playing && lines.length > 0 && !localAudioUrl && (
        <div className="space-y-1">
          <div className="flex justify-between text-[11px] text-indigo-700 font-semibold">
            <span>正在播报第 {lineIndex + 1} / {lines.length} 句（{lines[lineIndex]?.speaker === "M" ? "男声" : lines[lineIndex]?.speaker === "W" ? "女声" : "旁白"}）</span>
          </div>
          <div className="w-full h-1.5 bg-white rounded-full overflow-hidden">
            <div
              className="h-full bg-indigo-600 transition-all"
              style={{ width: `${((lineIndex + 1) / lines.length) * 100}%` }}
            />
          </div>
        </div>
      )}

      {localAudioUrl && (
        <audio
          ref={audioElRef}
          src={localAudioUrl}
          onEnded={() => setPlaying(false)}
          controls
          className="w-full h-8"
        />
      )}

      {canViewScript && showScript && (
        <div className="rounded-xl bg-white border border-indigo-100 p-3 text-xs text-slate-700 whitespace-pre-wrap leading-relaxed">
          {audioScript}
        </div>
      )}
    </div>
  );
}

/**
 * 3. 选词填空（Banked Cloze）交互原子：
 * 左栏（宽屏分屏）展示带可点击 [1] [2] 空位的文章；
 * 右栏展示词库按钮、选词填入、交卷或刷题模式核对解析。
 */
export function ClozeAtomView({
  item,
  examMode,
  examSubmitted,
  onPatchAnswers,
  onCheckPractice,
}: {
  item: StudioItem;
  examMode: "practice" | "exam";
  examSubmitted: boolean;
  onPatchAnswers: (answers: Record<string, string>) => void;
  onCheckPractice: (answers: Record<string, string>, allCorrect: boolean) => void;
}) {
  const passageTitle = String(item.content.passage_title || item.section_name || "选词填空");
  const passage = String(item.content.passage || "");
  const wordBank = (item.content.word_bank as string[]) || [];
  const blanks = (item.content.blanks as Array<{ index: number; correct_key: string; explanation?: string }>) || [];
  const answers = ((item.user_state?.clozeAnswers as Record<string, string>) || {});
  const checked = Boolean(item.user_state?.clozeChecked) || (examMode === "exam" && examSubmitted);

  // 默认激活第一个未填的空位
  const [activeSlot, setActiveSlot] = useState<number>(blanks[0]?.index || 1);

  useEffect(() => {
    setActiveSlot(blanks[0]?.index || 1);
  }, [item.id, blanks.length]);

  // 解析词库选项字母与文本
  const parsedBank = useMemo(() => {
    return wordBank.map((w) => {
      const m = w.match(/^([A-Za-z])[\.\、\s]+(.+)$/);
      return m ? { key: m[1].toUpperCase(), label: w, word: m[2].trim() } : { key: w.slice(0, 1).toUpperCase(), label: w, word: w };
    });
  }, [wordBank]);

  const wordByKey = useMemo(() => {
    const map: Record<string, string> = {};
    parsedBank.forEach((b) => {
      map[b.key] = b.word;
    });
    return map;
  }, [parsedBank]);

  const usedKeys = new Set(Object.values(answers).filter(Boolean));
  const blankMap = useMemo(() => {
    const m: Record<number, { index: number; correct_key: string; explanation?: string }> = {};
    blanks.forEach((b) => {
      m[b.index] = b;
    });
    return m;
  }, [blanks]);

  // 将文章中的 [1] [2] ... 替换为交互式槽位胶囊
  const segments = useMemo(() => passage.split(/(\[\d+\])/g), [passage]);

  const handlePickWord = (key: string) => {
    if (!activeSlot) return;
    const next = { ...answers, [String(activeSlot)]: key };
    onPatchAnswers(next);
    // 自动跳到下一个尚未填写的空位，提升做题流畅度
    const nextEmpty = blanks.find((b) => b.index !== activeSlot && !next[String(b.index)]);
    if (nextEmpty) setActiveSlot(nextEmpty.index);
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      {/* 左栏：文章正文与嵌入式空位 */}
      <div className="lg:col-span-7 rounded-xl bg-slate-50 border border-slate-200 p-4 space-y-2.5 max-h-[26rem] overflow-y-auto">
        <div className="text-xs font-extrabold text-slate-800">{passageTitle}</div>
        <div className="text-sm text-slate-800 leading-7 whitespace-pre-wrap">
          {segments.map((seg, idx) => {
            const m = seg.match(/^\[(\d+)\]$/);
            if (!m) return <span key={idx}>{seg}</span>;
            const slotNum = Number(m[1]);
            const pickedKey = answers[String(slotNum)] || "";
            const bInfo = blankMap[slotNum];
            const isCorrect = checked && bInfo && pickedKey.toUpperCase() === bInfo.correct_key.toUpperCase();
            const isActive = activeSlot === slotNum;

            let cls = "bg-white border-indigo-300 text-indigo-700";
            if (isActive) cls = "bg-indigo-600 border-indigo-600 text-white shadow-xs";
            if (checked && bInfo) {
              cls = isCorrect
                ? "bg-emerald-50 border-emerald-400 text-emerald-800"
                : "bg-rose-50 border-rose-400 text-rose-800";
            }

            return (
              <button
                key={idx}
                type="button"
                onClick={() => {
                  if (isActive && pickedKey && !examSubmitted) {
                    const next = { ...answers };
                    delete next[String(slotNum)];
                    onPatchAnswers(next);
                  } else {
                    setActiveSlot(slotNum);
                  }
                }}
                className={`inline-flex items-center gap-1 mx-1 px-2 py-0.5 rounded-lg border text-xs font-bold cursor-pointer align-baseline transition ${cls}`}
                title={pickedKey ? "再次点击可清空此空" : "点击选中此空"}
              >
                <span>[{slotNum}]</span>
                <span>{pickedKey ? `${pickedKey}.${wordByKey[pickedKey] || ""}` : "____"}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* 右栏：词库卡片与核对区域 */}
      <div className="lg:col-span-5 space-y-3">
        <div className="flex items-center justify-between text-xs">
          <span className="font-bold text-slate-700">
            正在填写：<span className="text-indigo-600">第 [{activeSlot}] 空</span>
          </span>
          <button
            type="button"
            onClick={() => onPatchAnswers({})}
            className="text-slate-400 hover:text-rose-600 text-xs cursor-pointer"
          >
            清空重选
          </button>
        </div>

        <div className="grid grid-cols-2 gap-2">
          {parsedBank.map((wb) => {
            const isUsed = usedKeys.has(wb.key);
            return (
              <button
                key={wb.key}
                type="button"
                onClick={() => handlePickWord(wb.key)}
                className={`text-left px-3 py-2 rounded-xl border text-xs font-semibold cursor-pointer transition ${
                  isUsed
                    ? "bg-slate-100 border-slate-200 text-slate-400"
                    : "bg-white border-slate-200 text-slate-800 hover:border-indigo-400 hover:bg-indigo-50/40"
                }`}
              >
                {wb.label}
              </button>
            );
          })}
        </div>

        {examMode === "practice" && (
          <button
            type="button"
            onClick={() => {
              const allOk =
                blanks.length > 0 &&
                blanks.every((b) => (answers[String(b.index)] || "").toUpperCase() === b.correct_key.toUpperCase());
              onCheckPractice(answers, allOk);
            }}
            className="w-full py-2 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer"
          >
            核对全部空位
          </button>
        )}

        {checked && (
          <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 space-y-1.5 text-xs">
            <div className="font-bold text-slate-800">逐空解析</div>
            {blanks.map((b) => {
              const userK = (answers[String(b.index)] || "").toUpperCase();
              const ok = userK === b.correct_key.toUpperCase();
              return (
                <div key={b.index} className={ok ? "text-emerald-800" : "text-rose-800"}>
                  <span className="font-bold">
                    [{b.index}] {ok ? "✅" : `❌ 你的：${userK || "未填"} → 正解：${b.correct_key}`}
                  </span>
                  {b.explanation && <span className="text-slate-600 ml-1">· {b.explanation}</span>}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

/**
 * 4. 模拟考交卷成绩单弹窗：
 * 展示最终得分（支持 710 分制折算）、过线状态、各大题得分率条形图与 4 大复盘闭环按钮。
 */
export function ExamReportModal({
  open,
  toolTitle,
  report,
  busy,
  onClose,
  onBatchWrongs,
  onSyncScore,
  onFilterWrongs,
  onResetExam,
}: {
  open: boolean;
  toolTitle: string;
  report: StudioExamReport | null | undefined;
  busy: boolean;
  onClose: () => void;
  onBatchWrongs: () => Promise<void>;
  onSyncScore: () => Promise<void>;
  onFilterWrongs: () => void;
  onResetExam: () => Promise<void>;
}) {
  if (!open || !report || !report.submitted) return null;

  const mins = Math.floor(report.elapsed_seconds / 60);
  const secs = report.elapsed_seconds % 60;
  const accuracy =
    report.answered_count > 0 ? Math.round((report.correct_count / report.answered_count) * 100) : 0;

  return (
    <div onClick={onClose} className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4">
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-xl bg-white rounded-2xl p-6 shadow-2xl border border-slate-200 space-y-4 max-h-[88vh] overflow-y-auto"
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Award className={`w-5 h-5 ${report.passed ? "text-emerald-600" : "text-amber-500"}`} />
            <h3 className="font-extrabold text-slate-900 text-base">{toolTitle} · 模拟考成绩单</h3>
          </div>
          <button type="button" onClick={onClose} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        {!!report.pending_count && <p className="text-sm p-3 bg-amber-50 rounded-xl">
          已核对 {report.scored_count} 题，答对 {report.correct_count} 题。另有 {report.pending_count} 题待核，不计分。
        </p>}
        {report.full_score > 0 && (
        <div
          className={`rounded-2xl p-4 border flex flex-wrap items-center justify-between gap-3 ${
            report.passed ? "bg-emerald-50/80 border-emerald-200" : "bg-rose-50/80 border-rose-200"
          }`}
        >
          <div>
            <div className="text-xs font-semibold text-slate-500">最终成绩</div>
            <div className="flex items-baseline gap-2 mt-0.5">
              <span className={`text-4xl font-black tabular-nums ${report.passed ? "text-emerald-700" : "text-rose-700"}`}>
                {report.scaled_score}
              </span>
              <span className="text-sm font-bold text-slate-500">/ {report.scale_max} 分</span>
            </div>
            {report.scale_max !== report.full_score && (
              <div className="text-[11px] text-slate-500 mt-0.5">
                卷面原始分：{report.raw_score} / {report.full_score} 分
              </div>
            )}
          </div>

          <div className="text-right space-y-1">
            <span
              className={`inline-flex items-center gap-1 px-3 py-1 rounded-full text-xs font-bold ${
                report.passed ? "bg-emerald-600 text-white" : "bg-rose-600 text-white"
              }`}
            >
              {report.passed ? <CheckCircle2 className="w-3.5 h-3.5" /> : <XCircle className="w-3.5 h-3.5" />}
              {report.passed ? `已过线（≥ ${report.pass_score} 分）` : `未过线（需 ${report.pass_score} 分）`}
            </span>
            <div className="text-[11px] text-slate-500">
              用时 {mins}分{String(secs).padStart(2, "0")}秒 · 正确率 {accuracy}%
            </div>
          </div>
        </div>

        )}
        {/* 统计 4 格 */}
        <div className="grid grid-cols-4 gap-2 text-center">
          {[
            { label: "总题数", val: report.total_count, cls: "text-slate-800" },
            { label: "已作答", val: report.answered_count, cls: "text-indigo-700" },
            { label: "答对", val: report.correct_count, cls: "text-emerald-700" },
            { label: "答错", val: report.wrong_count, cls: "text-rose-700" },
          ].map((box) => (
            <div key={box.label} className="rounded-xl bg-slate-50 border border-slate-200 py-2">
              <div className={`text-lg font-extrabold ${box.cls}`}>{box.val}</div>
              <div className="text-[11px] text-slate-500">{box.label}</div>
            </div>
          ))}
        </div>

        {/* 各大题得分条形图 */}
        <div className="space-y-2">
          <div className="text-xs font-bold text-slate-700">各大题得分明细</div>
          {report.section_stats.filter(sec=>sec.full_points>0).map((sec) => {
            const pct = sec.full_points > 0 ? Math.min(100, Math.round((sec.earned_points / sec.full_points) * 100)) : 0;
            return (
              <div key={sec.section_id} className="space-y-1 text-xs">
                <div className="flex justify-between text-slate-600 font-semibold">
                  <span>
                    {sec.name}（对 {sec.correct_count}/{sec.total_count}）
                  </span>
                  <span>
                    {sec.earned_points} / {sec.full_points} 分
                  </span>
                </div>
                <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
                  <div className="h-full bg-indigo-600 rounded-full" style={{ width: `${pct}%` }} />
                </div>
              </div>
            );
          })}
        </div>

        {/* 复盘与成绩追踪闭环操作 */}
        <div className="grid grid-cols-2 gap-2 pt-2 border-t border-slate-100">
          <button
            type="button"
            disabled={busy || report.wrong_count === 0}
            onClick={onBatchWrongs}
            className="py-2 px-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 hover:bg-rose-100 text-xs font-semibold cursor-pointer disabled:opacity-45"
          >
            错题一键入错题本 ({report.wrong_count})
          </button>
          <button
            type="button"
            disabled={busy || !report.full_score}
            onClick={onSyncScore}
            className="py-2 px-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-700 hover:bg-emerald-100 text-xs font-semibold cursor-pointer disabled:opacity-45"
          >
            同步成绩到成绩追踪
          </button>
          <button
            type="button"
            onClick={onFilterWrongs}
            className="py-2 px-3 rounded-xl bg-indigo-50 border border-indigo-200 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold cursor-pointer"
          >
            返回试卷看错题解析
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onResetExam}
            className="inline-flex items-center justify-center gap-1 py-2 px-3 rounded-xl bg-slate-100 text-slate-700 hover:bg-slate-200 text-xs font-semibold cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" /> 清空重考（0 Token）
          </button>
        </div>
      </div>
    </div>
  );
}

const ATOM_LABELS_LIST: Array<{ value: StudioAtomType; label: string }> = [
  { value: "choice", label: "单选" },
  { value: "multi_choice", label: "多选" },
  { value: "judge", label: "判断" },
  { value: "blank", label: "填空" },
  { value: "listening", label: "听力" },
  { value: "reading", label: "阅读" },
  { value: "cloze", label: "选词填空" },
  { value: "code", label: "代码" },
  { value: "essay", label: "写作/大题" },
  { value: "flashcard", label: "翻卡" },
];

/**
 * 5. 「新建学习工具」4-Tab 通用建卷中心（面向任意客户/科目）：
 * - Tab 1：AI 规划任意考试（支持用户显式授权联网搜寻真实试卷样式 + 可编辑蓝图预览）；
 * - Tab 2：上传样卷 / 导入真题（支持「模仿样卷样式出新卷」或「直接导入原题在线考」+ 题库包导入）；
 * - Tab 3：精选模考模板；
 * - Tab 4：一句话快速生成。
 */
export function NewStudioToolModal({
  open,
  templates,
  busy,
  onClose,
  onPlanBlueprint,
  onCreateFromBlueprint,
  onAnalyzeSample,
  onImportExam,
  onImportPack,
  onCreateFromTemplate,
  onCompilePrompt,
}: {
  open: boolean;
  templates: StudioBlueprintTemplate[];
  busy: boolean;
  onClose: () => void;
  onPlanBlueprint: (payload: {
    exam_name: string;
    allow_web_search: boolean;
    extra_requirements?: string;
  }) => Promise<StudioPlannedBlueprint>;
  onCreateFromBlueprint: (bp: StudioPlannedBlueprint) => Promise<void>;
  onAnalyzeSample: (payload: { title: string; raw_text: string; file?: File | null }) => Promise<StudioPlannedBlueprint>;
  onImportExam: (payload: {
    title: string;
    raw_text: string;
    exam_mode: "practice" | "exam";
    timer_minutes: number;
    allow_vision?: boolean;
    file?: File | null;
  }) => Promise<void>;
  onImportPack: (file: File) => Promise<void>;
  onCreateFromTemplate: (payload: {
    template_key: string;
    custom_title?: string;
    exam_mode?: "practice" | "exam";
  }) => Promise<void>;
  onCompilePrompt: (prompt: string) => Promise<void>;
}) {
  const [tab, setTab] = useState<"ai_plan" | "sample" | "templates" | "prompt">("ai_plan");
  // Tab 1 状态：AI 蓝图规划 + 联网样式检索授权
  const [examName, setExamName] = useState("");
  const [extraReq, setExtraReq] = useState("");
  const [allowWebSearch, setAllowWebSearch] = useState(false);
  const [bpDraft, setBpDraft] = useState<StudioPlannedBlueprint | null>(null);

  // Tab 2 状态：样卷双通道（模仿样式 vs 直接导入原题）
  const [sampleMode, setSampleMode] = useState<"clone" | "direct">("clone");
  const [impTitle, setImpTitle] = useState("");
  const [impText, setImpText] = useState("");
  const [impFile, setImpFile] = useState<File | null>(null);
  const [impMinutes, setImpMinutes] = useState(45);
  const [impMode, setImpMode] = useState<"exam" | "practice">("exam");

  // Tab 3 & 4 状态
  const [tplMode, setTplMode] = useState<"exam" | "practice">("exam");
  const [promptText, setPromptText] = useState("");
  const [errMsg, setErrMsg] = useState("");

  const fileRef = useRef<HTMLInputElement | null>(null);
  const packRef = useRef<HTMLInputElement | null>(null);

  if (!open) return null;

  const totalDraftQ = bpDraft ? bpDraft.sections.reduce((acc, s) => acc + (Number(s.count) || 0), 0) : 0;
  const totalDraftPts = bpDraft
    ? bpDraft.sections.reduce((acc, s) => acc + (Number(s.count) || 0) * (Number(s.pointsEach) || 0), 0)
    : 0;

  return (
    <div onClick={onClose} className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4">
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-2xl bg-white rounded-2xl p-5 shadow-2xl border border-slate-200 space-y-4 max-h-[90vh] overflow-y-auto"
      >
        <div className="flex items-center justify-between">
          <h3 className="font-extrabold text-slate-900 text-sm">通用建卷中心（兼容任意科目与真题样卷）</h3>
          <button type="button" onClick={onClose} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* 4 个 Tab 切换 */}
        <div className="flex flex-wrap bg-slate-100 p-1 rounded-xl gap-1">
          {[
            { id: "ai_plan" as const, label: "AI 规划任意考试", icon: Wand2 },
            { id: "sample" as const, label: "上传样卷 / 真题", icon: FileUp },
            { id: "templates" as const, label: "精选模考模板", icon: BookOpen },
            { id: "prompt" as const, label: "一句话速成", icon: Sparkles },
          ].map((t) => {
            const Icon = t.icon;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => {
                  setTab(t.id);
                  setErrMsg("");
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer transition ${
                  tab === t.id ? "bg-white text-indigo-600 shadow-xs" : "text-slate-500 hover:text-slate-800"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {t.label}
              </button>
            );
          })}
        </div>

        {errMsg && <div className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-700 font-semibold">{errMsg}</div>}

        {/* 可编辑蓝图预览面板（Tab 1 规划与 Tab 2 样卷克隆共用） */}
        {bpDraft && (tab === "ai_plan" || (tab === "sample" && sampleMode === "clone")) ? (
          <div className="rounded-2xl border border-indigo-200 bg-indigo-50/40 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-extrabold text-indigo-900">📋 蓝图预览（可微调后再生成题目）</span>
              <button
                type="button"
                onClick={() => setBpDraft(null)}
                className="text-xs text-slate-500 hover:text-slate-800 underline cursor-pointer"
              >
                返回上一步重选
              </button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
              <input
                type="text"
                value={bpDraft.title}
                onChange={(e) => setBpDraft({ ...bpDraft, title: e.target.value })}
                className="md:col-span-2 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold"
              />
              <div className="flex items-center gap-1.5 text-xs">
                <input
                  type="number"
                  min={0}
                  max={300}
                  value={Math.round((bpDraft.features.timerSeconds || 0) / 60)}
                  onChange={(e) =>
                    setBpDraft({
                      ...bpDraft,
                      features: { ...bpDraft.features, timerSeconds: Math.max(0, Number(e.target.value)) * 60 },
                    })
                  }
                  className="w-16 rounded-xl border border-slate-200 bg-white px-2 py-1.5 text-xs"
                />
                <span className="text-slate-500">分钟</span>
                <select
                  value={bpDraft.features.examMode || "exam"}
                  onChange={(e) =>
                    setBpDraft({
                      ...bpDraft,
                      features: { ...bpDraft.features, examMode: e.target.value as "exam" | "practice" },
                    })
                  }
                  className="rounded-xl border border-slate-200 bg-white px-2 py-1.5 text-xs"
                >
                  <option value="exam">模考</option>
                  <option value="practice">刷题</option>
                </select>
              </div>
            </div>

            <div className="text-xs text-slate-600 bg-white rounded-xl border border-slate-200 px-3 py-2">
              <strong>风格说明：</strong>
              {bpDraft.style_summary}
            </div>

            {bpDraft.web_sources && bpDraft.web_sources.length > 0 && (
              <div className="rounded-xl bg-white border border-slate-200 p-2.5 space-y-1">
                <div className="text-[11px] font-bold text-slate-500 flex items-center gap-1">
                  <Globe className="w-3.5 h-3.5 text-indigo-600" />
                  已参考以下全网考试结构来源：
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {bpDraft.web_sources.map((w, wi) => (
                    <a
                      key={wi}
                      href={w.url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-[11px] px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 hover:underline truncate max-w-xs"
                      title={w.snippet}
                    >
                      {w.title}
                    </a>
                  ))}
                </div>
              </div>
            )}

            <div className="space-y-1.5">
              {bpDraft.sections.map((sec: StudioSection, sIdx: number) => (
                <div key={sec.id + sIdx} className="grid grid-cols-12 gap-1.5 items-center">
                  <input
                    type="text"
                    value={sec.name}
                    onChange={(e) =>
                      setBpDraft({
                        ...bpDraft,
                        sections: bpDraft.sections.map((x, i) => (i === sIdx ? { ...x, name: e.target.value } : x)),
                      })
                    }
                    className="col-span-5 rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs"
                  />
                  <select
                    value={sec.atomType}
                    onChange={(e) =>
                      setBpDraft({
                        ...bpDraft,
                        sections: bpDraft.sections.map((x, i) =>
                          i === sIdx ? { ...x, atomType: e.target.value as StudioAtomType } : x
                        ),
                      })
                    }
                    className="col-span-3 rounded-lg border border-slate-200 bg-white px-1.5 py-1 text-xs"
                  >
                    {ATOM_LABELS_LIST.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                  <input
                    type="number"
                    min={1}
                    max={100}
                    value={sec.count}
                    onChange={(e) =>
                      setBpDraft({
                        ...bpDraft,
                        sections: bpDraft.sections.map((x, i) =>
                          i === sIdx ? { ...x, count: Number(e.target.value) } : x
                        ),
                      })
                    }
                    className="col-span-2 rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs"
                  />
                  <div className="col-span-2 flex items-center gap-1">
                    <input
                      type="number"
                      min={1}
                      max={50}
                      value={sec.pointsEach}
                      onChange={(e) =>
                        setBpDraft({
                          ...bpDraft,
                          sections: bpDraft.sections.map((x, i) =>
                            i === sIdx ? { ...x, pointsEach: Number(e.target.value) } : x
                          ),
                        })
                      }
                      className="w-full rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs"
                    />
                    {bpDraft.sections.length > 1 && (
                      <button
                        type="button"
                        onClick={() =>
                          setBpDraft({
                            ...bpDraft,
                            sections: bpDraft.sections.filter((_, i) => i !== sIdx),
                          })
                        }
                        className="p-0.5 text-slate-400 hover:text-rose-600 cursor-pointer"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <button
                type="button"
                onClick={() =>
                  setBpDraft({
                    ...bpDraft,
                    sections: [
                      ...bpDraft.sections,
                      {
                        id: `bp_${Date.now()}`,
                        name: `第 ${bpDraft.sections.length + 1} 大题`,
                        atomType: "choice",
                        count: 5,
                        pointsEach: 4,
                      },
                    ],
                  })
                }
                className="px-2.5 py-1 rounded-lg bg-white border border-indigo-200 text-indigo-700 text-xs font-semibold cursor-pointer"
              >
                ＋ 加大题
              </button>
              <div className="flex items-center gap-3">
                <span className="text-xs font-bold text-slate-700">
                  共 {totalDraftQ} 题 · 满分 {totalDraftPts} 分
                </span>
                <button
                  type="button"
                  disabled={busy || totalDraftQ < 1}
                  onClick={async () => {
                    await onCreateFromBlueprint(bpDraft);
                    setBpDraft(null);
                  }}
                  className="px-4 py-1.5 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer disabled:opacity-50"
                >
                  {busy ? "出卷中..." : "确认按此蓝图出卷"}
                </button>
              </div>
            </div>
          </div>
        ) : (
          <>
            {/* Tab 1：AI 智能规划任意考试（支持用户授权联网搜样卷结构） */}
            {tab === "ai_plan" && (
              <div className="space-y-3">
                <input
                  type="text"
                  value={examName}
                  onChange={(e) => setExamName(e.target.value)}
                  placeholder="输入任意考试或学科名，如：初级会计实务 / 考研政治 / 雅思阅读 / 初中物理期中"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
                />
                <input
                  type="text"
                  value={extraReq}
                  onChange={(e) => setExtraReq(e.target.value)}
                  placeholder="补充要求（可选）：如 60 分钟、侧重实务案例、90 分及格"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
                />
                <label className="flex items-center gap-2 rounded-xl bg-slate-50 border border-slate-200 px-3 py-2.5 text-xs text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={allowWebSearch}
                    onChange={(e) => setAllowWebSearch(e.target.checked)}
                    className="w-4 h-4 accent-indigo-600 cursor-pointer"
                  />
                  <Globe className="w-4 h-4 text-indigo-600 shrink-0" />
                  <span>允许联网搜寻该考试的最新试卷样式与分值结构作为参考（仅本次触发）</span>
                </label>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1.5">
                    {["初级会计实务", "考研数学一", "全国计算机二级 Python", "雅思学术阅读"].map((ex) => (
                      <button
                        key={ex}
                        type="button"
                        onClick={() => setExamName(ex)}
                        className="px-2 py-0.5 rounded-lg bg-slate-100 hover:bg-indigo-50 text-[11px] text-slate-600 hover:text-indigo-700 cursor-pointer"
                      >
                        {ex}
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    disabled={busy || !examName.trim()}
                    onClick={async () => {
                      setErrMsg("");
                      try {
                        const bp = await onPlanBlueprint({
                          exam_name: examName.trim(),
                          allow_web_search: allowWebSearch,
                          extra_requirements: extraReq.trim(),
                        });
                        setBpDraft(bp);
                      } catch (err) {
                        setErrMsg(err instanceof Error ? err.message : "蓝图规划失败");
                      }
                    }}
                    className="px-5 py-2 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer disabled:opacity-50"
                  >
                    {busy ? "正在规划..." : "规划试卷蓝图 →"}
                  </button>
                </div>
              </div>
            )}

            {/* Tab 2：用户上传模拟样卷 / 真题双通道 + 离线题库包导入 */}
            {tab === "sample" && (
              <div className="space-y-3">
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setSampleMode("clone")}
                    className={`p-2.5 rounded-xl border text-left text-xs cursor-pointer transition ${
                      sampleMode === "clone"
                        ? "bg-indigo-50 border-indigo-400 text-indigo-900"
                        : "bg-white border-slate-200 text-slate-600"
                    }`}
                  >
                    <div className="font-bold">🎯 模仿样卷样式出新卷</div>
                    <div className="text-[11px] opacity-80 mt-0.5">提取你的样卷题型与风格，生成不重样新题</div>
                  </button>
                  <button
                    type="button"
                    onClick={() => setSampleMode("direct")}
                    className={`p-2.5 rounded-xl border text-left text-xs cursor-pointer transition ${
                      sampleMode === "direct"
                        ? "bg-indigo-50 border-indigo-400 text-indigo-900"
                        : "bg-white border-slate-200 text-slate-600"
                    }`}
                  >
                    <div className="font-bold">📥 直接导入原题在线考</div>
                    <div className="text-[11px] opacity-80 mt-0.5">直接把文件/文本里的原题导入线上做题或打印</div>
                  </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                  <input
                    type="text"
                    value={impTitle}
                    onChange={(e) => setImpTitle(e.target.value)}
                    placeholder="试卷或样卷名称（可选）"
                    className="md:col-span-2 rounded-xl border border-slate-200 px-3 py-2 text-xs"
                  />
                  {sampleMode === "direct" && (
                    <div className="flex items-center gap-1.5">
                      <input
                        type="number"
                        min={0}
                        max={300}
                        value={impMinutes}
                        onChange={(e) => setImpMinutes(Number(e.target.value))}
                        className="w-16 rounded-xl border border-slate-200 px-2 py-2 text-xs"
                      />
                      <span className="text-xs text-slate-500">分钟</span>
                      <select
                        value={impMode}
                        onChange={(e) => setImpMode(e.target.value as "exam" | "practice")}
                        className="rounded-xl border border-slate-200 px-2 py-2 text-xs bg-white"
                      >
                        <option value="exam">模考</option>
                        <option value="practice">刷题</option>
                      </select>
                    </div>
                  )}
                </div>

                <textarea
                  rows={4}
                  value={impText}
                  onChange={(e) => setImpText(e.target.value)}
                  placeholder="直接粘贴样卷或真题文本，或点击下方上传 PDF / Word / PPT / TXT / 试卷截图..."
                  className="w-full rounded-xl border border-slate-200 p-3 text-xs"
                />

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      ref={fileRef}
                      type="file"
                      accept=".txt,.md,.docx,.pdf,.pptx,.csv,.png,.jpg,.jpeg,.webp"
                      className="hidden"
                      onChange={(e) => setImpFile(e.target.files?.[0] || null)}
                    />
                    <button
                      type="button"
                      onClick={() => fileRef.current?.click()}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 bg-slate-50 hover:border-indigo-400 text-xs font-semibold text-slate-700 cursor-pointer"
                    >
                      <FileUp className="w-3.5 h-3.5 text-indigo-600" />
                      {impFile ? impFile.name : "上传样卷/截图 (.pdf/.docx/.png)"}
                    </button>

                    <input
                      ref={packRef}
                      type="file"
                      accept=".json"
                      className="hidden"
                      onChange={async (e) => {
                        const f = e.target.files?.[0];
                        e.target.value = "";
                        if (!f) return;
                        setErrMsg("");
                        try {
                          await onImportPack(f);
                        } catch (err) {
                          setErrMsg(err instanceof Error ? err.message : "题库包导入失败");
                        }
                      }}
                    />
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => packRef.current?.click()}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100 text-xs font-semibold cursor-pointer"
                    >
                      <PackageOpen className="w-3.5 h-3.5" /> 导入题库包 (.json)
                    </button>
                  </div>

                  <button
                    type="button"
                    disabled={busy || (!impText.trim() && !impFile)}
                    onClick={async () => {
                      setErrMsg("");
                      try {
                        if (sampleMode === "clone") {
                          if (!window.confirm("仿卷分析可能把样卷文字或图片发送给已配置的模型并产生费用。是否继续？")) return;
                          const bp = await onAnalyzeSample({
                            title: impTitle.trim() || "上传样卷",
                            raw_text: impText,
                            file: impFile,
                          });
                          setBpDraft(bp);
                        } else {
                          const vision = !!impFile && /\.(jpe?g|png|webp)$/i.test(impFile.name);
                          if (vision && !window.confirm("识图会将此图片发给已配置的识图模型，可能产生费用。仅本次允许？")) return;
                          await onImportExam({
                            allow_vision: vision,
                            title: impTitle.trim() || "导入真题模拟卷",
                            raw_text: impText,
                            exam_mode: impMode,
                            timer_minutes: impMinutes,
                            file: impFile,
                          });
                          setImpTitle("");
                          setImpText("");
                          setImpFile(null);
                        }
                      } catch (err) {
                        setErrMsg(err instanceof Error ? err.message : "处理失败");
                      }
                    }}
                    className="px-5 py-2 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer disabled:opacity-50"
                  >
                    {busy
                      ? "处理中..."
                      : sampleMode === "clone"
                      ? "提取样卷结构 →"
                      : "导入并生成模拟卷"}
                  </button>
                </div>
              </div>
            )}

            {/* Tab 3：精选模板 */}
            {tab === "templates" && (
              <div className="space-y-3">
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span>选好模板直接克隆一套独立新卷，不覆盖原题库</span>
                  <div className="inline-flex items-center gap-1 bg-slate-100 p-0.5 rounded-lg">
                    <button
                      type="button"
                      onClick={() => setTplMode("exam")}
                      className={`px-2 py-0.5 rounded-md text-[11px] font-bold cursor-pointer ${
                        tplMode === "exam" ? "bg-white text-indigo-600 shadow-xs" : "text-slate-500"
                      }`}
                    >
                      模拟考模式
                    </button>
                    <button
                      type="button"
                      onClick={() => setTplMode("practice")}
                      className={`px-2 py-0.5 rounded-md text-[11px] font-bold cursor-pointer ${
                        tplMode === "practice" ? "bg-white text-indigo-600 shadow-xs" : "text-slate-500"
                      }`}
                    >
                      刷题模式
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {templates.map((tpl) => (
                    <div
                      key={tpl.key}
                      className="rounded-xl border border-slate-200 p-3.5 flex flex-col justify-between gap-2.5 hover:border-indigo-300 transition bg-slate-50/50"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-bold text-slate-900 text-sm">{tpl.nav_label}</span>
                          <span className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 text-[10px] font-bold">
                            {tpl.badge}
                          </span>
                        </div>
                        <p className="text-xs text-slate-600 leading-relaxed">{tpl.description}</p>
                      </div>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => onCreateFromTemplate({ template_key: tpl.key, exam_mode: tplMode })}
                        className="w-full py-1.5 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer disabled:opacity-50"
                      >
                        {busy ? "创建中..." : "立即生成此卷"}
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Tab 4：一句话速成 */}
            {tab === "prompt" && (
              <div className="space-y-3">
                <textarea
                  rows={3}
                  value={promptText}
                  onChange={(e) => setPromptText(e.target.value)}
                  placeholder="例如：驾照科目一冲刺：60道单选，40道判断，45分钟，90分及格，模拟考"
                  className="w-full rounded-xl border border-slate-200 p-3 text-xs"
                />
                <div className="flex flex-wrap gap-1.5">
                  {[
                    "科目一错题专练：20道单选，10道判断，20分钟，90分及格",
                    "英语四级阅读听力：4道听力，1篇选词填空，4道阅读，40分钟，710分制",
                    "Python 算法面试：5道单选，2道代码，45分钟",
                  ].map((ex) => (
                    <button
                      key={ex}
                      type="button"
                      onClick={() => setPromptText(ex)}
                      className="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-indigo-50 text-[11px] text-slate-600 hover:text-indigo-700 cursor-pointer"
                    >
                      {ex}
                    </button>
                  ))}
                </div>
                <div className="flex justify-end">
                  <button
                    type="button"
                    disabled={busy || !promptText.trim()}
                    onClick={async () => {
                      await onCompilePrompt(promptText.trim());
                      setPromptText("");
                    }}
                    className="px-5 py-2 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer disabled:opacity-50"
                  >
                    {busy ? "编译出卷中..." : "生成学习工具"}
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
