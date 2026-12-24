import { useCallback, useEffect, useState } from "react";
import {
  Bell,
  BellRing,
  BookOpen,
  Bot,
  CalendarDays,
  ChevronLeft,
  Clock,
  GraduationCap,
  HelpCircle,
  Inbox,
  LayoutDashboard,
  LogOut,
  Menu,
  Pin,
  Radar,
  Search,
  Settings,
  Sparkles,
  Star,
  Target,
  Timer,
  TrendingUp,
  WifiOff,
  X,
  Zap,
} from "lucide-react";
import { api } from "./api";
import { GlobalSearchModal } from "./components/GlobalSearchModal";
import { LockScreen } from "./components/LockScreen";
import { OnboardingTour } from "./components/OnboardingTour";
import { BotPage } from "./pages/BotPage";
import { DashboardPage } from "./pages/DashboardPage";
import { EventsPage } from "./pages/EventsPage";
import { FlashcardsPage } from "./pages/FlashcardsPage";
import { FocusPage } from "./pages/FocusPage";
import { InboxPage } from "./pages/InboxPage";
import { NotesPage } from "./pages/NotesPage";
import { RadarPage } from "./pages/RadarPage";
import { SchedulePage } from "./pages/SchedulePage";
import { ScoresPage } from "./pages/ScoresPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SpacesPage } from "./pages/SpacesPage";
import { StudyPage } from "./pages/StudyPage";
import { Cat } from "./components/StudyHome";
import type { DashboardData, TabKey } from "./types";

interface NavItem {
  key: TabKey;
  label: string;
  shortLabel: string;
  group: "daily" | "study" | "system";
  icon: typeof LayoutDashboard;
}

// 全站 12 个模块导航配置（采用 ELI12 清爽大白话命名）
const NAV_ITEMS: NavItem[] = [
  { key: "dashboard", label: "今日概览", shortLabel: "今日", group: "daily", icon: LayoutDashboard },
  { key: "inbox", label: "消息暂存箱", shortLabel: "消息箱", group: "daily", icon: Inbox },
  { key: "schedule", label: "日程表", shortLabel: "日程", group: "daily", icon: Clock },
  { key: "events", label: "大事与截止日", shortLabel: "大事", group: "daily", icon: CalendarDays },
  { key: "radar", label: "情报雷达", shortLabel: "雷达", group: "daily", icon: Radar },
  { key: "bot", label: "AI 助手与推送", shortLabel: "助手", group: "daily", icon: Bot },
  { key: "studio", label: "学习画布", shortLabel: "备卷", group: "study", icon: Sparkles },
  { key: "notes", label: "知识笔记", shortLabel: "笔记", group: "study", icon: BookOpen },
  { key: "spaces", label: "备考与备赛", shortLabel: "闯关", group: "study", icon: Target },
  { key: "flashcards", label: "记忆闪卡", shortLabel: "闪卡", group: "study", icon: Zap },
  { key: "focus", label: "排期与专注", shortLabel: "专注", group: "study", icon: Timer },
  { key: "scores", label: "成绩趋势", shortLabel: "成绩", group: "study", icon: TrendingUp },
  { key: "settings", label: "AI 引擎与设置", shortLabel: "设置", group: "system", icon: Settings },
];

// 手机端底部可自选置顶的常用功能配置（支持在左侧抽屉里用星标自由替换，最多 4 项）
const MOBILE_PINNED_STORAGE_KEY = "sp_mobile_pinned_tabs_v1";
const MOBILE_DOCK_MIN_STORAGE_KEY = "sp_mobile_dock_min_v1";
const DEFAULT_MOBILE_PINNED_TABS: TabKey[] = ["dashboard", "schedule", "studio", "flashcards"];
const MAX_MOBILE_PINNED = 4;

// 从本地存储读取用户自定义的底部置顶快捷功能，非法值自动回退默认列表
function loadPinnedTabs(): TabKey[] {
  if (typeof window === "undefined") return DEFAULT_MOBILE_PINNED_TABS;
  try {
    const raw = localStorage.getItem(MOBILE_PINNED_STORAGE_KEY);
    if (!raw) return DEFAULT_MOBILE_PINNED_TABS;
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return DEFAULT_MOBILE_PINNED_TABS;
    const validKeys = new Set<TabKey>(NAV_ITEMS.map((i) => i.key));
    const filtered = parsed.filter((k): k is TabKey => typeof k === "string" && validKeys.has(k as TabKey));
    return filtered.slice(0, MAX_MOBILE_PINNED);
  } catch {
    return DEFAULT_MOBILE_PINNED_TABS;
  }
}

