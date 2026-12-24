import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  CheckCheck,
  Clock,
  ExternalLink,
  Eye,
  Inbox,
  Loader2,
  Pause,
  Play,
  Plus,
  Radar,
  RefreshCw,
  Rss,
  Search,
  Sparkles,
  Trash2,
  TrendingUp,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  RadarDiscoverSuggestion,
  RadarFetchEngine,
  RadarItem,
  RadarMonitorType,
  RadarScheduleType,
  RadarSource,
} from "../types";

interface Props {
  onDataChanged: () => void;
}

const MONITOR_TYPE_META: Record<
  RadarMonitorType,
  { label: string; badge: string; eli12: string; example: string }
> = {
  list: {
    label: "网页公告列表",
    badge: "bg-indigo-50 text-indigo-700",
    eli12: "适合盯「一排排新闻标题列表」的网站，只抓新发出来的公告条目（90% 的官网选这个就对了！）。",
    example: "例如：学校教务处通知栏、学院新闻列表、米游社公告区。",
  },
  page: {
    label: "单页正文变动",
    badge: "bg-sky-50 text-sky-700",
    eli12: "适合盯「只有一个固定页面」的内容，只要这页里的字变了就提醒你（不用管里面有没有新闻标题）。",
    example: "例如：原神官网首页大版本海报页、比赛官网日程表页、报名简章正文。",
  },
  rss: {
    label: "RSS 订阅源",
    badge: "bg-amber-50 text-amber-700",
    eli12: "只有当你拿到的网址是专门给订阅器看的 .xml / .rss 链接时才选它（普通网页别选这个）。",
    example: "例如：博客 RSS、GitHub Releases .atom、播客订阅地址。",
  },
  stock: {
    label: "A 股实时行情",
    badge: "bg-emerald-50 text-emerald-700",
    eli12: "专门看股票价格涨跌，涨跌超过你设定的百分比就发提醒。",
    example: "例如：600519（贵州茅台）、sh000001（上证指数）。",
  },
};

const ENGINE_LABELS: Record<RadarFetchEngine, string> = {
  auto: "自动判断（推荐）",
  fast: "普通秒抓",
  browser: "模拟浏览器（防拦截）",
};

// 网页类默认按天/周预设抓取频率；股票盯盘保留短间隔预设
const WEB_INTERVAL_PRESETS: Array<{ minutes: number; label: string }> = [
  { minutes: 720, label: "12 小时" },
  { minutes: 1440, label: "1 天" },
  { minutes: 4320, label: "3 天" },
  { minutes: 10080, label: "1 周" },
  { minutes: 20160, label: "2 周" },
];

const STOCK_INTERVAL_PRESETS: Array<{ minutes: number; label: string }> = [
  { minutes: 15, label: "15 分钟" },
  { minutes: 30, label: "30 分钟" },
  { minutes: 60, label: "1 小时" },
  { minutes: 720, label: "12 小时" },
  { minutes: 1440, label: "1 天" },
];

/** 前端同步规范化监控目标 URL（去除末尾斜杠、#锚点与域名大小写差异），用于识别重复源 */
function normalizeRadarUrl(raw: string, monitorType: RadarMonitorType = "list"): string {
  const trimmed = (raw || "").trim();
  if (!trimmed) return "";
  if (monitorType === "stock") {
    return Array.from(new Set(trimmed.split(/[,，\s]+/).map((s) => s.trim().toLowerCase()).filter(Boolean)))
      .sort()
      .join(",");
  }
  try {
    const u = new URL(trimmed);
    const cleanPath = u.pathname.replace(/\/+$/, "");
    return `${u.protocol.toLowerCase()}//${u.host.toLowerCase()}${cleanPath}${u.search}`;
  } catch {
    return trimmed.replace(/\/+$/, "").toLowerCase();
  }
}

