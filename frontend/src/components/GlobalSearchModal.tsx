import { useEffect, useRef, useState } from "react";
import { ArrowRight, Loader2, Search, X } from "lucide-react";
import { api } from "../api";
import type { GlobalSearchResult, TabKey } from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  onNavigate: (tab: TabKey) => void;
}

const MODULE_BADGE_STYLE: Record<string, string> = {
  notes: "bg-indigo-50 text-indigo-700",
  wrong_questions: "bg-rose-50 text-rose-700",
  flashcards: "bg-amber-50 text-amber-700",
  inbox: "bg-sky-50 text-sky-700",
  radar: "bg-emerald-50 text-emerald-700",
  events: "bg-purple-50 text-purple-700",
  schedule: "bg-slate-100 text-slate-700",
};

/**
 * 阶段 4 全站 Ctrl+K 任意门搜索弹窗：
 * 打几个字就能同时搜遍笔记、错题、闪卡、暂存箱、雷达、大事和课表。
 */
export function GlobalSearchModal({ open, onClose, onNavigate }: Props) {
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState("all");
  const [results, setResults] = useState<GlobalSearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (open) {
      window.setTimeout(() => inputRef.current?.focus(), 40);
    } else {
      setQuery("");
      setResults([]);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const clean = query.trim();
    if (!clean) {
      setResults([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    const timer = window.setTimeout(async () => {
      try {
        const res = await api.globalSearch(clean, scope, 24);
        if (!cancelled) setResults(res.results);
      } catch {
        if (!cancelled) setResults([]);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query, scope, open]);

  if (!open) return null;

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-start justify-center pt-14 px-4"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-2xl bg-white rounded-2xl shadow-2xl border border-slate-200 overflow-hidden flex flex-col max-h-[78vh]"
      >
        {/* 顶部搜索输入栏 */}
        <div className="p-3.5 border-b border-slate-100 flex items-center gap-2.5">
          <Search className="w-5 h-5 text-indigo-600 shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && onClose()}
            placeholder="搜全站：输入关键词找笔记、错题、闪卡、暂存箱、雷达、大事或课程..."
            className="flex-1 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
          />
          {loading && <Loader2 className="w-4 h-4 animate-spin text-indigo-500 shrink-0" />}
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-600 cursor-pointer"
            aria-label="关闭搜索"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* 范围过滤条 */}
        <div className="px-3.5 py-2 bg-slate-50 border-b border-slate-100 flex flex-wrap gap-1.5 text-xs">
          {[
            { key: "all", label: "全部" },
            { key: "notes", label: "知识笔记" },
            { key: "wrongs", label: "错题本" },
            { key: "flashcards", label: "记忆闪卡" },
            { key: "inbox", label: "暂存箱" },
            { key: "radar", label: "情报雷达" },
            { key: "events", label: "大事日程" },
            { key: "schedule", label: "日程表" },
          ].map((s) => (
            <button
              key={s.key}
              type="button"
              onClick={() => setScope(s.key)}
              className={`px-2.5 py-1 rounded-lg font-medium cursor-pointer transition ${
                scope === s.key ? "bg-indigo-600 text-white" : "bg-white text-slate-600 border border-slate-200 hover:bg-slate-100"
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>

        {/* 搜索结果列表 */}
        <div className="flex-1 overflow-y-auto p-3 space-y-2">
          {!query.trim() ? (
            <div className="py-10 text-center text-xs text-slate-400 space-y-1">
              <div className="text-sm font-medium text-slate-600">全站任意门已就绪 ✨</div>
              <div>试试输入课程名、某个定理（如“中值定理”）、比赛名称或通知关键字</div>
            </div>
          ) : results.length === 0 && !loading ? (
            <div className="py-10 text-center text-xs text-slate-400">
              没有找到包含「{query}」的记录，换个短词试试看吧～
            </div>
          ) : (
            results.map((item, idx) => (
              <button
                key={`${item.module}-${item.record_id}-${idx}`}
                type="button"
                onClick={() => {
                  onNavigate(item.target_tab);
                  onClose();
                }}
                className="w-full text-left rounded-xl border border-slate-200/80 hover:border-indigo-300 hover:bg-indigo-50/30 p-3 transition flex items-start justify-between gap-3 cursor-pointer"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span
                      className={`text-[11px] font-semibold px-2 py-0.5 rounded-full ${
                        MODULE_BADGE_STYLE[item.module] || "bg-slate-100 text-slate-700"
                      }`}
                    >
                      {item.module_label}
                    </span>
                    <span className="text-sm font-semibold text-slate-900 truncate">{item.title}</span>
                  </div>
                  {item.snippet && <p className="text-xs text-slate-500 line-clamp-2">{item.snippet}</p>}
                  <div className="text-[11px] text-slate-400">{item.meta}</div>
                </div>
                <ArrowRight className="w-4 h-4 text-slate-300 shrink-0 mt-1" />
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
