import { useEffect, useState, type ReactNode } from "react";
import {
  ArrowRight,
  BellRing,
  BookOpen,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  GraduationCap,
  Inbox,
  KeyRound,
  Smartphone,
  Sparkles,
  Wand2,
  X,
} from "lucide-react";
import type { TabKey } from "../types";

interface Props {
  /** 是否显示新手预览教程弹窗 */
  open: boolean;
  /** 关闭 / 跳过 / 完成教程时的回调（外层会写入 localStorage 标记已看过） */
  onClose: () => void;
  /** 点击“去这一页看看”时跳转到指定 Tab 并关闭教程 */
  onNavigate: (tab: TabKey) => void;
  /** 可选：最后一步“载入体验示例并开始”回调 */
  onSeedDemo?: () => Promise<void>;
}

interface TourStep {
  id: string;
  badge: string;
  title: string;
  subtitle: string;
  targetTab?: TabKey;
  targetLabel?: string;
  highlights: string[];
  preview: ReactNode;
}

/**
 * 首次访问交互式预览教程（Onboarding Tour）
 * 提供 5 步迷你 UI 预览卡片，支持键盘左右键翻页、ESC 关闭、直达对应页面以及一键载入示例数据。
 */
export function OnboardingTour({ open, onClose, onNavigate, onSeedDemo }: Props) {
  const [stepIndex, setStepIndex] = useState(0);
  const [seeding, setSeeding] = useState(false);

  // 每次重新打开教程时从第 1 步开始展示
  useEffect(() => {
    if (open) {
      setStepIndex(0);
    }
  }, [open]);

  const steps: TourStep[] = [
    {
      id: "welcome",
      badge: "第 1 步 · 全局闭环",
      title: "欢迎来到 ScholarPilot 学业副驾驶",
      subtitle: "把日常杂乱信息、日程表提醒、竞赛/考试 DDL 和本地知识笔记串成一条自动化流水线。",
      highlights: [
        "所有数据、SQLite 库与 Markdown 笔记全存在你的 D 盘本地目录，随时可控可备份",
        "支持 PC 电脑 + 同局域网安卓手机浏览器互通（还可添加到手机主屏幕当 App 用）",
        "后续会继续迭代“多领域定制学习引擎”和“网页自动盯梢雷达”",
      ],
      preview: (
        <div className="rounded-2xl bg-gradient-to-br from-indigo-50 via-white to-sky-50 border border-indigo-100 p-4">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-center">
            {[
              { icon: Inbox, title: "1. 随手丢入", desc: "通知 / 群消息 / 灵感", color: "text-indigo-600 bg-indigo-100/80" },
              { icon: Sparkles, title: "2. AI 提炼", desc: "人话总结 + 揪日期", color: "text-sky-600 bg-sky-100/80" },
              { icon: CalendarDays, title: "3. 日程预警", desc: "DDL 倒计时不漏事", color: "text-rose-600 bg-rose-100/80" },
              { icon: BookOpen, title: "4. 沉淀笔记", desc: "一键生成 .md 归档", color: "text-emerald-600 bg-emerald-100/80" },
            ].map((node) => {
              const Icon = node.icon;
              return (
                <div key={node.title} className="rounded-xl bg-white border border-slate-200/80 p-3 shadow-2xs">
                  <div className={`w-8 h-8 rounded-lg mx-auto flex items-center justify-center ${node.color}`}>
                    <Icon className="w-4 h-4" />
                  </div>
                  <div className="text-xs font-bold text-slate-800 mt-2">{node.title}</div>
                  <div className="text-[11px] text-slate-500 mt-0.5">{node.desc}</div>
                </div>
              );
            })}
          </div>
        </div>
      ),
    },
    {
      id: "inbox",
      badge: "第 2 步 · 信息收集箱",
      title: "竞赛通知 & 学校政策，贴进来秒变人话要点",
      subtitle: "看到冗长的教务文件或群消息不用自己啃，直接粘贴进收集箱，AI 自动总结关键规则并抠出截止时间。",
      targetTab: "inbox",
      targetLabel: "去信息收集箱看看",
      highlights: [
        "自动提炼参赛条件、学分/综测加分细则与提交材料清单",
        "自动把“本周五”“下周三”换算成具体日期，点一下【加日程】直接进倒计时",
        "支持一键导出成带标签的 Markdown 笔记（存在 D:\\MovedWorkspace\\ScholarPilot\\data\\notes）",
      ],
      preview: (
        <div className="rounded-2xl bg-slate-50 border border-slate-200/80 p-4 space-y-2.5 text-left">
          <div className="flex items-center justify-between">
            <span className="text-[11px] px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-700 font-medium">
              竞赛通知 · AI 已提炼
            </span>
            <span className="text-[11px] text-slate-400">预览效果</span>
          </div>
          <div className="text-sm font-bold text-slate-900">2026 年校级数学建模竞赛暨国赛选拔通知</div>
          <div className="rounded-xl bg-white border border-slate-200/70 p-2.5 text-xs text-slate-600 leading-relaxed">
            <span className="font-semibold text-indigo-700">AI 人话解读：</span>
            3 人组队参赛，校赛获奖可抵创新实践 2 学分并享综测加分，需提前找指导老师签字。
          </div>
          <div className="rounded-xl border border-amber-200 bg-amber-50/70 px-3 py-2 flex items-center justify-between gap-2">
            <div>
              <div className="text-xs font-semibold text-slate-800">校赛报名与申报书提交截止</div>
              <div className="text-[11px] text-amber-800">2026-12-15 17:00</div>
            </div>
            <span className="px-2.5 py-1 rounded-lg bg-amber-600 text-white text-[11px] font-medium">
              + 加日程
            </span>
          </div>
        </div>
      ),
    },
    {
      id: "schedule",
      badge: "第 3 步 · 我的日程表",
      title: "课程与日程统一排期 + 课前/日程前自动提醒",
      subtitle: "不用一节节手敲课表！直接导入整学期课程，新增的竞赛/考试/个人日程也会自动同步到对应周次与日期里。",
      targetTab: "schedule",
      targetLabel: "去查看我的日程表",
      highlights: [
        "支持 DeepSeek-V4.1-Flash（deepseek-flash）与 Google Gemini 直接识别课表截图",
        "大事与截止日添加日期和具体时、分后，自动按时间顺序融合显示在日程表里",
        "电脑/手机保持页面开启时，上课和重要日程开始前 15 分钟会自动弹出提醒",
      ],
      preview: (
        <div className="rounded-2xl bg-slate-50 border border-slate-200/80 p-4 space-y-2.5">
          <div className="rounded-xl bg-indigo-600 text-white px-3 py-2 flex items-center gap-2 text-xs font-medium">
            <BellRing className="w-4 h-4 shrink-0" />
            <span>还有 15 分钟上课：《高等数学（上）》（08:00 · 教A-302）</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <div className="rounded-xl bg-white border border-indigo-200 p-3 border-l-4 border-l-indigo-600">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-slate-900">高等数学（上）</span>
                <span className="text-[10px] px-2 py-0.5 rounded-full bg-indigo-600 text-white">上课中</span>
              </div>
              <div className="text-[11px] text-slate-500 mt-1">08:00-09:35 · 教A-302 · 1-16周</div>
            </div>
            <div className="rounded-xl bg-white border border-slate-200 p-3 border-l-4 border-l-sky-500">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-slate-900">Python 与 AI 基础</span>
                <span className="text-[10px] px-2 py-0.5 rounded-full bg-sky-50 text-sky-700">待上课</span>
              </div>
              <div className="text-[11px] text-slate-500 mt-1">14:00-15:35 · 信息楼 B401</div>
            </div>
          </div>
        </div>
      ),
    },
    {
      id: "events",
      badge: "第 4 步 · 日程与大事",
      title: "重要考试、比赛与手续，红黄蓝倒计时防遗忘",
      subtitle: "把所有怕忘的关键节点集中到一个倒计时看板里，越临近越醒目，做完随手一勾超解压。",
      targetTab: "events",
      targetLabel: "去查看日程大事",
      highlights: [
        "按【竞赛】【考试】【政策手续】【作业】【个人】分类筛选，轻重缓急一眼看清",
        "3 天内红色/琥珀色紧急预警，7 天内蓝色提示，首页驾驶舱也会同步展示",
        "和信息收集箱联动：AI 提炼出来的日期不用手动再抄一遍",
      ],
      preview: (
        <div className="rounded-2xl bg-slate-50 border border-slate-200/80 p-4 space-y-2">
          {[
            { title: "数学建模校赛报名与组队确认", tag: "竞赛", left: "剩 2 天", cls: "bg-amber-100 text-amber-800" },
            { title: "国家励志/学业奖学金材料提交", tag: "政策手续", left: "剩 6 天", cls: "bg-sky-100 text-sky-700" },
            { title: "数据结构期中上机测验", tag: "考试", left: "剩 14 天", cls: "bg-indigo-50 text-indigo-700" },
          ].map((ev) => (
            <div
              key={ev.title}
              className="rounded-xl bg-white border border-slate-200/80 px-3 py-2 flex items-center justify-between gap-2"
            >
              <div className="min-w-0">
                <div className="text-xs font-semibold text-slate-900 truncate">{ev.title}</div>
                <div className="text-[11px] text-slate-400">{ev.tag}</div>
              </div>
              <span className={`shrink-0 text-[11px] px-2.5 py-0.5 rounded-full font-semibold ${ev.cls}`}>
                {ev.left}
              </span>
            </div>
          ))}
        </div>
      ),
    },
    {
      id: "settings",
      badge: "第 5 步 · 阶段 2 学习与提升",
      title: "资料消化炉、红绿地图、记忆闪卡与成绩趋势全上线",
      subtitle: "不仅帮你收集消息，更帮你把知识点真正记牢、备好考、追踪每次考试进步。",
      targetTab: "notes",
      targetLabel: "去知识笔记 / 资料消化炉",
      highlights: [
        "知识笔记：拖进 PDF/PPT/板书照片，一键出笔记+闪卡+自测题，还能翻笔记提问",
        "备考与备赛：红绿知识地图 + 你讲给 AI 听的费曼教练 + AI 模拟答辩",
        "记忆闪卡 & 排期专注 & 成绩趋势：防遗忘复习、84天热力图、自定义科目折线图",
      ],
      preview: (
        <div className="rounded-2xl bg-slate-50 border border-slate-200/80 p-4 grid grid-cols-2 gap-2.5 text-xs">
          <div className="rounded-xl bg-white border border-slate-200 p-3">
            <div className="font-bold text-indigo-700">📸 全能资料消化炉</div>
            <div className="text-[11px] text-slate-500 mt-0.5">课件/板书一键变笔记和闪卡</div>
          </div>
          <div className="rounded-xl bg-white border border-slate-200 p-3">
            <div className="font-bold text-sky-700">🧠 红绿地图 + 费曼教练</div>
            <div className="text-[11px] text-slate-500 mt-0.5">哪里不会点哪里，讲出来才算懂</div>
          </div>
          <div className="rounded-xl bg-white border border-slate-200 p-3">
            <div className="font-bold text-amber-700">⏱️ 排期与专注冲刺</div>
            <div className="text-[11px] text-slate-500 mt-0.5">避开课表排计划 + 84天打卡图</div>
          </div>
          <div className="rounded-xl bg-white border border-slate-200 p-3">
            <div className="font-bold text-emerald-700">📈 考试成绩动态折线</div>
            <div className="text-[11px] text-slate-500 mt-0.5">自由加科目，清清楚楚看进步</div>
          </div>
        </div>
      ),
    },
    {
      id: "settings",
      badge: "第 6 步 · 模型与多端互通",
      title: "随时切换大模型 Key，安卓手机也能同 Wi-Fi 打开",
      subtitle: "你的 DeepSeek-V4.1-Flash（deepseek-flash）已经接好并通过测试啦！后续想加 Gemini 也可以一键配。",
      targetTab: "settings",
      targetLabel: "去 AI 引擎与设置页",
      highlights: [
        "设置页可查看当前电脑的局域网 IP 链接，手机连同一 Wi-Fi 即可打开并添加到主屏幕",
        "支持多模型分工：日常整理和深度政策解读可分别指定不同模型",
        "右上角随时可以点【功能指南】再次回顾这份预览介绍",
      ],
      preview: (
        <div className="rounded-2xl bg-slate-50 border border-slate-200/80 p-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="rounded-xl bg-white border border-slate-200 p-3 flex items-start gap-2.5">
            <KeyRound className="w-5 h-5 text-indigo-600 shrink-0 mt-0.5" />
            <div>
              <div className="text-xs font-bold text-slate-900">大模型 API 中心</div>
              <div className="text-[11px] text-emerald-600 font-medium mt-0.5">
                ✓ DeepSeek-V4.1-Flash 已就绪（支持识图）
              </div>
            </div>
          </div>
          <div className="rounded-xl bg-white border border-slate-200 p-3 flex items-start gap-2.5">
            <Smartphone className="w-5 h-5 text-sky-600 shrink-0 mt-0.5" />
            <div>
              <div className="text-xs font-bold text-slate-900">安卓手机 PWA 访问</div>
              <div className="text-[11px] text-slate-500 mt-0.5">
                同 Wi-Fi 打开局域网网址 → 添加到主屏幕
              </div>
            </div>
          </div>
        </div>
      ),
    },
  ];

  // 支持键盘左右方向键切页与 Escape 关闭
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      } else if (e.key === "ArrowRight") {
        setStepIndex((prev) => Math.min(steps.length - 1, prev + 1));
      } else if (e.key === "ArrowLeft") {
        setStepIndex((prev) => Math.max(0, prev - 1));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose, steps.length]);

  if (!open) return null;

  const current = steps[stepIndex];
  const isFirst = stepIndex === 0;
  const isLast = stepIndex === steps.length - 1;
  const progressPercent = Math.round(((stepIndex + 1) / steps.length) * 100);

  const handleSeedAndStart = async () => {
    if (!onSeedDemo) {
      onClose();
      return;
    }
    setSeeding(true);
    try {
      await onSeedDemo();
      onClose();
    } finally {
      setSeeding(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-3 sm:p-5"
      role="dialog"
      aria-modal="true"
      aria-label="ScholarPilot 新手预览教程"
    >
      <div className="bg-white rounded-3xl max-w-2xl w-full shadow-2xl border border-slate-200/80 overflow-hidden flex flex-col max-h-[92vh]">
        {/* 顶部进度条 */}
        <div className="h-1.5 bg-slate-100 w-full shrink-0">
          <div
            className="h-full bg-gradient-to-r from-indigo-600 to-sky-500 transition-all duration-300"
            style={{ width: `${progressPercent}%` }}
          />
        </div>

        {/* 弹窗头部：徽章、页码与跳过按钮 */}
        <div className="px-5 pt-4 pb-3 flex items-center justify-between border-b border-slate-100 shrink-0">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-indigo-600 to-sky-500 flex items-center justify-center text-white">
              <GraduationCap className="w-4 h-4" />
            </div>
            <span className="text-xs font-semibold text-indigo-700 bg-indigo-50 px-2.5 py-0.5 rounded-full">
              {current.badge}
            </span>
          </div>

          <div className="flex items-center gap-3">
            <span className="text-xs text-slate-400 font-medium">
              {stepIndex + 1} / {steps.length}
            </span>
            <button
              onClick={onClose}
              className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-slate-700 px-2 py-1 rounded-lg hover:bg-slate-100 cursor-pointer"
            >
              跳过教程 <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* 弹窗主体：标题、迷你预览区与核心亮点（小屏支持内部滚动） */}
        <div className="p-5 sm:p-6 space-y-4 overflow-y-auto flex-1">
          <div>
            <h2 className="text-lg sm:text-xl font-bold text-slate-900">{current.title}</h2>
            <p className="text-xs sm:text-sm text-slate-500 mt-1 leading-relaxed">{current.subtitle}</p>
          </div>

          {/* 迷你功能预览区 */}
          {current.preview}

          {/* 要点清单 */}
          <ul className="space-y-1.5 pt-1">
            {current.highlights.map((item, idx) => (
              <li key={idx} className="text-xs sm:text-sm text-slate-600 flex items-start gap-2">
                <span className="w-1.5 h-1.5 rounded-full bg-indigo-500 shrink-0 mt-2" />
                <span className="leading-relaxed">{item}</span>
              </li>
            ))}
          </ul>

          {/* 快捷直达该功能页按钮 */}
          {current.targetTab && current.targetLabel && (
            <div>
              <button
                onClick={() => {
                  onNavigate(current.targetTab!);
                  onClose();
                }}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 hover:text-indigo-700 hover:underline cursor-pointer"
              >
                {current.targetLabel} <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>

        {/* 弹窗底部：步骤圆点 + 上一步 / 下一步 / 开始按钮 */}
        <div className="px-5 py-4 bg-slate-50/80 border-t border-slate-100 flex flex-wrap items-center justify-between gap-3 shrink-0">
          {/* 圆点指示器 */}
          <div className="flex items-center gap-1.5">
            {steps.map((s, idx) => (
              <button
                key={s.id}
                onClick={() => setStepIndex(idx)}
                aria-label={`跳到第 ${idx + 1} 步`}
                className={`h-2 rounded-full transition-all cursor-pointer ${
                  idx === stepIndex ? "w-6 bg-indigo-600" : "w-2 bg-slate-300 hover:bg-slate-400"
                }`}
              />
            ))}
          </div>

          {/* 操作按钮组 */}
          <div className="flex items-center gap-2 ml-auto">
            {!isFirst && (
              <button
                onClick={() => setStepIndex((prev) => Math.max(0, prev - 1))}
                className="inline-flex items-center gap-1 px-3 py-2 rounded-xl border border-slate-200 bg-white text-slate-700 text-xs sm:text-sm font-medium hover:bg-slate-100 cursor-pointer"
              >
                <ChevronLeft className="w-4 h-4" /> 上一步
              </button>
            )}

            {!isLast ? (
              <button
                onClick={() => setStepIndex((prev) => Math.min(steps.length - 1, prev + 1))}
                className="inline-flex items-center gap-1 px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs sm:text-sm font-medium hover:bg-indigo-700 cursor-pointer"
              >
                下一步 <ChevronRight className="w-4 h-4" />
              </button>
            ) : (
              <>
                {onSeedDemo && (
                  <button
                    onClick={handleSeedAndStart}
                    disabled={seeding}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs sm:text-sm font-semibold cursor-pointer disabled:opacity-50"
                  >
                    <Wand2 className="w-4 h-4" />
                    {seeding ? "载入中..." : "载入示例并开始"}
                  </button>
                )}
                <button
                  onClick={onClose}
                  className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs sm:text-sm font-medium hover:bg-indigo-700 cursor-pointer"
                >
                  开始使用
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