export function RadarPage({ onDataChanged }: Props) {
  const [sources, setSources] = useState<RadarSource[]>([]);
  const [items, setItems] = useState<RadarItem[]>([]);
  const [scraplingReady, setScraplingReady] = useState(false);
  const [loading, setLoading] = useState(true);

  // 动态流筛选条件：all=全部（默认保留已读）| unread=仅未读 | read=仅已读
  const [filterSourceId, setFilterSourceId] = useState<number | undefined>(undefined);
  const [readState, setReadState] = useState<"all" | "unread" | "read">("all");
  const [showAdvancedFetch, setShowAdvancedFetch] = useState(false);

  // AI 一句话智能寻源状态
  const [discoverQuery, setDiscoverQuery] = useState("");
  const [discovering, setDiscovering] = useState(false);
  const [suggestions, setSuggestions] = useState<RadarDiscoverSuggestion[]>([]);

  // 单源操作状态与提示条
  const [checkingId, setCheckingId] = useState<number | null>(null);
  // 正在一键加入的规范化地址，防止首抓耗时期间连点触发重复请求
  const [addingUrl, setAddingUrl] = useState<string | null>(null);
  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // 新建 / 编辑监控源弹窗状态
  const [showModal, setShowModal] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [formName, setFormName] = useState("");
  const [formUrl, setFormUrl] = useState("");
  const [formType, setFormType] = useState<RadarMonitorType>("list");
  const [formEngine, setFormEngine] = useState<RadarFetchEngine>("auto");
  const [formSelector, setFormSelector] = useState("");
  const [formInclude, setFormInclude] = useState("");
  const [formExclude, setFormExclude] = useState("");
  const [formSchedType, setFormSchedType] = useState<RadarScheduleType>("interval");
  const [formInterval, setFormInterval] = useState(60);
  const [formDailyTimes, setFormDailyTimes] = useState<string[]>(["08:30", "18:00"]);
  const [newTimeInput, setNewTimeInput] = useState("12:30");
  const [formStockPct, setFormStockPct] = useState(1.5);
  const [formAutoInbox, setFormAutoInbox] = useState(true);
  const [formAutoPush, setFormAutoPush] = useState(true);
  const [formAiFilter, setFormAiFilter] = useState(true);
  const [savingSource, setSavingSource] = useState(false);

  // 试抓预览结果状态
  const [previewing, setPreviewing] = useState(false);
  const [previewResult, setPreviewResult] = useState<{
    engine_used: string;
    count: number;
    items: Array<{ title: string; item_url: string; published_at: string; raw_snippet: string }>;
  } | null>(null);

  // 1. 拉取预设、监控源与命中动态流
  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [presetRes, srcRes, itemRes] = await Promise.all([
        api.getRadarPresets(),
        api.listRadarSources(),
        api.listRadarItems(filterSourceId, readState),
      ]);
      setScraplingReady(presetRes.scrapling_available);
      setSources(srcRes.sources);
      setItems(itemRes.items);
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "加载情报雷达失败" });
    } finally {
      setLoading(false);
    }
  }, [filterSourceId, readState]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  // 2. 执行 AI 一句话智能寻源
  const handleDiscover = async (overrideQ?: string) => {
    const q = (overrideQ ?? discoverQuery).trim();
    if (!q) return;
    if (overrideQ) setDiscoverQuery(overrideQ);
    setDiscovering(true);
    setToast(null);
    try {
      const res = await api.discoverRadar(q);
      setSuggestions(res.suggestions);
      if (res.suggestions.length === 0) {
        setToast({ type: "err", text: "没搜到匹配的公开网页，你可以直接点右上角“手动添加监控源”填入链接。" });
      }
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "智能寻源失败" });
    } finally {
      setDiscovering(false);
    }
  };

  // 3. 把预设或 AI 推荐项一键加入雷达并建立初始基线（前端防连点 + 已存在拦截）
  const handleQuickAdd = async (item: {
    name: string;
    url: string;
    monitor_type: RadarMonitorType;
    fetch_engine: RadarFetchEngine;
    interval_minutes: number;
    keywords_include?: string;
    keywords_exclude?: string;
    stock_alert_pct?: number;
  }) => {
    const norm = normalizeRadarUrl(item.url, item.monitor_type);
    if (addingUrl === norm) return;
    const existing = sources.find((s) => normalizeRadarUrl(s.url, s.monitor_type) === norm);
    if (existing) {
      setToast({ type: "err", text: `《${existing.name}》已经在监控这个地址啦，不用重复添加！` });
      return;
    }

    setToast(null);
    setAddingUrl(norm);
    try {
      const res = await api.createRadarSource({
        name: item.name,
        url: item.url,
        monitor_type: item.monitor_type,
        fetch_engine: item.fetch_engine,
        keywords_include: item.keywords_include || "",
        keywords_exclude: item.keywords_exclude || "",
        schedule_type: "interval",
        interval_minutes: item.interval_minutes || 60,
        stock_alert_pct: item.stock_alert_pct ?? 0,
        auto_to_inbox: true,
        auto_push: true,
        use_ai_filter: true,
        is_enabled: true,
        check_now: true,
      });
      setToast({
        type: "ok",
        text: `已成功添加《${res.source.name}》并完成首次巡检！`,
      });
      await loadAll();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "添加监控源失败" });
    } finally {
      setAddingUrl(null);
    }
  };

  // 4. 打开新建或编辑弹窗
  const openCreateModal = () => {
    setEditingId(null);
    setFormName("");
    setFormUrl("");
    setFormType("list");
    setFormEngine("auto");
    setFormSelector("");
    setFormInclude("");
    setFormExclude("");
    setFormSchedType("interval");
    setFormInterval(1440);
    setFormDailyTimes(["08:30", "18:00"]);
    setFormStockPct(1.5);
    setFormAutoInbox(true);
    setFormAutoPush(true);
    setFormAiFilter(true);
    setShowAdvancedFetch(false);
    setPreviewResult(null);
    setShowModal(true);
  };

  const openEditModal = (src: RadarSource) => {
    setEditingId(src.id);
    setFormName(src.name);
    setFormUrl(src.url);
    setFormType(src.monitor_type);
    setFormEngine(src.fetch_engine);
    setFormSelector(src.css_selector || "");
    setFormInclude(src.keywords_include || "");
    setFormExclude(src.keywords_exclude || "");
    setFormSchedType(src.schedule_type);
    setFormInterval(src.interval_minutes || 1440);
    setFormDailyTimes(src.daily_times?.length ? src.daily_times : ["08:30", "18:00"]);
    setFormStockPct(src.stock_alert_pct ?? 0);
    setFormAutoInbox(src.auto_to_inbox);
    setFormAutoPush(src.auto_push);
    setFormAiFilter(src.use_ai_filter);
    setShowAdvancedFetch(Boolean(src.css_selector) || src.fetch_engine !== "auto");
    setPreviewResult(null);
    setShowModal(true);
  };

  // 5. 添加前试抓预览
  const handlePreview = async () => {
    if (!formUrl.trim()) return;
    setPreviewing(true);
    setPreviewResult(null);
    setToast(null);
    try {
      const res = await api.previewRadar({
        url: formUrl.trim(),
        monitor_type: formType,
        fetch_engine: formEngine,
        css_selector: formSelector.trim(),
      });
      setPreviewResult(res);
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "试抓失败" });
    } finally {
      setPreviewing(false);
    }
  };

  // 6. 保存新建或编辑后的监控源
  const handleSaveSource = async () => {
    if (!formName.trim() || !formUrl.trim()) return;
    setSavingSource(true);
    setToast(null);
    try {
      const payload = {
        name: formName.trim(),
        url: formUrl.trim(),
        monitor_type: formType,
        fetch_engine: formEngine,
        css_selector: formSelector.trim(),
        keywords_include: formInclude.trim(),
        keywords_exclude: formExclude.trim(),
        schedule_type: formSchedType,
        interval_minutes: Math.max(5, Number(formInterval) || 60),
        daily_times: formDailyTimes,
        stock_alert_pct: formType === "stock" ? Number(formStockPct) || 0 : 0,
        auto_to_inbox: formAutoInbox,
        auto_push: formAutoPush,
        use_ai_filter: formAiFilter,
      };
      if (editingId) {
        await api.updateRadarSource(editingId, payload);
        setToast({ type: "ok", text: "监控源与自主抓取周期已更新！" });
      } else {
        await api.createRadarSource({ ...payload, is_enabled: true, check_now: true });
        setToast({ type: "ok", text: "新监控源已上线并完成首次抓包！" });
      }
      setShowModal(false);
      await loadAll();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "保存失败" });
    } finally {
      setSavingSource(false);
    }
  };

  // 7. 立即巡检单个监控源
  const handleCheckNow = async (src: RadarSource) => {
    setCheckingId(src.id);
    setToast(null);
    try {
      const res = await api.checkRadarSourceNow(src.id);
      if (res.result.ok) {
        setToast({
          type: "ok",
          text:
            res.result.new_count > 0
              ? `《${src.name}》抓到 ${res.result.new_count} 条新动态！`
              : `《${src.name}》巡检完毕，暂无新变化。`,
        });
      } else {
        setToast({ type: "err", text: `《${src.name}》巡检异常：${res.result.error}` });
      }
      await loadAll();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "巡检失败" });
    } finally {
      setCheckingId(null);
    }
  };

  const handleToggleEnabled = async (src: RadarSource) => {
    await api.updateRadarSource(src.id, { is_enabled: !src.is_enabled });
    await loadAll();
    onDataChanged();
  };

  const handleDeleteSource = async (src: RadarSource) => {
    await api.deleteRadarSource(src.id);
    if (filterSourceId === src.id) setFilterSourceId(undefined);
    await loadAll();
    onDataChanged();
  };

  // 8. 格式化自主周期文本（支持周、天、小时、分钟清晰显示）
  const formatScheduleLabel = (src: RadarSource) => {
    if (src.schedule_type === "daily_times") {
      return `每天 ${src.daily_times.join(", ")}`;
    }
    const mins = src.interval_minutes;
    if (mins >= 10080 && mins % 10080 === 0) {
      return `每 ${mins / 10080} 周`;
    }
    if (mins >= 1440 && mins % 1440 === 0) {
      return `每 ${mins / 1440} 天`;
    }
    if (mins >= 60 && mins % 60 === 0) {
      return `每 ${mins / 60} 小时`;
    }
    return `每 ${mins} 分钟`;
  };

  return (
    <div className="space-y-5">
      {/* 1. AI 一句话智能寻源横幅 */}
      <section className="rounded-2xl bg-gradient-to-br from-indigo-600 via-indigo-600 to-sky-600 text-white p-5 shadow-sm space-y-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base md:text-lg font-bold flex items-center gap-2">
              <Radar className="w-5 h-5" /> 情报雷达 · 千里眼自动盯梢
            </h2>
            <p className="text-xs text-indigo-100 mt-0.5">
              说你想盯啥，AI 帮你找官网或 A 股行情，抓取周期完全由你说了算！
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={`text-[11px] px-2.5 py-1 rounded-full font-medium ${
                scraplingReady ? "bg-emerald-400/20 text-emerald-100 border border-emerald-300/30" : "bg-white/15 text-indigo-100"
              }`}
            >
              {scraplingReady ? "透视加强引擎已就绪" : "快眼模式就绪"}
            </span>
            <button
              onClick={openCreateModal}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white text-indigo-700 text-xs font-semibold hover:bg-indigo-50 cursor-pointer shadow-xs"
            >
              <Plus className="w-3.5 h-3.5" /> 手动添加监控
            </button>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row gap-2">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-indigo-200 absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={discoverQuery}
              onChange={(e) => setDiscoverQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleDiscover()}
              placeholder="输入任何你想自动追踪的主题、官网名称或股票代码，让 AI 帮你找地址..."
              className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-white/15 border border-white/25 text-white placeholder:text-indigo-200 text-sm focus:outline-none focus:bg-white/20"
            />
          </div>
          <button
            onClick={() => handleDiscover()}
            disabled={discovering || !discoverQuery.trim()}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-amber-400 text-slate-900 text-sm font-bold hover:bg-amber-300 disabled:opacity-60 cursor-pointer shrink-0"
          >
            {discovering ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
            {discovering ? "AI 寻源中..." : "让 AI 找网址"}
          </button>
        </div>

        {/* AI 寻源推荐卡片区 */}
        {suggestions.length > 0 && (
          <div className="pt-2 space-y-2">
            <div className="flex items-center justify-between text-xs text-indigo-100">
              <span>为你找到以下可直接盯梢的来源：</span>
              <button onClick={() => setSuggestions([])} className="hover:underline cursor-pointer">
                收起结果
              </button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {suggestions.map((sug, i) => {
                const normSug = normalizeRadarUrl(sug.url, sug.monitor_type);
                const alreadyAdded = sources.some((s) => normalizeRadarUrl(s.url, s.monitor_type) === normSug);
                const isAdding = addingUrl === normSug;
                return (
                  <div key={i} className="rounded-xl bg-white text-slate-800 p-3.5 space-y-2 shadow-xs">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-bold text-sm truncate">{sug.name}</div>
                        <div className="text-[11px] text-slate-400 truncate font-mono">{sug.url}</div>
                      </div>
                      <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium shrink-0 ${MONITOR_TYPE_META[sug.monitor_type].badge}`}>
                        {MONITOR_TYPE_META[sug.monitor_type].label}
                      </span>
                    </div>
                    <p className="text-xs text-slate-600 line-clamp-2">{sug.reason}</p>
                    <div className="flex items-center justify-between pt-1">
                      <span className="text-[11px] text-slate-400">
                        建议每 {sug.interval_minutes} 分钟 · {ENGINE_LABELS[sug.fetch_engine]}
                      </span>
                      {alreadyAdded ? (
                        <span className="px-3 py-1 rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-200 text-xs font-semibold">
                          ✓ 已在监控中
                        </span>
                      ) : (
                        <button
                          onClick={() => handleQuickAdd(sug)}
                          disabled={isAdding}
                          className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700 disabled:opacity-60 cursor-pointer"
                        >
                          {isAdding ? <Loader2 className="w-3 h-3 animate-spin" /> : null}
                          {isAdding ? "加入并巡检中..." : "一键加入雷达"}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>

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

      {/* 2. 主体两栏：左监控源清单 + 右最新情报动态流 */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* 左侧：我的监控源 */}
        <section className="lg:col-span-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-slate-900 text-sm flex items-center gap-1.5">
              <Activity className="w-4 h-4 text-indigo-600" /> 我的监控源（{sources.length}）
            </h3>
            {filterSourceId && (
              <button
                onClick={() => setFilterSourceId(undefined)}
                className="text-xs text-indigo-600 hover:underline cursor-pointer"
              >
                查看全部动态
              </button>
            )}
          </div>

          {loading ? (
            <div className="rounded-2xl bg-white border border-slate-200 p-8 text-center text-xs text-slate-400">
              正在加载监控源...
            </div>
          ) : sources.length === 0 ? (
            <div className="rounded-2xl bg-white border border-dashed border-slate-300 p-8 text-center text-xs text-slate-400 space-y-2">
              <p>还没有添加监控源哦～</p>
              <p>在上方让 AI 帮你搜一个官网，或点右上角「手动添加监控」直接填网址或股票！</p>
            </div>
          ) : (
            <div className="space-y-2.5">
              {sources.map((src) => {
                const selected = filterSourceId === src.id;
                const meta = MONITOR_TYPE_META[src.monitor_type];
                return (
                  <div
                    key={src.id}
                    onClick={() => setFilterSourceId(selected ? undefined : src.id)}
                    className={`rounded-2xl bg-white border p-3.5 space-y-2 transition cursor-pointer ${
                      selected ? "border-indigo-500 ring-2 ring-indigo-100" : "border-slate-200/80 hover:border-slate-300"
                    } ${!src.is_enabled ? "opacity-65" : ""}`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span
                            className={`w-2 h-2 rounded-full shrink-0 ${
                              !src.is_enabled
                                ? "bg-slate-300"
                                : src.last_status === "error"
                                ? "bg-rose-500"
                                : "bg-emerald-500"
                            }`}
                          />
                          <span className="font-bold text-sm text-slate-900 truncate">{src.name}</span>
                          {(src.unread_count || 0) > 0 && (
                            <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-rose-100 text-rose-700 font-semibold">
                              {src.unread_count} 新
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400 truncate font-mono mt-0.5">{src.url}</div>
                      </div>
                      <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium shrink-0 ${meta.badge}`}>
                        {meta.label}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                      <span className="inline-flex items-center gap-1 bg-slate-100 px-2 py-0.5 rounded-md">
                        <Clock className="w-3 h-3" /> {formatScheduleLabel(src)}
                      </span>
                      <span className="bg-slate-100 px-2 py-0.5 rounded-md">{ENGINE_LABELS[src.fetch_engine]}</span>
                      {src.last_checked_at && <span>上次：{src.last_checked_at.slice(5, 16)}</span>}
                    </div>

                    {src.last_status === "error" && src.last_error && (
                      <div className="text-[11px] text-rose-600 bg-rose-50 rounded-lg px-2.5 py-1">
                        上次异常：{src.last_error}
                      </div>
                    )}

                    <div className="flex items-center justify-end gap-1.5 pt-1" onClick={(e) => e.stopPropagation()}>
                      <button
                        onClick={() => handleCheckNow(src)}
                        disabled={checkingId === src.id}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-medium cursor-pointer"
                      >
                        <RefreshCw className={`w-3 h-3 ${checkingId === src.id ? "animate-spin" : ""}`} />
                        {checkingId === src.id ? "抓取中" : "立即抓一次"}
                      </button>
                      <button
                        onClick={() => openEditModal(src)}
                        className="px-2.5 py-1 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50 text-xs cursor-pointer"
                      >
                        改周期/设置
                      </button>
                      <button
                        onClick={() => handleToggleEnabled(src)}
                        className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-50 cursor-pointer"
                        title={src.is_enabled ? "暂停监控" : "恢复监控"}
                      >
                        {src.is_enabled ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                      </button>
                      <button
                        onClick={() => handleDeleteSource(src)}
                        className="p-1.5 rounded-lg border border-slate-200 text-slate-400 hover:text-rose-600 hover:bg-rose-50 cursor-pointer"
                        title="删除监控源"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* 右侧：最新情报动态流 */}
        <section className="lg:col-span-7 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-bold text-slate-900 text-sm flex items-center gap-1.5">
              <Rss className="w-4 h-4 text-sky-600" /> 捕获到的动态（{items.length}）
            </h3>
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex bg-slate-100 p-0.5 rounded-xl gap-0.5">
                {([
                  { key: "all", label: "全部" },
                  { key: "unread", label: "未读" },
                  { key: "read", label: "已读（已保留）" },
                ] as const).map((tab) => (
                  <button
                    key={tab.key}
                    onClick={() => setReadState(tab.key)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-medium cursor-pointer transition ${
                      readState === tab.key ? "bg-white text-indigo-700 shadow-2xs" : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
              <button
                onClick={async () => {
                  await api.markAllRadarRead(filterSourceId);
                  setToast({ type: "ok", text: "已全部标为已读（内容仍保留在列表中，你可随时查看或删除）" });
                  await loadAll();
                  onDataChanged();
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white border border-slate-200 text-slate-600 hover:bg-slate-50 text-xs cursor-pointer"
              >
                <CheckCheck className="w-3.5 h-3.5" /> 全部标已读
              </button>
              <button
                onClick={async () => {
                  if (!window.confirm("确定要删除所有【已读】的情报动态吗？未读消息和已存进暂存箱的内容不会受影响。")) return;
                  const res = await api.clearReadRadarItems(filterSourceId);
                  setToast({ type: "ok", text: res.deleted > 0 ? `已清理 ${res.deleted} 条已读动态` : "当前没有已读动态需要清理" });
                  await loadAll();
                  onDataChanged();
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white border border-slate-200 text-slate-500 hover:text-rose-600 hover:border-rose-200 text-xs cursor-pointer"
              >
                <Trash2 className="w-3.5 h-3.5" /> 清空已读
              </button>
            </div>
          </div>

          {items.length === 0 ? (
            <div className="rounded-2xl bg-white border border-dashed border-slate-300 p-10 text-center text-xs text-slate-400">
              暂无符合条件的情报动态，点左侧监控源上的「立即抓一次」试跑看看！
            </div>
          ) : (
            <div className="space-y-2.5">
              {items.map((it) => (
                <article
                  key={it.id}
                  className={`rounded-2xl bg-white border p-4 space-y-2 transition ${
                    it.is_read ? "border-slate-200/70 opacity-85" : "border-indigo-200 shadow-2xs"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {it.is_read ? (
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-500 font-medium">
                          已读
                        </span>
                      ) : (
                        <span className="w-2 h-2 rounded-full bg-indigo-600 shrink-0" />
                      )}
                      <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-medium">
                        {it.source_name}
                      </span>
                      {it.pushed && (
                        <span className="text-[11px] px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700">
                          已推送提醒
                        </span>
                      )}
                      {it.published_at && <span className="text-[11px] text-slate-400">{it.published_at}</span>}
                    </div>
                    <span className="text-[11px] text-slate-400 shrink-0">{it.created_at.slice(5, 16)}</span>
                  </div>

                  <h4 className="font-bold text-sm text-slate-900 leading-snug">{it.title}</h4>
                  {it.summary && it.summary !== it.title && (
                    <p className="text-xs text-slate-600 leading-relaxed bg-slate-50 rounded-xl p-2.5">{it.summary}</p>
                  )}

                  <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                    {!it.is_read ? (
                      <button
                        onClick={async () => {
                          await api.markRadarItemRead(it.id);
                          await loadAll();
                          onDataChanged();
                        }}
                        className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-indigo-600 cursor-pointer"
                      >
                        <Eye className="w-3.5 h-3.5" /> 标为已读
                      </button>
                    ) : (
                      <button
                        onClick={async () => {
                          await api.markRadarItemUnread(it.id);
                          await loadAll();
                          onDataChanged();
                        }}
                        className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-indigo-600 cursor-pointer"
                      >
                        恢复未读
                      </button>
                    )}
                    <button
                      onClick={async () => {
                        await api.deleteRadarItem(it.id);
                        setToast({ type: "ok", text: "已删除该条情报动态" });
                        await loadAll();
                        onDataChanged();
                      }}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-200 text-slate-400 hover:text-rose-600 hover:border-rose-200 text-xs cursor-pointer"
                      title="删除这条情报"
                    >
                      <Trash2 className="w-3.5 h-3.5" /> 删除
                    </button>
                    <button
                      onClick={async () => {
                        const res = await api.promoteRadarItemToInbox(it.id);
                        setToast({
                          type: "ok",
                          text: res.already_exists ? "这条情报之前已经存进暂存箱啦！" : "已转存进「消息暂存箱」，可以继续 AI 拆解或沉淀笔记！",
                        });
                        await loadAll();
                        onDataChanged();
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-medium cursor-pointer"
                    >
                      <Inbox className="w-3.5 h-3.5" /> {it.inbox_item_id ? "已在暂存箱" : "存进暂存箱"}
                    </button>
                    {it.item_url && (
                      <a
                        href={it.item_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50 text-xs"
                      >
                        原文 <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* 4. 新建 / 编辑监控源弹窗（含自主周期设置器与试抓预览） */}
      {showModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-2xl w-full max-h-[90vh] overflow-y-auto p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900 text-base">
                {editingId ? "调整监控源与抓取周期" : "添加新的情报监控源"}
              </h3>
              <button onClick={() => setShowModal(false)} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3 text-sm">
              {/* 监控模式选择 + 大白话说明 */}
              <div className="space-y-2">
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  {(["list", "page", "rss", "stock"] as RadarMonitorType[]).map((t) => (
                    <button
                      key={t}
                      type="button"
                      onClick={() => setFormType(t)}
                      className={`py-2 px-2.5 rounded-xl text-xs font-medium border cursor-pointer transition ${
                        formType === t
                          ? "bg-indigo-600 text-white border-indigo-600"
                          : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100"
                      }`}
                    >
                      {t === "stock" && <TrendingUp className="w-3.5 h-3.5 inline mr-1" />}
                      {MONITOR_TYPE_META[t].label}
                    </button>
                  ))}
                </div>
                <div className="rounded-xl bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-900 space-y-0.5">
                  <div>
                    <strong>💡 这是干嘛的：</strong>
                    {MONITOR_TYPE_META[formType].eli12}
                  </div>
                  <div className="text-[11px] text-amber-800">{MONITOR_TYPE_META[formType].example}</div>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label className="block text-xs text-slate-500">
                  监控名称
                  <input
                    type="text"
                    value={formName}
                    onChange={(e) => setFormName(e.target.value)}
                    placeholder={formType === "stock" ? "例如：自选股票盯盘" : "例如：学院通知公告栏"}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>

                <label className="block text-xs text-slate-500">
                  {formType === "stock" ? "股票名称或代码（逗号分隔）" : "目标网址（URL）"}
                  <input
                    type="text"
                    value={formUrl}
                    onChange={(e) => setFormUrl(e.target.value)}
                    placeholder={formType === "stock" ? "输入股票简称或 6 位代码，如 600000" : "https://example.edu.cn/notices"}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
              </div>

              {formType !== "stock" ? (
                <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 overflow-hidden">
                  <button
                    type="button"
                    onClick={() => setShowAdvancedFetch((v) => !v)}
                    className="w-full px-3.5 py-2.5 flex items-center justify-between text-xs font-semibold text-slate-600 hover:bg-slate-100/70 cursor-pointer"
                  >
                    <span>🔧 高级抓包设置（新手不用管，默认自动帮你挑最好的方式）</span>
                    <span className="text-indigo-600">{showAdvancedFetch ? "收起 ▴" : "展开查看 ▾"}</span>
                  </button>
                  {showAdvancedFetch && (
                    <div className="p-3.5 pt-1 border-t border-slate-200/70 space-y-3">
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <label className="block text-xs text-slate-600">
                          用什么方式抓这个网页
                          <select
                            value={formEngine}
                            onChange={(e) => setFormEngine(e.target.value as RadarFetchEngine)}
                            className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800 bg-white"
                          >
                            <option value="auto">自动判断（推荐 · 抓不动时自动换模拟浏览器）</option>
                            <option value="fast">普通秒抓（适合文字型学校官网）</option>
                            <option value="browser">模拟浏览器（适合米游社等动态加载网页）</option>
                          </select>
                        </label>
                        <label className="block text-xs text-slate-600">
                          只盯网页里的某一小块（不懂请留空）
                          <input
                            type="text"
                            value={formSelector}
                            onChange={(e) => setFormSelector(e.target.value)}
                            placeholder="留空会自动识别正文，写代码的人才填这个"
                            className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800 bg-white"
                          />
                        </label>
                      </div>
                      <p className="text-[11px] text-slate-500">
                        💡 说明：绝大多数网站保持「自动判断」+「留空」就能正常抓；只有某些网站抓到空内容时，才把方式改成「模拟浏览器」。
                      </p>
                    </div>
                  )}
                </div>
              ) : (
                <label className="block text-xs text-slate-500">
                  涨跌幅预警阈值（% · 填 0 表示每次巡检都播报，填 2 表示涨跌超 ±2% 才警报）
                  <input
                    type="number"
                    step="0.5"
                    min="0"
                    max="20"
                    value={formStockPct}
                    onChange={(e) => setFormStockPct(Number(e.target.value))}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
              )}

              {/* 自主抓取周期设置器 */}
              <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3.5 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-bold text-slate-800">⏰ 自主设置抓取周期</span>
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      onClick={() => setFormSchedType("interval")}
                      className={`px-2.5 py-1 rounded-lg text-xs cursor-pointer ${
                        formSchedType === "interval" ? "bg-indigo-600 text-white" : "bg-white text-slate-600 border border-slate-200"
                      }`}
                    >
                      按固定间隔
                    </button>
                    <button
                      type="button"
                      onClick={() => setFormSchedType("daily_times")}
                      className={`px-2.5 py-1 rounded-lg text-xs cursor-pointer ${
                        formSchedType === "daily_times" ? "bg-indigo-600 text-white" : "bg-white text-slate-600 border border-slate-200"
                      }`}
                    >
                      每天固定时间点
                    </button>
                  </div>
                </div>

                {formSchedType === "interval" ? (
                  <div className="space-y-2.5">
                    <div className="flex flex-wrap gap-1.5">
                      {(formType === "stock" ? STOCK_INTERVAL_PRESETS : WEB_INTERVAL_PRESETS).map((preset) => (
                        <button
                          key={preset.minutes}
                          type="button"
                          onClick={() => setFormInterval(preset.minutes)}
                          className={`px-2.5 py-1 rounded-lg text-xs cursor-pointer ${
                            formInterval === preset.minutes
                              ? "bg-indigo-100 text-indigo-700 font-semibold"
                              : "bg-white text-slate-600 border border-slate-200"
                          }`}
                        >
                          {preset.label}
                        </button>
                      ))}
                    </div>
                    {formType === "stock" ? (
                      <label className="flex items-center gap-2 text-xs text-slate-600">
                        自定义间隔（最低 5 分钟）：
                        <input
                          type="number"
                          min={5}
                          max={129600}
                          value={formInterval}
                          onChange={(e) => setFormInterval(Number(e.target.value))}
                          className="w-24 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs"
                        />
                        分钟看一次行情
                      </label>
                    ) : (
                      <label className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                        自定义间隔（支持小数，如 0.5 天 = 12 小时）：
                        <input
                          type="number"
                          step="0.5"
                          min={0.5}
                          max={90}
                          value={Number((formInterval / 1440).toFixed(2))}
                          onChange={(e) => {
                            const days = Math.max(0.5, Math.min(90, Number(e.target.value) || 1));
                            setFormInterval(Math.round(days * 1440));
                          }}
                          className="w-24 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs"
                        />
                        <span>天抓一次（约 {formInterval >= 1440 ? `${(formInterval / 1440).toFixed(1).replace(/\.0$/, "")} 天` : `${Math.round(formInterval / 60)} 小时`}）</span>
                      </label>
                    )}
                  </div>
                ) : (
                  <div className="space-y-2">
                    <div className="flex flex-wrap gap-1.5">
                      {formDailyTimes.map((t) => (
                        <span
                          key={t}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-100 text-indigo-800 text-xs font-medium"
                        >
                          {t}
                          <button
                            type="button"
                            onClick={() => setFormDailyTimes(formDailyTimes.filter((x) => x !== t))}
                            className="hover:text-rose-600 cursor-pointer"
                          >
                            ×
                          </button>
                        </span>
                      ))}
                    </div>
                    <div className="flex items-center gap-2">
                      <input
                        type="time"
                        value={newTimeInput}
                        onChange={(e) => setNewTimeInput(e.target.value)}
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs"
                      />
                      <button
                        type="button"
                        onClick={() => {
                          if (newTimeInput && !formDailyTimes.includes(newTimeInput)) {
                            setFormDailyTimes([...formDailyTimes, newTimeInput].sort());
                          }
                        }}
                        className="px-2.5 py-1 rounded-lg bg-white border border-slate-200 text-xs text-indigo-700 hover:bg-indigo-50 cursor-pointer"
                      >
                        + 添加时间点
                      </button>
                    </div>
                  </div>
                )}
              </div>

              {formType !== "stock" && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <label className="block text-xs text-slate-500">
                    只看包含这些词（逗号分隔，留空全放行）
                    <input
                      type="text"
                      value={formInclude}
                      onChange={(e) => setFormInclude(e.target.value)}
                      placeholder="奖学金, 竞赛, 通知"
                      className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                    />
                  </label>
                  <label className="block text-xs text-slate-500">
                    自动屏蔽这些废话词（逗号分隔）
                    <input
                      type="text"
                      value={formExclude}
                      onChange={(e) => setFormExclude(e.target.value)}
                      placeholder="招标, 停水, 食堂"
                      className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                    />
                  </label>
                </div>
              )}

              <div className="flex flex-wrap gap-4 text-xs text-slate-700 pt-1">
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input type="checkbox" checked={formAutoInbox} onChange={(e) => setFormAutoInbox(e.target.checked)} />
                  新动态自动存进暂存箱
                </label>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input type="checkbox" checked={formAutoPush} onChange={(e) => setFormAutoPush(e.target.checked)} />
                  命中后立刻微信/通道推送
                </label>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input type="checkbox" checked={formAiFilter} onChange={(e) => setFormAiFilter(e.target.checked)} />
                  启用 AI 人话摘要与相关度筛选
                </label>
              </div>

              {/* 试抓预览结果区 */}
              {previewResult && (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3 space-y-1.5">
                  <div className="text-xs font-semibold text-emerald-800">
                    试抓成功（引擎：{previewResult.engine_used} · 提取到 {previewResult.count} 条）
                  </div>
                  <div className="max-h-40 overflow-y-auto space-y-1 text-xs text-slate-700">
                    {previewResult.items.slice(0, 6).map((it, idx) => (
                      <div key={idx} className="truncate">
                        {idx + 1}. {it.title}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
              <button
                type="button"
                onClick={handlePreview}
                disabled={previewing || !formUrl.trim()}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-indigo-200 bg-indigo-50 text-indigo-700 text-xs font-medium hover:bg-indigo-100 disabled:opacity-50 cursor-pointer"
              >
                {previewing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
                先试抓预览
              </button>

              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setShowModal(false)}
                  className="px-4 py-2 rounded-xl border border-slate-200 text-sm cursor-pointer"
                >
                  取消
                </button>
                <button
                  type="button"
                  onClick={handleSaveSource}
                  disabled={savingSource || !formName.trim() || !formUrl.trim()}
                  className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
                >
                  {savingSource ? "保存并首抓中..." : "保存监控源"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
