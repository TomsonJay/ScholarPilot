import { useCallback, useEffect, useState } from "react";
import {
  Archive,
  BookOpen,
  CalendarPlus,
  Check,
  FileText,
  Link2,
  Search,
  Sparkles,
  Trash2,
} from "lucide-react";
import { api } from "../api";
import type { ExtractedEventDraft, InboxItem, RadarFetchEngine, SourceType } from "../types";

interface Props {
  onDataChanged: () => void;
}

const SOURCE_OPTIONS: Array<{ value: SourceType; label: string }> = [
  { value: "manual", label: "随手记" },
  { value: "competition", label: "竞赛通知" },
  { value: "policy", label: "学校政策" },
  { value: "wechat", label: "微信转存" },
  { value: "dingtalk", label: "钉钉转存" },
  { value: "study", label: "学习资料" },
];

const EXTRA_SOURCE_LABELS: Record<string, string> = {
  radar: "情报雷达",
  bot: "AI 助手记录",
  url: "网址摘录",
};

export function InboxPage({ onDataChanged }: Props) {
  const [items, setItems] = useState<InboxItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [archivedTab, setArchivedTab] = useState<"0" | "1">("0");
  const [searchQ, setSearchQ] = useState("");

  // 顶部录入表单状态（支持粘贴文本与丢网址自动抓双模式）
  const [inputMode, setInputMode] = useState<"text" | "url">("text");
  const [title, setTitle] = useState("");
  const [rawContent, setRawContent] = useState("");
  const [clipUrl, setClipUrl] = useState("");
  const [clipEngine, setClipEngine] = useState<RadarFetchEngine>("auto");
  const [sourceType, setSourceType] = useState<SourceType>("competition");
  const [submitting, setSubmitting] = useState(false);

  // 局部条目操作反馈状态
  const [analyzingId, setAnalyzingId] = useState<number | null>(null);
  const [promotedEventsMap, setPromotedEventsMap] = useState<Record<string, boolean>>({});
  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const fetchItems = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listInbox(archivedTab, searchQ);
      setItems(res.items);
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "加载收集箱失败" });
    } finally {
      setLoading(false);
    }
  }, [archivedTab, searchQ]);

  useEffect(() => {
    fetchItems();
  }, [fetchItems]);

  // 提交新收集箱条目（可选自动 AI 提炼）
  const handleCreate = async (autoAnalyze: boolean) => {
    if (!rawContent.trim()) return;
    setSubmitting(true);
    setToast(null);
    try {
      const res = await api.createInbox({
        title: title.trim(),
        raw_content: rawContent.trim(),
        source_type: sourceType,
        auto_analyze: autoAnalyze,
      });
      setTitle("");
      setRawContent("");
      setToast({
        type: "ok",
        text: res.notice || (autoAnalyze ? "AI 已完成提炼与时间节点提取！" : "原文已保存到收集箱！"),
      });
      await fetchItems();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "保存失败" });
    } finally {
      setSubmitting(false);
    }
  };

  // 提交网页链接自动抓取并可选 AI 提炼
  const handleClipUrl = async (autoAnalyze: boolean) => {
    if (!clipUrl.trim()) return;
    setSubmitting(true);
    setToast(null);
    try {
      const res = await api.clipInboxUrl({
        url: clipUrl.trim(),
        fetch_engine: clipEngine,
        auto_analyze: autoAnalyze,
        source_type: sourceType === "manual" ? "url" : sourceType,
      });
      setClipUrl("");
      setToast({
        type: "ok",
        text: res.notice || `已抓取网页正文（引擎：${res.engine_used}）并存入暂存箱！`,
      });
      await fetchItems();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "抓取网址失败" });
    } finally {
      setSubmitting(false);
    }
  };

  // 对已有条目手动触发或重新运行 AI 提炼
  const handleAnalyze = async (id: number) => {
    setAnalyzingId(id);
    setToast(null);
    try {
      await api.analyzeInbox(id);
      setToast({ type: "ok", text: "AI 提炼完成，要点和日期已更新！" });
      await fetchItems();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "AI 解析失败" });
    } finally {
      setAnalyzingId(null);
    }
  };

  // 把 AI 提取出的日期节点一键写入日程表
  const handlePromoteEvent = async (itemId: number, idx: number, ev: ExtractedEventDraft) => {
    const key = `${itemId}_${idx}`;
    try {
      await api.promoteInboxEvent(itemId, {
        title: ev.title,
        event_date: ev.event_date,
        category: ev.category,
        priority: ev.priority,
        description: ev.description || "",
      });
      setPromotedEventsMap((prev) => ({ ...prev, [key]: true }));
      setToast({ type: "ok", text: `已将《${ev.title}》加入日程与重大事件！` });
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "加入日程失败" });
    }
  };

  // 一键沉淀为 D 盘本地 Markdown 知识笔记
  const handlePromoteNote = async (itemId: number, source: SourceType) => {
    const domain =
      source === "competition" ? "competition" : source === "study" ? "exam" : "general";
    try {
      const res = await api.promoteInboxNote(itemId, domain);
      setToast({ type: "ok", text: `已沉淀为 Markdown 笔记：${res.file_path}` });
      await fetchItems();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "沉淀笔记失败" });
    }
  };

  const handleToggleArchive = async (item: InboxItem) => {
    await api.updateInbox(item.id, { is_archived: !item.is_archived });
    await fetchItems();
    onDataChanged();
  };

  const handleDelete = async (id: number) => {
    await api.deleteInbox(id);
    await fetchItems();
    onDataChanged();
  };

  return (
    <div className="space-y-5">
      {/* 1. 录入区 */}
      <section className="rounded-2xl bg-white border border-slate-200/80 p-4 md:p-5 shadow-2xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="font-semibold text-slate-900 text-base">丢进一条新信息</h2>
            <div className="flex items-center gap-1 bg-slate-100 p-0.5 rounded-xl text-xs">
              <button
                onClick={() => setInputMode("text")}
                className={`px-2.5 py-1 rounded-lg cursor-pointer ${
                  inputMode === "text" ? "bg-white text-indigo-700 font-semibold shadow-2xs" : "text-slate-600"
                }`}
              >
                粘贴文字
              </button>
              <button
                onClick={() => setInputMode("url")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg cursor-pointer ${
                  inputMode === "url" ? "bg-white text-indigo-700 font-semibold shadow-2xs" : "text-slate-600"
                }`}
              >
                <Link2 className="w-3.5 h-3.5" /> 丢网址自动抓
              </button>
            </div>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {SOURCE_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                onClick={() => setSourceType(opt.value)}
                className={`px-2.5 py-1 rounded-lg text-xs transition cursor-pointer ${
                  sourceType === opt.value
                    ? "bg-indigo-600 text-white font-medium"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        {inputMode === "text" ? (
          <>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="标题（可不填，AI 会帮你总结一个一目了然的标题）"
              className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />

            <textarea
              rows={4}
              value={rawContent}
              onChange={(e) => setRawContent(e.target.value)}
              placeholder="把竞赛通知全文、学校最新奖学金/保研政策、群聊长消息或课堂灵感直接粘贴到这里..."
              className="w-full rounded-xl border border-slate-200 bg-slate-50/60 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:bg-white"
            />

            <div className="flex flex-wrap items-center justify-end gap-2.5">
              <button
                onClick={() => handleCreate(false)}
                disabled={submitting || !rawContent.trim()}
                className="px-3.5 py-2 rounded-xl border border-slate-200 text-slate-700 text-sm font-medium hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
              >
                仅保存原文
              </button>
              <button
                onClick={() => handleCreate(true)}
                disabled={submitting || !rawContent.trim()}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
              >
                <Sparkles className="w-4 h-4" />
                {submitting ? "AI 提炼中..." : "保存并 AI 深度提炼"}
              </button>
            </div>
          </>
        ) : (
          <div className="space-y-3">
            <div className="flex flex-col sm:flex-row gap-2">
              <input
                type="url"
                value={clipUrl}
                onChange={(e) => setClipUrl(e.target.value)}
                placeholder="粘贴任意文章、学校公告或比赛章程网址（https://...），会自动抓取全文并清洗广告"
                className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <select
                value={clipEngine}
                onChange={(e) => setClipEngine(e.target.value as RadarFetchEngine)}
                className="rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-700 bg-white"
              >
                <option value="auto">智能双引擎（推荐）</option>
                <option value="fast">极速快眼</option>
                <option value="browser">透视浏览器（动态网页）</option>
              </select>
            </div>
            <div className="flex flex-wrap items-center justify-end gap-2.5">
              <button
                onClick={() => handleClipUrl(false)}
                disabled={submitting || !clipUrl.trim()}
                className="px-3.5 py-2 rounded-xl border border-slate-200 text-slate-700 text-sm font-medium hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
              >
                仅抓正文保存
              </button>
              <button
                onClick={() => handleClipUrl(true)}
                disabled={submitting || !clipUrl.trim()}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
              >
                <Sparkles className="w-4 h-4" />
                {submitting ? "抓取并 AI 提炼中..." : "一键吞咽网址并 AI 提炼"}
              </button>
            </div>
          </div>
        )}
      </section>

      {/* 操作提示条 */}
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

      {/* 2. 搜索与归档筛选栏 */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-1.5 bg-white p-1 rounded-xl border border-slate-200 w-fit">
          <button
            onClick={() => setArchivedTab("0")}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer ${
              archivedTab === "0" ? "bg-indigo-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            待处理 / 活跃
          </button>
          <button
            onClick={() => setArchivedTab("1")}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer ${
              archivedTab === "1" ? "bg-indigo-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            已归档
          </button>
        </div>

        <div className="relative w-full sm:w-72">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            placeholder="搜索标题、正文、摘要或标签..."
            className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-200 bg-white text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
        </div>
      </div>

      {/* 3. 条目卡片列表 */}
      {loading ? (
        <div className="py-12 text-center text-slate-400 text-sm">正在读取收集箱...</div>
      ) : items.length === 0 ? (
        <div className="rounded-2xl bg-white border border-dashed border-slate-300 py-14 text-center text-slate-400 text-sm">
          这里空空如也～把你看到的重要通知粘贴到上面吧！
        </div>
      ) : (
        <div className="space-y-4">
          {items.map((item) => {
            const sourceLabel =
              SOURCE_OPTIONS.find((s) => s.value === item.source_type)?.label ||
              EXTRA_SOURCE_LABELS[item.source_type] ||
              item.source_type;
            return (
              <article
                key={item.id}
                className="rounded-2xl bg-white border border-slate-200/80 p-4 md:p-5 shadow-2xs space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[11px] px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 font-medium">
                        {sourceLabel}
                      </span>
                      {item.ai_category && (
                        <span className="text-[11px] px-2 py-0.5 rounded-full bg-sky-50 text-sky-700 font-medium">
                          {item.ai_category}
                        </span>
                      )}
                      <span
                        className={`text-[11px] px-2 py-0.5 rounded-full font-medium ${
                          item.ai_status === "done"
                            ? "bg-emerald-50 text-emerald-700"
                            : item.ai_status === "failed"
                            ? "bg-rose-50 text-rose-700"
                            : "bg-slate-100 text-slate-500"
                        }`}
                      >
                        {item.ai_status === "done"
                          ? "AI 已提炼"
                          : item.ai_status === "failed"
                          ? "解析失败"
                          : "待 AI 提炼"}
                      </span>
                    </div>
                    <h3 className="text-base font-bold text-slate-900">{item.title}</h3>
                  </div>

                  <span className="text-xs text-slate-400">{item.created_at}</span>
                </div>

                {/* AI 总结与核心要点 */}
                {item.ai_summary && (
                  <div className="rounded-xl bg-slate-50 border border-slate-100 p-3.5 space-y-2">
                    <div className="text-xs font-semibold text-indigo-700">AI 人话解读</div>
                    <p className="text-sm text-slate-700 leading-relaxed">{item.ai_summary}</p>
                    {item.ai_key_points.length > 0 && (
                      <ul className="space-y-1 pt-1">
                        {item.ai_key_points.map((pt, i) => (
                          <li key={i} className="text-xs text-slate-600 flex items-start gap-1.5">
                            <span className="text-indigo-500 font-bold">•</span>
                            <span>{pt}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}

                {/* AI 提取出的时间节点，支持一键加入日程 */}
                {item.ai_extracted_events.length > 0 && (
                  <div className="space-y-2">
                    <div className="text-xs font-semibold text-slate-600">识别到的时间节点</div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {item.ai_extracted_events.map((ev, idx) => {
                        const doneKey = `${item.id}_${idx}`;
                        const added = promotedEventsMap[doneKey];
                        return (
                          <div
                            key={idx}
                            className="rounded-xl border border-amber-200/80 bg-amber-50/50 px-3 py-2 flex items-center justify-between gap-2"
                          >
                            <div className="min-w-0">
                              <div className="text-xs font-semibold text-slate-800 truncate">{ev.title}</div>
                              <div className="text-[11px] text-amber-800 mt-0.5">{ev.event_date}</div>
                            </div>
                            <button
                              onClick={() => handlePromoteEvent(item.id, idx, ev)}
                              disabled={added}
                              className={`shrink-0 inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium transition cursor-pointer ${
                                added
                                  ? "bg-emerald-100 text-emerald-700"
                                  : "bg-amber-600 text-white hover:bg-amber-700"
                              }`}
                            >
                              {added ? (
                                <>
                                  <Check className="w-3.5 h-3.5" /> 已加入
                                </>
                              ) : (
                                <>
                                  <CalendarPlus className="w-3.5 h-3.5" /> 加日程
                                </>
                              )}
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* 标签与折叠原文 */}
                <details className="text-xs text-slate-500">
                  <summary className="cursor-pointer hover:text-slate-700 select-none inline-flex items-center gap-1">
                    <FileText className="w-3.5 h-3.5" /> 查看原始全文
                  </summary>
                  <pre className="mt-2 whitespace-pre-wrap font-sans bg-slate-50 p-3 rounded-xl border border-slate-100 text-slate-600 leading-relaxed">
                    {item.raw_content}
                  </pre>
                </details>

                {item.tags.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {item.tags.map((t, i) => (
                      <span key={i} className="text-[11px] px-2 py-0.5 rounded-md bg-slate-100 text-slate-600">
                        #{t}
                      </span>
                    ))}
                  </div>
                )}

                {/* 底部操作栏 */}
                <div className="pt-2 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      onClick={() => handleAnalyze(item.id)}
                      disabled={analyzingId === item.id}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-medium cursor-pointer disabled:opacity-50"
                    >
                      <Sparkles className="w-3.5 h-3.5" />
                      {analyzingId === item.id ? "解析中..." : item.ai_status === "done" ? "重新 AI 整理" : "AI 整理"}
                    </button>

                    <button
                      onClick={() => handlePromoteNote(item.id, item.source_type)}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-50 text-emerald-700 hover:bg-emerald-100 text-xs font-medium cursor-pointer"
                    >
                      <BookOpen className="w-3.5 h-3.5" />
                      {item.promoted_to_note_path ? "再次导出 MD 笔记" : "沉淀为 MD 笔记"}
                    </button>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => handleToggleArchive(item)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-slate-500 hover:bg-slate-100 text-xs cursor-pointer"
                    >
                      <Archive className="w-3.5 h-3.5" />
                      {item.is_archived ? "取消归档" : "归档"}
                    </button>
                    <button
                      onClick={() => handleDelete(item.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-rose-500 hover:bg-rose-50 text-xs cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      删除
                    </button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