// 记录用户是否已看过首次进入的交互式预览教程
const ONBOARDING_STORAGE_KEY = "sp_onboarding_seen_v1";

export default function App() {
  // 支持通过 ?tab=bot 等直达链接（如手机扫码添加到主屏幕的机器人专属图标）打开对应页面
  const [paperId,setPaperId]=useState<number>();
  const [activeTab, setActiveTab] = useState<TabKey>(() => {
    if (typeof window === "undefined") return "dashboard";
    const tabParam = new URLSearchParams(window.location.search).get("tab");
    const validKeys = new Set<TabKey>(NAV_ITEMS.map((i) => i.key));
    return tabParam && validKeys.has(tabParam as TabKey) ? (tabParam as TabKey) : "dashboard";
  });
  // 手机端左侧滑出抽屉开关
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  // 手机端底部置顶快捷功能列表（最多 4 个）
  const [pinnedTabs, setPinnedTabs] = useState<TabKey[]>(loadPinnedTabs);
  // 是否收起底部快捷浮栏，仅保留左下角“≡”特殊呼出键（纯方案一全屏模式）
  const [mobileDockMinimized, setMobileDockMinimized] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    return localStorage.getItem(MOBILE_DOCK_MIN_STORAGE_KEY) === "1";
  });
  // 左侧抽屉内星标置顶提示文案
  const [pinTip, setPinTip] = useState<string | null>(null);
  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [showTour, setShowTour] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    return !localStorage.getItem(ONBOARDING_STORAGE_KEY);
  });
  const [notifPermission, setNotifPermission] = useState<string>(() =>
    typeof window !== "undefined" && "Notification" in window ? Notification.permission : "unsupported"
  );
  const [alertBanner, setAlertBanner] = useState<string | null>(null);

  // 外网访问鉴权门禁状态：首屏先查 /api/auth/status，避免未解锁时误触发业务请求
  const [authChecked, setAuthChecked] = useState(false);
  const [authLocked, setAuthLocked] = useState(false);
  const [authEnabled, setAuthEnabled] = useState(false);
  const [isLocalAccess, setIsLocalAccess] = useState(true);
  const [authAppTitle, setAuthAppTitle] = useState("ScholarPilot 学业副驾驶");
  // 阶段 4：全站 Ctrl+K 搜索弹窗与断网离线状态监测
  const [searchOpen, setSearchOpen] = useState(false);
  const [isOffline, setIsOffline] = useState<boolean>(() =>
    typeof navigator !== "undefined" ? !navigator.onLine : false
  );

  const refreshDashboard = useCallback(async () => {
    try {
      const data = await api.getDashboard();
      setDashboard(data);
    } catch {
      // 网络瞬时波动时静默保留旧状态
    }
  }, []);

  // 启动时检查是否需要输入口令解锁，并监听全局 401 锁屏事件
  const checkAuthAndLoad = useCallback(async () => {
    try {
      const status = await api.getAuthStatus();
      setAuthEnabled(status.auth_enabled);
      setIsLocalAccess(status.is_local);
      setAuthAppTitle(status.app_title || "ScholarPilot 学业副驾驶");
      if (status.auth_required && !status.authenticated) {
        setAuthLocked(true);
      } else {
        setAuthLocked(false);
        await refreshDashboard();
      }
    } catch {
      // 后端刚启动瞬间若网络未就绪，先允许进入由后续请求再判定
      await refreshDashboard();
    } finally {
      setAuthChecked(true);
    }
  }, [refreshDashboard]);

  useEffect(() => {
    checkAuthAndLoad();
  }, [checkAuthAndLoad]);

  useEffect(() => {
    const onAuthRequired = () => {
      setAuthLocked(true);
      setAuthEnabled(true);
    };
    window.addEventListener("sp:auth-required", onAuthRequired);
    return () => window.removeEventListener("sp:auth-required", onAuthRequired);
  }, []);

  // 阶段 4：监听全局 Ctrl+K / Cmd+K 呼出全站任意门搜索，以及浏览器联网/断网状态
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((prev) => !prev);
      }
    };
    const onOffline = () => setIsOffline(true);
    const onOnline = () => setIsOffline(false);
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("offline", onOffline);
    window.addEventListener("online", onOnline);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("online", onOnline);
    };
  }, []);

  // 打开左侧抽屉时锁定底层页面滚动，保证只在抽屉内部上下滑动
  useEffect(() => {
    if (!mobileDrawerOpen) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prevOverflow;
    };
  }, [mobileDrawerOpen]);

  const handleSwitchTab = (tab: TabKey) => {
    if (document.querySelector("[data-unsaved-study]") && !window.confirm("有未保存的答案。确定离开并放弃修改？")) return;
    setPaperId(undefined);
    setActiveTab(tab);
    setMobileDrawerOpen(false);
    setPinTip(null);
    refreshDashboard();
  };

  // 切换某个功能是否置顶到底部快捷浮栏（最多保留 4 个）
  const handleTogglePinTab = (tab: TabKey) => {
    setPinnedTabs((prev) => {
      let next: TabKey[];
      if (prev.includes(tab)) {
        next = prev.filter((k) => k !== tab);
        setPinTip(null);
      } else {
        if (prev.length >= MAX_MOBILE_PINNED) {
          setPinTip(`最多置顶 ${MAX_MOBILE_PINNED} 个常用功能，请先点掉一颗 ★ 再添加`);
          return prev;
        }
        next = [...prev, tab];
        setPinTip(null);
      }
      localStorage.setItem(MOBILE_PINNED_STORAGE_KEY, JSON.stringify(next));
      return next;
    });
  };

  // 切换底部快捷浮栏的展开 / 收起状态（收起后进入纯左栏全屏模式）
  const handleToggleDockMinimized = (nextVal: boolean) => {
    setMobileDockMinimized(nextVal);
    localStorage.setItem(MOBILE_DOCK_MIN_STORAGE_KEY, nextVal ? "1" : "0");
  };

  const handleCloseTour = () => {
    setShowTour(false);
    localStorage.setItem(ONBOARDING_STORAGE_KEY, "1");
  };

  const handleSeedDemoFromTour = async () => {
    await api.seedDemoData();
    await refreshDashboard();
  };

  const requestNotificationPermission = async () => {
    if (!("Notification" in window)) {
      setAlertBanner("当前浏览器不支持系统弹窗通知，但页内提醒横幅依然会正常为你提示。");
      return;
    }
    const res = await Notification.requestPermission();
    setNotifPermission(res);
    if (res === "granted") {
      new Notification("ScholarPilot 日程提醒已开启", {
        body: "上课和重要日程开始前我会准时提醒你～",
      });
    }
  };

  // 全局上课与带时分日程提醒轮询器：每 30 秒检查一次今日待办事项
  useEffect(() => {
    if (!dashboard) return;

    const checkUpcomingClass = () => {
      const now = new Date();
      const nowMinutes = now.getHours() * 60 + now.getMinutes();
      // 使用本地年月日拼接键，避免凌晨 UTC+8 转 ISO 字符串跨天偏差
      const todayStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(
        now.getDate()
      ).padStart(2, "0")}`;
      const lead = dashboard.reminder_minutes_before ?? 15;

      for (const course of dashboard.today_courses) {
        const [hh, mm] = course.start_time.split(":").map(Number);
        if (Number.isNaN(hh) || Number.isNaN(mm)) continue;
        const startMinutes = hh * 60 + mm;
        const diff = startMinutes - nowMinutes;

        if (diff >= 0 && diff <= lead) {
          const storageKey = `sp_reminded_${todayStr}_${course.id}`;
          if (localStorage.getItem(storageKey)) continue;
          localStorage.setItem(storageKey, "1");

          const msg = `还有 ${diff} 分钟上课：《${course.name}》（${course.start_time} · ${course.location || "教室待补充"}）`;
          setAlertBanner(msg);
          if ("Notification" in window && Notification.permission === "granted") {
            new Notification("⏰ 准备上课啦！", { body: msg });
          }
        }
      }

      // 同时检查今日带具体时分的未完成日程事件
      for (const ev of dashboard.today_events || []) {
        if (ev.status !== "todo" || !ev.event_time) continue;
        const [hh, mm] = ev.event_time.split(":").map(Number);
        if (Number.isNaN(hh) || Number.isNaN(mm)) continue;
        const startMinutes = hh * 60 + mm;
        const diff = startMinutes - nowMinutes;

        if (diff >= 0 && diff <= lead) {
          const storageKey = `sp_reminded_ev_${todayStr}_${ev.id}`;
          if (localStorage.getItem(storageKey)) continue;
          localStorage.setItem(storageKey, "1");

          const msg = `还有 ${diff} 分钟开始日程：《${ev.title}》（${ev.event_time}）`;
          setAlertBanner(msg);
          if ("Notification" in window && Notification.permission === "granted") {
            new Notification("⏰ 日程即将开始！", { body: msg });
          }
        }
      }
    };

    checkUpcomingClass();
    const timer = window.setInterval(checkUpcomingClass, 30000);
    return () => window.clearInterval(timer);
  }, [dashboard]);

  const handleLockSession = async () => {
    await api.logout();
    setAuthLocked(true);
  };

  // 渲染左侧边栏分组（桌面端固定侧栏 + 手机端左侧抽屉共用，手机端额外展示星标置顶按钮）
  const renderNavGroup = (groupKey: NavItem["group"], heading: string, withPinControl = false) => {
    const list = NAV_ITEMS.filter((i) => i.group === groupKey);
    return (
      <div className="space-y-1">
        <div className="px-3.5 pt-2 pb-1 text-[11px] font-semibold text-slate-400 tracking-wide">{heading}</div>
        {list.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.key;
          const isPinned = pinnedTabs.includes(item.key);
          return (
            <div key={item.key} className="flex items-center gap-1">
              <button
                onClick={() => handleSwitchTab(item.key)}
                className={`flex-1 min-w-0 flex items-center gap-3 px-3.5 py-2.5 md:py-2 rounded-xl text-sm font-medium transition-all cursor-pointer ${
                  active
                    ? "bg-[#DCEEFF] text-[#184F8B] font-semibold"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                <Icon className={`w-4 h-4 shrink-0 ${active ? "text-indigo-600" : "text-slate-400"}`} />
                <span className="truncate">{item.label}</span>
                {item.key === "events" && (dashboard?.stats.urgent_events_count || 0) > 0 && (
                  <span className="ml-auto text-xs px-2 py-0.5 rounded-full bg-rose-100 text-rose-600 font-semibold shrink-0">
                    {dashboard?.stats.urgent_events_count}
                  </span>
                )}
                {item.key === "radar" && (dashboard?.stats.unread_radar_count || 0) > 0 && (
                  <span className="ml-auto text-xs px-2 py-0.5 rounded-full bg-sky-100 text-sky-700 font-semibold shrink-0">
                    {dashboard?.stats.unread_radar_count}
                  </span>
                )}
                {item.key === "flashcards" && (dashboard?.stats.due_cards_count || 0) > 0 && (
                  <span className="ml-auto text-xs px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-700 font-semibold shrink-0">
                    {dashboard?.stats.due_cards_count}
                  </span>
                )}
              </button>
              {withPinControl && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    handleTogglePinTab(item.key);
                  }}
                  className={`p-2 rounded-xl transition cursor-pointer shrink-0 ${
                    isPinned
                      ? "text-amber-500 bg-amber-50 hover:bg-amber-100"
                      : "text-slate-300 hover:text-amber-500 hover:bg-slate-100"
                  }`}
                  title={isPinned ? "从底部常用浮栏取消置顶" : "置顶到底部常用浮栏"}
                  aria-label={isPinned ? `取消置顶${item.label}` : `置顶${item.label}`}
                >
                  <Star className={`w-4 h-4 ${isPinned ? "fill-amber-400" : ""}`} />
                </button>
              )}
            </div>
          );
        })}
      </div>
    );
  };

  // 鉴权状态尚未检测完时先显示极简加载态，防止闪现主界面
  if (!authChecked) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center text-sm text-slate-400">
        正在连接工作台...
      </div>
    );
  }

  // 外网或异机未解锁时，拦截到口令锁屏页
  if (authLocked) {
    return (
      <LockScreen
        appTitle={authAppTitle}
        onUnlocked={() => {
          setAuthLocked(false);
          checkAuthAndLoad();
        }}
      />
    );
  }

  // 是否存在待处理的紧急日程或到期闪卡，用于在手机端呼出菜单键上显示小红点提醒
  const hasMenuAlertDot =
    (dashboard?.stats.urgent_events_count || 0) > 0 || (dashboard?.stats.due_cards_count || 0) > 0;

  return (
    <div className="min-h-screen bg-[#F5F9FE] text-[#203047] flex flex-col md:flex-row overflow-x-hidden">
      {/* 1. 桌面端左侧分组导航栏 */}
      <aside className="hidden md:flex md:w-64 md:flex-col md:fixed md:inset-y-0 bg-white border-r border-slate-200/80 z-30">
        <div className="h-16 px-5 flex items-center gap-3 border-b border-slate-100">
          <div className="w-11 shrink-0"><Cat/></div>
          <div className="min-w-0">
            <div className="font-bold text-slate-900 truncate text-sm">
              {dashboard?.app_title || "ScholarPilot"}
            </div>
            <div className="text-xs text-slate-400">个人学习工作台</div>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-2 overflow-y-auto">
          {renderNavGroup("daily", "日常与时间")}
          {renderNavGroup("study", "学习与提升")}
          {renderNavGroup("system", "系统")}
        </nav>

        <div className="p-4 border-t border-slate-100 space-y-2 text-xs">
          <div className="flex items-center justify-between text-slate-500">
            <span>当前进度</span>
            <span className="font-semibold text-slate-800">
              第 {dashboard?.current_week ?? 1} 周 · {dashboard?.weekday_cn ?? ""}
            </span>
          </div>
          <div className="flex items-center justify-between text-slate-500">
            <span>AI 大脑</span>
            {dashboard?.llm_ready ? (
              <span className="inline-flex items-center gap-1 text-emerald-600 font-medium">
                <span className="w-2 h-2 rounded-full bg-emerald-500" />
                已配置
              </span>
            ) : (
              <button
                onClick={() => handleSwitchTab("settings")}
                className="text-amber-600 hover:underline font-medium cursor-pointer"
              >
                待配置 Key →
              </button>
            )}
          </div>
        </div>
      </aside>

      {/* 2. 主内容区 */}
      <div className={`flex-1 md:pl-64 flex flex-col min-h-screen ${mobileDockMinimized ? "pb-20" : "pb-24"} md:pb-6 min-w-0`}>
        <header className="sticky top-0 z-20 bg-white/85 backdrop-blur-md border-b border-slate-200/70 px-4 md:px-8 h-14 flex items-center justify-between">
          <div className="flex items-center gap-2.5 min-w-0">
            {/* 手机端左上角专属呼出键：点击滑出完整左侧功能栏 */}
            <button
              type="button"
              onClick={() => setMobileDrawerOpen(true)}
              className="md:hidden relative w-9 h-9 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 flex items-center justify-center cursor-pointer transition shrink-0"
              aria-label="打开左侧功能菜单"
              title="打开全部功能"
            >
              <Menu className="w-5 h-5" />
              {hasMenuAlertDot && (
                <span className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-rose-500 ring-2 ring-white" />
              )}
            </button>
            <span className="font-semibold text-slate-800 text-sm md:text-base truncate">
              {NAV_ITEMS.find((i) => i.key === activeTab)?.label}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setSearchOpen(true)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-100 text-slate-700 hover:bg-indigo-50 hover:text-indigo-700 text-xs font-medium transition cursor-pointer"
              title="全站任意门搜索 (Ctrl+K)"
            >
              <Search className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">搜全站 (Ctrl+K)</span>
            </button>
            <span className="hidden sm:inline-flex items-center px-2.5 py-1 rounded-full bg-indigo-50 text-indigo-700 text-xs font-medium">
              第 {dashboard?.current_week ?? 1} 周 · {dashboard?.today_date ?? ""} {dashboard?.weekday_cn ?? ""}
            </span>
            <button
              onClick={() => setShowTour(true)}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-100 text-slate-700 hover:bg-indigo-50 hover:text-indigo-700 text-xs font-medium transition cursor-pointer"
              title="查看功能指南"
            >
              <HelpCircle className="w-3.5 h-3.5" />
              <span>功能指南</span>
            </button>
            {notifPermission !== "granted" && notifPermission !== "unsupported" && (
              <button
                onClick={requestNotificationPermission}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-amber-50 text-amber-700 hover:bg-amber-100 text-xs font-medium transition cursor-pointer"
                title="开启浏览器弹窗，上课与日程前自动提醒"
              >
                <Bell className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">日程提醒</span>
              </button>
            )}
            {authEnabled && !isLocalAccess && (
              <button
                onClick={handleLockSession}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-100 text-slate-600 hover:bg-rose-50 hover:text-rose-600 text-xs font-medium transition cursor-pointer"
                title="退出当前外网设备登录并重新锁定"
              >
                <LogOut className="w-3.5 h-3.5" />
                <span>锁定</span>
              </button>
            )}
          </div>
        </header>

        {isOffline && (
          <div className="mx-4 md:mx-8 mt-4 p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 flex items-center gap-2 text-xs font-medium">
            <WifiOff className="w-4 h-4 shrink-0 text-amber-600" />
            <span>网络连接已中断。答卷以本机保存结果为准，未保存的答案请在恢复连接后重试。</span>
          </div>
        )}

        {alertBanner && (
          <div className="mx-4 md:mx-8 mt-4 p-3.5 rounded-xl bg-indigo-600 text-white flex items-center justify-between gap-3 shadow-md">
            <div className="flex items-center gap-2.5 text-sm font-medium">
              <BellRing className="w-5 h-5 shrink-0 animate-pulse" />
              <span>{alertBanner}</span>
            </div>
            <button
              onClick={() => setAlertBanner(null)}
              className="p-1 rounded-lg hover:bg-white/20 cursor-pointer"
              aria-label="关闭提醒"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        )}

        <main className="flex-1 px-4 md:px-8 py-5 max-w-6xl w-full mx-auto">
          {activeTab === "dashboard" && (
            <DashboardPage
              onPaper={tid=>{handleSwitchTab("studio");setPaperId(tid)}}
              dashboard={dashboard}
              onRefresh={refreshDashboard}
              onNavigate={handleSwitchTab}
            />
          )}
          {activeTab === "inbox" && <InboxPage onDataChanged={refreshDashboard} />}
          {activeTab === "schedule" && <SchedulePage onDataChanged={refreshDashboard} onNavigate={handleSwitchTab} />}
          {activeTab === "events" && <EventsPage onDataChanged={refreshDashboard} onNavigate={handleSwitchTab} />}
          {activeTab === "radar" && <RadarPage onDataChanged={refreshDashboard} />}
          {activeTab === "bot" && <BotPage modelConfigured={dashboard?.llm_ready} onDataChanged={refreshDashboard} onNavigate={handleSwitchTab} />}
          {activeTab === "studio" && <StudyPage tid={paperId} onDataChanged={refreshDashboard} />}
          {activeTab === "notes" && <NotesPage onDataChanged={refreshDashboard} />}
          {activeTab === "spaces" && <SpacesPage onDataChanged={refreshDashboard} />}
          {activeTab === "flashcards" && <FlashcardsPage onDataChanged={refreshDashboard} />}
          {activeTab === "focus" && <FocusPage onDataChanged={refreshDashboard} />}
          {activeTab === "scores" && <ScoresPage />}
          {activeTab === "settings" && <SettingsPage onDataChanged={refreshDashboard} />}
        </main>
      </div>

      {/* 3. 手机端左侧滑出完整导航抽屉（方案一 + 方案四：纯上下滑动、可自由星标置顶常用项） */}
      {mobileDrawerOpen && (
        <div
          onClick={() => setMobileDrawerOpen(false)}
          className="md:hidden fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex justify-start"
        >
          <aside
            onClick={(e) => e.stopPropagation()}
            className="w-[82vw] max-w-[300px] h-full bg-white shadow-2xl flex flex-col overflow-hidden"
          >
            {/* 抽屉顶部品牌栏 */}
            <div className="h-16 px-4 flex items-center justify-between gap-2 border-b border-slate-100 shrink-0">
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-600 to-sky-500 flex items-center justify-center text-white shadow-sm shrink-0">
                  <GraduationCap className="w-5 h-5" />
                </div>
                <div className="min-w-0">
                  <div className="font-bold text-slate-900 truncate text-sm">
                    {dashboard?.app_title || "ScholarPilot"}
                  </div>
                  <div className="text-[11px] text-slate-400">左侧导航 · 上下滑动选择</div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setMobileDrawerOpen(false)}
                className="p-1.5 rounded-xl text-slate-400 hover:bg-slate-100 hover:text-slate-600 cursor-pointer shrink-0"
                aria-label="收起菜单"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* 抽屉主体：仅允许纵向滚动，杜绝横向滑动 */}
            <div className="flex-1 overflow-y-auto overflow-x-hidden p-3 space-y-4">
              {/* 我的置顶常用区 */}
              <div className="rounded-2xl bg-slate-50 border border-slate-200/80 p-3 space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-bold text-slate-800 inline-flex items-center gap-1">
                    <Pin className="w-3.5 h-3.5 text-amber-500" />
                    我的置顶常用（{pinnedTabs.length}/{MAX_MOBILE_PINNED}）
                  </span>
                  <span className="text-[11px] text-slate-400">点下方 ☆ 自选</span>
                </div>

                {pinnedTabs.length === 0 ? (
                  <div className="text-[11px] text-slate-400 py-1">
                    暂未置顶常用项，点击下方任意功能右侧 ☆ 即可添加到底部快捷浮栏。
                  </div>
                ) : (
                  <div className="grid grid-cols-2 gap-1.5">
                    {pinnedTabs.map((tabKey) => {
                      const item = NAV_ITEMS.find((i) => i.key === tabKey);
                      if (!item) return null;
                      const Icon = item.icon;
                      const active = activeTab === item.key;
                      return (
                        <div
                          key={item.key}
                          className={`flex items-center justify-between rounded-xl px-2.5 py-1.5 text-xs border transition ${
                            active
                              ? "bg-indigo-600 text-white border-indigo-600 font-semibold"
                              : "bg-white text-slate-700 border-slate-200"
                          }`}
                        >
                          <button
                            type="button"
                            onClick={() => handleSwitchTab(item.key)}
                            className="flex items-center gap-1.5 min-w-0 flex-1 text-left cursor-pointer"
                          >
                            <Icon className="w-3.5 h-3.5 shrink-0" />
                            <span className="truncate">{item.shortLabel}</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => handleTogglePinTab(item.key)}
                            className={`ml-1 shrink-0 cursor-pointer ${
                              active ? "text-amber-200 hover:text-white" : "text-amber-500 hover:text-amber-600"
                            }`}
                            title="取消置顶"
                          >
                            <Star className="w-3.5 h-3.5 fill-current" />
                          </button>
                        </div>
                      );
                    })}
                  </div>
                )}

                {pinTip && (
                  <div className="rounded-lg bg-amber-50 border border-amber-200 px-2.5 py-1.5 text-[11px] text-amber-800">
                    {pinTip}
                  </div>
                )}
              </div>

              {/* 全部 10 个分组功能列表 */}
              <div className="space-y-2">
                {renderNavGroup("daily", "日常与时间", true)}
                {renderNavGroup("study", "学习与提升", true)}
                {renderNavGroup("system", "系统", true)}
              </div>
            </div>

            {/* 抽屉底部：纯左栏模式开关与当前学期进度 */}
            <div className="p-3.5 border-t border-slate-100 space-y-2.5 text-xs shrink-0 bg-slate-50/70">
              <button
                type="button"
                onClick={() => handleToggleDockMinimized(!mobileDockMinimized)}
                className="w-full py-2 px-3 rounded-xl border border-slate-200 bg-white hover:bg-slate-100 text-slate-700 font-medium flex items-center justify-between cursor-pointer transition"
              >
                <span>底部常用快捷浮栏</span>
                <span className={mobileDockMinimized ? "text-slate-400" : "text-indigo-600 font-semibold"}>
                  {mobileDockMinimized ? "已隐藏（纯左栏）" : "已开启"}
                </span>
              </button>

              <div className="flex items-center justify-between text-slate-500 px-1">
                <span>
                  第 {dashboard?.current_week ?? 1} 周 · {dashboard?.weekday_cn ?? ""}
                </span>
                {dashboard?.llm_ready ? (
                  <span className="inline-flex items-center gap-1 text-emerald-600 font-medium">
                    <span className="w-2 h-2 rounded-full bg-emerald-500" />
                    AI 已配置
                  </span>
                ) : (
                  <button
                    type="button"
                    onClick={() => handleSwitchTab("settings")}
                    className="text-amber-600 hover:underline font-medium cursor-pointer"
                  >
                    待配置 Key →
                  </button>
                )}
              </div>
            </div>
          </aside>
        </div>
      )}

      {/* 4. 手机端底部呼出键与自选常用快捷浮栏（彻底告别“...”省略号，支持一键收起为纯左栏悬浮键） */}
      {!mobileDockMinimized ? (
        <nav
          aria-label="手机快捷导航"
          className="md:hidden fixed bottom-3 left-1/2 -translate-x-1/2 z-30 max-w-[calc(100vw-16px)] bg-white/95 backdrop-blur-md border border-slate-200/90 shadow-lg rounded-2xl px-1.5 py-1.5 flex items-center gap-0.5 pb-safe"
        >
          {/* 特殊呼出按钮：拇指轻点直接滑出左侧完整功能栏 */}
          <button
            type="button"
            onClick={() => setMobileDrawerOpen(true)}
            className="relative flex flex-col items-center justify-center px-2.5 py-1 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-[11px] font-semibold cursor-pointer shrink-0 transition"
            aria-label="呼出左侧全部功能菜单"
          >
            <Menu className="w-4 h-4 mb-0.5" />
            <span>全部</span>
            {hasMenuAlertDot && (
              <span className="absolute top-1 right-1.5 w-1.5 h-1.5 rounded-full bg-rose-500" />
            )}
          </button>

          {pinnedTabs.length > 0 && <div className="w-px h-6 bg-slate-200 mx-0.5 shrink-0" />}

          {pinnedTabs.map((tabKey) => {
            const item = NAV_ITEMS.find((i) => i.key === tabKey);
            if (!item) return null;
            const Icon = item.icon;
            const active = activeTab === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => handleSwitchTab(item.key)}
                className={`flex flex-col items-center justify-center min-w-[48px] px-2 py-1 rounded-xl text-[11px] font-medium cursor-pointer transition shrink-0 ${
                  active ? "bg-[#2364AC] text-white shadow-xs" : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                <Icon className={`w-4 h-4 mb-0.5 ${active ? "text-white" : "text-slate-400"}`} />
                <span className="truncate max-w-[44px]">{item.shortLabel}</span>
              </button>
            );
          })}

          {/* 收起底部浮栏，切换为仅保留左下角悬浮“≡”呼出键的极简全屏模式 */}
          <button
            type="button"
            onClick={() => handleToggleDockMinimized(true)}
            className="p-1.5 ml-0.5 rounded-xl text-slate-400 hover:bg-slate-100 hover:text-slate-600 cursor-pointer shrink-0"
            title="收起为左下角悬浮菜单键"
            aria-label="收起底部快捷栏"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
        </nav>
      ) : (
        <button
          type="button"
          onClick={() => setMobileDrawerOpen(true)}
          className="md:hidden fixed bottom-4 left-4 z-30 w-12 h-12 rounded-2xl bg-indigo-600/95 hover:bg-indigo-700 text-white shadow-lg backdrop-blur-md flex items-center justify-center cursor-pointer transition"
          title="呼出左侧功能菜单"
          aria-label="呼出左侧功能菜单"
        >
          <Menu className="w-5 h-5" />
          {hasMenuAlertDot && (
            <span className="absolute top-2.5 right-2.5 w-2 h-2 rounded-full bg-rose-400 ring-2 ring-indigo-600" />
          )}
        </button>
      )}

      {/* 5. 首次访问交互式指南 */}
      <OnboardingTour
        open={showTour}
        onClose={handleCloseTour}
        onNavigate={handleSwitchTab}
        onSeedDemo={handleSeedDemoFromTour}
      />

      {/* 6. 阶段 4 全站 Ctrl+K 任意门搜索弹窗 */}
      <GlobalSearchModal
        open={searchOpen}
        onClose={() => setSearchOpen(false)}
        onNavigate={handleSwitchTab}
      />
    </div>
  );
}
