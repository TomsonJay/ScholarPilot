import { Receipt } from "../components/PairControl";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  BellRing,
  Bot,
  CheckCircle2,
  ImagePlus,
  Loader2,
  MessageCircle,
  Moon,
  Plug,
  Plus,
  Send,
  Settings2,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import { BotSetupWizard } from "../components/BotSetupWizard";
import { LegoSkillsPanel } from "../components/LegoSkillsPanel";
import type {
  BotConfig,
  BotMessage,
  NotificationOverview,
  PushChannel,
  PushChannelType,
  TabKey,
} from "../types";

interface Props {
  modelConfigured?: boolean;
  onDataChanged: () => void;
  onNavigate: (tab: TabKey) => void;
}

const CHANNEL_TYPE_OPTIONS: Array<{ value: PushChannelType; label: string }> = [
  { value: "email_smtp", label: "QQ/163 邮箱提醒" },
  { value: "ntfy", label: "ntfy 手机推送" },
  { value: "feishu_app", label: "飞书应用私聊" },
  { value: "dingtalk_app", label: "钉钉应用私聊" },
  { value: "wechat_mp_app", label: "微信测试号" },
  { value: "wecom_app", label: "企业微信应用私聊" },
  { value: "wecom_webhook", label: "企业微信群机器人" },
  { value: "dingtalk", label: "钉钉群机器人" },
  { value: "feishu", label: "飞书群机器人" },
  { value: "bark", label: "Bark（iPhone 推送）" },
  { value: "windows_toast", label: "Windows 电脑弹窗" },
  { value: "pushplus", label: "PushPlus" },
  { value: "serverchan", label: "Server酱" },
  { value: "custom_webhook", label: "自定义 Webhook" },
];

const SCENE_OPTIONS = [
  { key: "course", label: "课前提醒" },
  { key: "ddl", label: "DDL 预警" },
  { key: "radar", label: "情报雷达" },
  { key: "digest", label: "每日早晚报" },
];

export function BotPage({ modelConfigured, onDataChanged, onNavigate }: Props) {
  const [subTab, setSubTab] = useState<"chat" | "skills" | "wechat" | "push">("chat");
  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // 1. 聊天区状态（阶段 4 支持附带图片讲题，按要求不加语音输入）
  const [messages, setMessages] = useState<BotMessage[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [pendingImage, setPendingImage] = useState<{ base64: string; mime: string; preview: string } | null>(null);
  const [sending, setSending] = useState(false);
  const chatEndRef = useRef<HTMLDivElement | null>(null);
  const imageInputRef = useRef<HTMLInputElement | null>(null);

  // 2. 机器人配置状态
  const [botConfig, setBotConfig] = useState<BotConfig | null>(null);
  const [botName, setBotName] = useState("AI 助手");
  const [botAvatar, setBotAvatar] = useState("");

  // 3. 主动推送与早晚报规则状态
  const [notif, setNotif] = useState<NotificationOverview | null>(null);
  const [dndEnabled, setDndEnabled] = useState(true);
  const [dndStart, setDndStart] = useState("23:00");
  const [dndEnd, setDndEnd] = useState("07:30");
  const [coursePush, setCoursePush] = useState(true);
  const [ddlDays, setDdlDays] = useState("3,1,0");
  const [morningOn, setMorningOn] = useState(true);
  const [morningTime, setMorningTime] = useState("07:50");
  const [eveningOn, setEveningOn] = useState(true);
  const [eveningTime, setEveningTime] = useState("21:30");
  const [digestPreview, setDigestPreview] = useState<{ title: string; content: string } | null>(null);
  const [testingChannelId, setTestingChannelId] = useState<number | null>(null);

  // 新增/编辑推送通道弹窗状态
  const [showChannelModal, setShowChannelModal] = useState(false);
  const [editingChannelId, setEditingChannelId] = useState<number | null>(null);
  const [chName, setChName] = useState("");
  const [chType, setChType] = useState<PushChannelType>("wecom_webhook");
  const [chConfig, setChConfig] = useState<Record<string, string>>({});
  const [chScenes, setChScenes] = useState<string[]>(["course", "ddl", "radar", "digest"]);

  // 加载聊天、配置与推送总览
  const loadAll = useCallback(async () => {
    try {
      const [msgRes, cfgRes, notifRes] = await Promise.all([
        api.listBotMessages("web_default"),
        api.getBotConfig(),
        api.getNotificationsOverview(),
      ]);
      setMessages(msgRes.messages);
      setBotConfig(cfgRes);
      setBotName(cfgRes.bot_name || "AI 助手");
      setBotAvatar(cfgRes.bot_avatar || "");

      setNotif(notifRes);
      setDndEnabled(notifRes.rules.dnd_enabled);
      setDndStart(notifRes.rules.dnd_start);
      setDndEnd(notifRes.rules.dnd_end);
      setCoursePush(notifRes.rules.course_push_enabled);
      setDdlDays(notifRes.rules.ddl_alert_days);
      setMorningOn(notifRes.rules.digest_morning_enabled);
      setMorningTime(notifRes.rules.digest_morning_time);
      setEveningOn(notifRes.rules.digest_evening_enabled);
      setEveningTime(notifRes.rules.digest_evening_time);
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "加载助手失败" });
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, subTab]);

  // 读取本地图片或剪贴板截图转为 Base64，供 AI 助手发图讲题/识通知
  const readImageFile = (file: File) => {
    if (!file.type.startsWith("image/")) return;
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = String(reader.result || "");
      const commaIdx = dataUrl.indexOf(",");
      if (commaIdx !== -1) {
        setPendingImage({
          base64: dataUrl.slice(commaIdx + 1),
          mime: file.type || "image/png",
          preview: dataUrl,
        });
      }
    };
    reader.readAsDataURL(file);
  };

  // 发送聊天消息（支持纯文字或发图提问）
  const handleSendChat = async (overrideMsg?: string) => {
    const text = (overrideMsg ?? chatInput).trim();
    const imgToSend = overrideMsg ? null : pendingImage;
    if ((!text && !imgToSend) || sending) return;
    if (!overrideMsg) {
      setChatInput("");
      setPendingImage(null);
    }
    setSending(true);
    setToast(null);

    // 乐观先展示用户刚发出的气泡
    const tempUserMsg: BotMessage = {
      id: Date.now(),
      session_id: "web_default",
      channel: "web",
      role: "user",
      content: imgToSend ? `[附图] ${text || "请帮我看看这张图"}` : text,
      actions: [],
      created_at: new Date().toLocaleTimeString(),
    };
    setMessages((prev) => [...prev, tempUserMsg]);

    try {
      await api.chatWithBot(text, "web_default", imgToSend?.base64, imgToSend?.mime);
      const msgRes = await api.listBotMessages("web_default");
      setMessages(msgRes.messages);
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "发送失败" });
    } finally {
      setSending(false);
    }
  };

  // 一键把 AI 刚讲明白的题目回答收进错题本
  const handleSaveReplyToWrong = async (replyText: string) => {
    try {
      await api.addWrongQuestion({
        subject: "随手错题",
        question: replyText.slice(0, 140),
        options: [],
        correct_answer: "见解析",
        user_answer: "",
        explanation: replyText,
      });
      setToast({ type: "ok", text: "已收到错题本并同步点亮知识地图预警！" });
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "收进错题本失败" });
    }
  };

  // 打开新建或编辑推送通道弹窗
  const openChannelModal = (ch?: PushChannel) => {
    if (ch) {
      setEditingChannelId(ch.id);
      setChName(ch.name);
      setChType(ch.channel_type);
      setChConfig({ ...ch.config });
      setChScenes(ch.scenes);
    } else {
      setEditingChannelId(null);
      setChName("");
      setChType("wecom_webhook");
      setChConfig({});
      setChScenes(["course", "ddl", "radar", "digest"]);
    }
    setShowChannelModal(true);
  };

  const handleSaveChannel = async () => {
    if (!chName.trim()) return;
    setToast(null);
    try {
      if (editingChannelId) {
        await api.updatePushChannel(editingChannelId, {
          name: chName.trim(),
          config: chConfig,
          scenes: chScenes,
        });
        setToast({ type: "ok", text: "推送通道已更新！" });
      } else {
        await api.createPushChannel({
          name: chName.trim(),
          channel_type: chType,
          config: chConfig,
          scenes: chScenes,
          is_enabled: chType === "windows_toast",
        });
        setToast({
          type: "ok",
          text: chType === "windows_toast" ? "已启用电脑弹窗。" : "通道已保存。请先测试，再在本机确认收到。",
        });
      }
      setShowChannelModal(false);
      await loadAll();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "保存通道失败" });
    }
  };

  const handleSaveRules = async () => {
    setToast(null);
    await api.updateNotificationRules({
      dnd_enabled: dndEnabled,
      dnd_start: dndStart,
      dnd_end: dndEnd,
      course_push_enabled: coursePush,
      ddl_alert_days: ddlDays,
      digest_morning_enabled: morningOn,
      digest_morning_time: morningTime,
      digest_evening_enabled: eveningOn,
      digest_evening_time: eveningTime,
    });
    setToast({ type: "ok", text: "勿扰时段与早晚报调度规则已保存！" });
    await loadAll();
  };

  // 渲染机器人头像（有自定义图片则显示图片，否则显示名称首字/默认图标）
  const renderAvatar = (sizeCls = "w-9 h-9 rounded-xl text-sm") => {
    if (botAvatar) {
      return (
        <img
          src={botAvatar}
          alt={botName}
          className={`${sizeCls} object-cover border border-slate-200 shadow-xs shrink-0`}
        />
      );
    }
    return (
      <div
        className={`${sizeCls} bg-gradient-to-br from-emerald-500 to-sky-500 text-white flex items-center justify-center font-bold shadow-xs shrink-0`}
      >
        {botName ? botName.slice(0, 1) : <Bot className="w-4 h-4" />}
      </div>
    );
  };

  return (
    <div className="space-y-4">
      {/* 顶部子标签切换 */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5 bg-white p-1 rounded-2xl border border-slate-200/80 shadow-2xs">
          <button
            onClick={() => setSubTab("chat")}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold cursor-pointer transition ${
              subTab === "chat" ? "bg-indigo-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <MessageCircle className="w-4 h-4" /> 和{botName}聊天
          </button>
          <button
            onClick={() => setSubTab("skills")}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold cursor-pointer transition ${
              subTab === "skills" ? "bg-violet-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Plug className="w-4 h-4" /> 乐高 API 技能
          </button>
          <button
            onClick={() => setSubTab("wechat")}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold cursor-pointer transition ${
              subTab === "wechat" ? "bg-emerald-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Bot className="w-4 h-4" /> 微信 / 机器人接入
          </button>
          <button
            onClick={() => setSubTab("push")}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold cursor-pointer transition ${
              subTab === "push" ? "bg-sky-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <BellRing className="w-4 h-4" /> 主动推送 & 早晚报
          </button>
        </div>

        {notif && (
          <div className="text-xs text-slate-500 flex items-center gap-2 bg-white px-3 py-1.5 rounded-xl border border-slate-200">
            <span className={`w-2 h-2 rounded-full ${notif.scheduler.running ? "bg-emerald-500 animate-pulse" : "bg-rose-400"}`} />
            <span>
              后台调度器{notif.scheduler.running ? "运行中" : "已停"} · 活跃雷达 {notif.scheduler.active_radar_count} 个
            </span>
          </div>
        )}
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

      {/* ================= TAB 1：和机器人对话 ================= */}
      {subTab === "chat" && (
        <section className="rounded-2xl bg-white border border-slate-200/80 shadow-2xs flex flex-col h-[calc(100vh-220px)] min-h-[460px]">
          <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              {renderAvatar("w-9 h-9 rounded-xl text-sm")}
              <div className="min-w-0">
                <div className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                  <span className="truncate">{botName}</span>
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 shrink-0">
                    AI 副驾驶
                  </span>
                </div>
                <div className="text-[11px] text-slate-400 truncate">
                  输入“我的备卷”可直接查询本地试卷
                </div>
              </div>
            </div>
            <div className="flex items-center gap-3 shrink-0">
              <button
                onClick={() => setSubTab("wechat")}
                className="text-xs text-indigo-600 hover:underline cursor-pointer"
              >
                改名字 / 换头像
              </button>
              <button
                onClick={async () => {
                  await api.clearBotMessages("web_default");
                  setMessages([]);
                }}
                className="text-xs text-slate-400 hover:text-rose-600 cursor-pointer"
              >
                清空记录
              </button>
            </div>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-4 bg-slate-50/50">
            {messages.length === 0 ? (
              <div className="py-8 text-center space-y-4 max-w-lg mx-auto">
                <div className="flex justify-center">{renderAvatar("w-14 h-14 rounded-2xl text-xl")}</div>
                <div className="text-sm text-slate-600">
                  我是<span className="font-bold text-indigo-700">{botName}</span>。
                  {modelConfigured === undefined
                    ? "可以先查本地备卷。"
                    : modelConfigured
                      ? "已配置模型。查询备卷在本机完成，其他对话可能发送到所选模型。"
                      : "尚未配置模型。可以在本机查备卷、看今天的课表或复习错题。"}
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-left">
                  {[
                    "我的备卷",
                    "今天有什么课？",
                    ...(modelConfigured
                      ? ["帮我记一下后天晚上8点前交作业", "把我刚才的想法存进消息暂存箱"]
                      : ["复习错题", "抽背 2 张闪卡"]),
                  ].map((prompt) => (
                    <button
                      key={prompt}
                      onClick={() => handleSendChat(prompt)}
                      className="p-3 rounded-xl bg-white border border-slate-200 hover:border-indigo-300 hover:bg-indigo-50/40 text-xs text-slate-700 cursor-pointer transition"
                    >
                      “{prompt}”
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((m) => (
                <div
                  key={m.id}
                  className={`flex items-start gap-2 ${m.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  {m.role === "assistant" && renderAvatar("w-7 h-7 rounded-lg text-xs mt-0.5")}
                  <div className={`max-w-[85%] sm:max-w-[75%] space-y-1.5`}>
                    <div
                      className={`rounded-2xl px-4 py-2.5 text-sm whitespace-pre-wrap leading-relaxed ${
                        m.role === "user"
                          ? "bg-indigo-600 text-white rounded-br-xs"
                          : "bg-white border border-slate-200 text-slate-800 rounded-bl-xs shadow-2xs"
                      }`}
                    >
                      {m.content}
                    </div>
                    {m.role === "assistant" && (
                      <div className="flex flex-wrap gap-1.5 items-center">
                        {m.actions &&
                          m.actions.map((act, idx) => (
                            <div key={idx} className="inline-flex flex-wrap items-center gap-1.5">
                              <button
                                onClick={() => onNavigate(act.target_tab)}
                                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-medium cursor-pointer border ${
                                  act.status === "ok"
                                    ? "bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100"
                                    : "bg-rose-50 text-rose-700 border-rose-200"
                                }`}
                              >
                                <CheckCircle2 className="w-3 h-3" /> {act.summary} →
                              </button>
                              {/* AI 助手出模拟卷时，直接挂载可点击下载的 Word 试卷与答案胶囊 */}
                              {act.type === "generate_exam_word" && act.record_id && (
                                <>
                                  <a
                                    href={api.getStudioDocxDownloadUrl(act.record_id, "paper", false)}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200 hover:bg-indigo-100"
                                  >
                                    📄 下载 Word 试卷
                                  </a>
                                  <a
                                    href={api.getStudioDocxDownloadUrl(act.record_id, "answers", false)}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-amber-50 text-amber-800 border border-amber-200 hover:bg-amber-100"
                                  >
                                    ✅ 下载 Word 答案
                                  </a>
                                </>
                              )}
                            </div>
                          ))}
                        {m.channel === "web_papers" ? (
                          <button
                            type="button"
                            onClick={() => onNavigate("studio")}
                            className="min-h-11 px-3 rounded-lg bg-sky-50 text-sm text-sky-800 hover:bg-sky-100 cursor-pointer"
                          >
                            前往本地备卷
                          </button>
                        ) : (
                          <button
                            type="button"
                            onClick={() => handleSaveReplyToWrong(m.content)}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg text-[11px] font-medium bg-slate-100 text-slate-600 hover:bg-rose-50 hover:text-rose-700 cursor-pointer transition"
                            title="把这段讲解存进错题复盘本"
                          >
                            <Sparkles className="w-3 h-3" /> 一键收进错题本
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              ))
            )}
            {sending && (
              <div className="flex justify-start">
                <div className="rounded-2xl bg-white border border-slate-200 px-4 py-2.5 text-xs text-slate-400 inline-flex items-center gap-2">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-600" /> {botName}正在思考并同步工作台...
                </div>
              </div>
            )}
            <div ref={chatEndRef} />
          </div>

          {/* 阶段 4 快捷跨模块连线测试芯片 + 附图预览 + 发送栏（无语音输入） */}
          <div className="px-3 pt-2.5 pb-3 border-t border-slate-100 bg-white rounded-b-2xl space-y-2">
            <div className="flex flex-wrap gap-1.5">
              {[
                { label: "📖 翻笔记找答案", prompt: "翻翻我的知识笔记，帮我总结最近重点" },
                { label: "⚡ 抽背 2 张闪卡", prompt: "趁现在帮我抽背 2 张记忆闪卡" },
                { label: "🩺 查我的薄弱错题", prompt: "帮我查一下待复盘错题和红灯知识点" },
                { label: "🌤️ 查杭州今天天气", prompt: "帮我查一下杭州今天和明天天气，明天早八要带伞吗？" },
              ].map((chip) => (
                <button
                  key={chip.label}
                  type="button"
                  onClick={() => handleSendChat(chip.prompt)}
                  disabled={sending}
                  className="px-2.5 py-1 rounded-full bg-slate-100 hover:bg-indigo-50 text-slate-600 hover:text-indigo-700 text-[11px] font-medium cursor-pointer transition disabled:opacity-50"
                >
                  {chip.label}
                </button>
              ))}
            </div>

            {pendingImage && (
              <div className="flex items-center gap-2 p-2 rounded-xl bg-indigo-50/60 border border-indigo-200 w-fit">
                <img src={pendingImage.preview} alt="待发送图片" className="w-12 h-12 rounded-lg object-cover border border-white" />
                <span className="text-xs text-indigo-800 font-medium">已附带题目/通知图片</span>
                <button
                  type="button"
                  onClick={() => setPendingImage(null)}
                  className="p-1 rounded-lg text-indigo-500 hover:bg-indigo-100 cursor-pointer"
                  aria-label="移除图片"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            )}

            <div className="flex gap-2 items-center">
              <input
                ref={imageInputRef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) readImageFile(file);
                  e.target.value = "";
                }}
              />
              <button
                type="button"
                onClick={() => imageInputRef.current?.click()}
                className="p-2 rounded-xl border border-slate-200 text-slate-600 hover:bg-indigo-50 hover:text-indigo-600 cursor-pointer shrink-0"
                title="发图讲题或识别通知截图（也支持 Ctrl+V 粘贴截图）"
                aria-label="上传图片"
              >
                <ImagePlus className="w-4 h-4" />
              </button>
              <input
                type="text"
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                onPaste={(e) => {
                  const item = Array.from(e.clipboardData?.items || []).find((i) => i.type.startsWith("image/"));
                  const file = item?.getAsFile();
                  if (file) {
                    e.preventDefault();
                    readImageFile(file);
                  }
                }}
                onKeyDown={(e) => e.key === "Enter" && !e.shiftKey && handleSendChat()}
                placeholder={`给${botName}发消息或粘贴题目截图（可翻笔记、抽闪卡、查天气、记日程）...`}
                className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <button
                onClick={() => handleSendChat()}
                disabled={sending || (!chatInput.trim() && !pendingImage)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer shrink-0"
              >
                <Send className="w-4 h-4" /> 发送
              </button>
            </div>
          </div>
        </section>
      )}

      {/* ================= TAB 1.5：阶段 4 乐高 API 技能插槽 ================= */}
      {subTab === "skills" && (
        <LegoSkillsPanel onToast={(type, text) => setToast({ type, text })} />
      )}

      {/* ================= TAB 2：微信 / 机器人接入（ELI12 图文通关向导） ================= */}
      {subTab === "wechat" && botConfig && (
        <BotSetupWizard
          botConfig={botConfig}
          onRefresh={loadAll}
          onToast={(type, text) => setToast({ type, text })}
        />
      )}

      {/* ================= TAB 3：主动推送 & 早晚报 ================= */}
      {subTab === "push" && notif && (
        <div className="space-y-5">
          {/* 推送通道列表 */}
          <section className="rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="font-bold text-slate-900 text-sm">📣 主动通知发送通道（{notif.channels.length}）</h3>
                <p className="text-xs text-slate-400">支持同时开启多个通道，重要消息一网打尽</p>
              </div>
              <button
                onClick={() => openChannelModal()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" /> 新增推送通道
              </button>
            </div>

            {notif.channels.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-xs text-slate-400">
                尚未添加通道。只在本机接收可选 Windows 电脑弹窗。发送到其他设备前，请先测试并确认接收人。
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {notif.channels.map((ch) => (
                  <div key={ch.id} className="rounded-xl border border-slate-200 p-3.5 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                          <span className={`w-2 h-2 rounded-full ${ch.is_enabled ? "bg-emerald-500" : "bg-slate-300"}`} />
                          {ch.name}
                        </div>
                        <div className="text-[11px] text-slate-400">
                          {CHANNEL_TYPE_OPTIONS.find((o) => o.value === ch.channel_type)?.label || ch.channel_type}
                        </div>
                      </div>
                      <label className="text-xs text-slate-600 flex items-center gap-1 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={ch.is_enabled}
                          disabled={!ch.is_enabled && ch.channel_type !== "windows_toast" && !ch.confirmed_at}
                          onChange={async () => {
                            try {
                              await api.updatePushChannel(ch.id, { is_enabled: !ch.is_enabled });
                            } catch (err) {
                              setToast({ type: "err", text: err instanceof Error ? err.message : "切换通道失败" });
                            }
                            await loadAll();
                          }}
                        />
                        启用
                      </label>
                    </div>

                    <div className="flex flex-wrap gap-1">
                      {ch.scenes.map((sc) => (
                        <span key={sc} className="text-[10px] px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700">
                          {SCENE_OPTIONS.find((o) => o.key === sc)?.label || sc}
                        </span>
                      ))}
                    </div>

                    {ch.channel_type !== "windows_toast" && <Receipt channel={{...ch,channel_id:ch.id}} refresh={loadAll}/>}
                    {ch.last_tested_at && (
                      <div className={`text-[11px] ${ch.last_test_ok ? "text-emerald-600" : "text-rose-600"}`}>
                        上次测试（{ch.last_tested_at.slice(5, 16)}）：{ch.last_test_ok ? (ch.channel_type === "windows_toast" ? "已请求系统通知" : "平台已接受") : ch.last_error}
                      </div>
                    )}

                    <div className="flex justify-end gap-1.5 pt-1">
                      <button
                        onClick={async () => {
                          setTestingChannelId(ch.id);
                          try {
                            const res = await api.testPushChannel(ch.id);
                            setToast({
                              type: res.ok ? "ok" : "err",
                              text: res.ok ? `【${ch.name}】测试消息已发出，快去看看收到没！` : `发送失败：${res.error}`,
                            });
                            await loadAll();
                          } catch (err) {
                            setToast({ type: "err", text: err instanceof Error ? err.message : "测试失败，请重试" });
                          } finally {
                            setTestingChannelId(null);
                          }
                        }}
                        disabled={testingChannelId === ch.id}
                        className="px-2.5 py-1 rounded-lg bg-sky-50 text-sky-700 hover:bg-sky-100 text-xs font-medium cursor-pointer"
                      >
                        {testingChannelId === ch.id ? "发送中..." : "发条测试消息"}
                      </button>
                      <button
                        onClick={() => openChannelModal(ch)}
                        className="px-2.5 py-1 rounded-lg border border-slate-200 text-slate-600 text-xs cursor-pointer"
                      >
                        编辑
                      </button>
                      <button
                        onClick={async () => {
                          await api.deletePushChannel(ch.id);
                          await loadAll();
                        }}
                        className="p-1.5 rounded-lg border border-slate-200 text-slate-400 hover:text-rose-600 cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* 勿扰与早晚报规则 */}
          <section className="rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs space-y-4">
            <h3 className="font-bold text-slate-900 text-sm flex items-center gap-2">
              <Settings2 className="w-4 h-4 text-indigo-600" /> 勿扰时段与每日 AI 早晚报规则
            </h3>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3.5 space-y-2.5">
                <label className="flex items-center justify-between font-semibold text-slate-800 cursor-pointer">
                  <span className="inline-flex items-center gap-1.5">
                    <Moon className="w-4 h-4 text-indigo-500" /> 夜间勿扰保护（不吵睡觉）
                  </span>
                  <input type="checkbox" checked={dndEnabled} onChange={(e) => setDndEnabled(e.target.checked)} />
                </label>
                <div className="flex items-center gap-2 text-slate-600">
                  从
                  <input type="time" value={dndStart} onChange={(e) => setDndStart(e.target.value)} className="rounded-lg border border-slate-200 bg-white px-2 py-1" />
                  到次日
                  <input type="time" value={dndEnd} onChange={(e) => setDndEnd(e.target.value)} className="rounded-lg border border-slate-200 bg-white px-2 py-1" />
                </div>
                <label className="flex items-center gap-2 text-slate-700 pt-1 cursor-pointer">
                  <input type="checkbox" checked={coursePush} onChange={(e) => setCoursePush(e.target.checked)} />
                  开启上课前主动推送提醒
                </label>
                <label className="block text-slate-600">
                  DDL 提前几天预警（逗号分隔，0=当天）：
                  <input
                    type="text"
                    value={ddlDays}
                    onChange={(e) => setDdlDays(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5"
                  />
                </label>
              </div>

              <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3.5 space-y-3">
                <div className="flex items-center justify-between">
                  <label className="flex items-center gap-2 font-semibold text-slate-800 cursor-pointer">
                    <input type="checkbox" checked={morningOn} onChange={(e) => setMorningOn(e.target.checked)} />
                    ☀️ 每日学业早报
                  </label>
                  <div className="flex items-center gap-1.5">
                    <input
                      type="time"
                      value={morningTime}
                      onChange={(e) => setMorningTime(e.target.value)}
                      className="rounded-lg border border-slate-200 bg-white px-2 py-1"
                    />
                    <button
                      onClick={async () => setDigestPreview(await api.previewDailyDigest("morning"))}
                      className="px-2 py-1 rounded-lg bg-white border border-slate-200 text-indigo-700 cursor-pointer"
                    >
                      预览
                    </button>
                    <button
                      onClick={async () => {
                        const res = await api.sendDailyDigestNow("morning");
                        setToast({ type: "ok", text: `早报已试发！成功 ${res.sent_count} 个通道` });
                        await loadAll();
                      }}
                      className="px-2 py-1 rounded-lg bg-indigo-600 text-white cursor-pointer"
                    >
                      试发
                    </button>
                  </div>
                </div>

                <div className="flex items-center justify-between">
                  <label className="flex items-center gap-2 font-semibold text-slate-800 cursor-pointer">
                    <input type="checkbox" checked={eveningOn} onChange={(e) => setEveningOn(e.target.checked)} />
                    🌙 每日复盘晚报
                  </label>
                  <div className="flex items-center gap-1.5">
                    <input
                      type="time"
                      value={eveningTime}
                      onChange={(e) => setEveningTime(e.target.value)}
                      className="rounded-lg border border-slate-200 bg-white px-2 py-1"
                    />
                    <button
                      onClick={async () => setDigestPreview(await api.previewDailyDigest("evening"))}
                      className="px-2 py-1 rounded-lg bg-white border border-slate-200 text-indigo-700 cursor-pointer"
                    >
                      预览
                    </button>
                    <button
                      onClick={async () => {
                        const res = await api.sendDailyDigestNow("evening");
                        setToast({ type: "ok", text: `晚报已试发！成功 ${res.sent_count} 个通道` });
                        await loadAll();
                      }}
                      className="px-2 py-1 rounded-lg bg-indigo-600 text-white cursor-pointer"
                    >
                      试发
                    </button>
                  </div>
                </div>

                <div className="flex justify-end pt-1">
                  <button
                    onClick={handleSaveRules}
                    className="px-4 py-1.5 rounded-xl bg-indigo-600 text-white font-medium hover:bg-indigo-700 cursor-pointer"
                  >
                    保存规则设置
                  </button>
                </div>
              </div>
            </div>

            {digestPreview && (
              <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-4 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm text-indigo-900">{digestPreview.title}</span>
                  <button onClick={() => setDigestPreview(null)} className="text-xs text-slate-400 cursor-pointer">
                    收起
                  </button>
                </div>
                <pre className="text-xs text-slate-700 whitespace-pre-wrap font-sans leading-relaxed">{digestPreview.content}</pre>
              </div>
            )}
          </section>

          {/* 推送流水日志 */}
          <section className="rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs space-y-3">
            <h3 className="font-bold text-slate-900 text-sm">📜 最近推送流水日志</h3>
            {notif.logs.length === 0 ? (
              <div className="text-xs text-slate-400 py-4 text-center">暂无推送记录</div>
            ) : (
              <div className="space-y-1.5 max-h-64 overflow-y-auto text-xs">
                {notif.logs.map((lg) => (
                  <div key={lg.id} className="flex items-center justify-between gap-3 py-2 border-b border-slate-100 last:border-0">
                    <div className="min-w-0">
                      <div className="font-medium text-slate-800 truncate">
                        [{lg.channel_name || lg.scene}] {lg.title}
                      </div>
                      {lg.error_msg && <div className="text-[11px] text-rose-500 truncate">{lg.error_msg}</div>}
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-medium ${
                          lg.status === "sent"
                            ? "bg-emerald-50 text-emerald-700"
                            : lg.status === "skipped_dnd"
                            ? "bg-amber-50 text-amber-700"
                            : "bg-rose-50 text-rose-700"
                        }`}
                      >
                        {lg.status === "sent" ? "已发出" : lg.status === "skipped_dnd" ? "勿扰跳过" : "失败"}
                      </span>
                      <span className="text-[11px] text-slate-400">{lg.created_at.slice(5, 16)}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      {/* 新增 / 编辑推送通道弹窗 */}
      {showChannelModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full max-h-[90dvh] overflow-y-auto p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">{editingChannelId ? "编辑推送通道" : "新增推送通道"}</h3>
              <button onClick={() => setShowChannelModal(false)} className="p-1 text-slate-400 cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3 text-xs text-slate-500">
              <label className="block">
                通道名称
                <input
                  type="text"
                  value={chName}
                  onChange={(e) => setChName(e.target.value)}
                  placeholder="例如：我的微信提醒群"
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                />
              </label>

              {!editingChannelId && (
                <label className="block">
                  通道类型
                  <select
                    value={chType}
                    onChange={(e) => {
                      setChType(e.target.value as PushChannelType);
                      setChConfig({});
                    }}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800 bg-white"
                  >
                    {CHANNEL_TYPE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>
              )}

              {/* 动态渲染不同通道需要的参数 */}
              {(chType === "wecom_webhook" || chType === "dingtalk" || chType === "feishu" || chType === "custom_webhook") && (
                <label className="block">
                  Webhook URL
                  <input
                    type="text"
                    value={chConfig.webhook_url || ""}
                    onChange={(e) => setChConfig({ ...chConfig, webhook_url: e.target.value })}
                    placeholder="https://..."
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
              )}
              {(chType === "dingtalk" || chType === "feishu") && (
                <label className="block">
                  加签 Secret（若群机器人开启了加签校验则填）
                  <input
                    type="password"
                    value={chConfig.secret || ""}
                    onChange={(e) => setChConfig({ ...chConfig, secret: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
              )}
              {chType === "email_smtp" && (
                <>
                  <label className="block">
                    你的邮箱地址（如 123456@qq.com / xxx@163.com）
                    <input
                      type="email"
                      value={chConfig.email || ""}
                      onChange={(e) => setChConfig({ ...chConfig, email: e.target.value })}
                      placeholder="123456@qq.com"
                      className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                    />
                  </label>
                  <label className="block">
                    16 位 SMTP 授权码（在邮箱「设置 → 账号」生成，不是 QQ 密码）
                    <input
                      type="password"
                      value={chConfig.auth_code || ""}
                      onChange={(e) => setChConfig({ ...chConfig, auth_code: e.target.value })}
                      placeholder="16 位授权码"
                      className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                    />
                  </label>
                </>
              )}
              {chType === "pushplus" && (
                <label className="block">
                  PushPlus Token
                  <input
                    type="password"
                    value={chConfig.token || ""}
                    onChange={(e) => setChConfig({ ...chConfig, token: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
              )}
              {chType === "serverchan" && (
                <label className="block">
                  Server酱 SendKey
                  <input
                    type="password"
                    value={chConfig.sendkey || ""}
                    onChange={(e) => setChConfig({ ...chConfig, sendkey: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
              )}
              {chType === "ntfy" && (
                <>
                  <label className="block">
                    频道 Topic 名称（建议起复杂一点）
                    <input
                      type="text"
                      value={chConfig.topic || ""}
                      onChange={(e) => setChConfig({ ...chConfig, topic: e.target.value })}
                      placeholder="scholarpilot_tom_xxxx"
                      className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                    />
                  </label>
                  <label className="block">
                    服务器地址（默认 https://ntfy.sh）
                    <input
                      type="text"
                      value={chConfig.server_url || "https://ntfy.sh"}
                      onChange={(e) => setChConfig({ ...chConfig, server_url: e.target.value })}
                      className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                    />
                  </label>
                </>
              )}
              {chType === "bark" && (
                <label className="block">
                  Bark Device Key
                  <input
                    type="password"
                    value={chConfig.device_key || ""}
                    onChange={(e) => setChConfig({ ...chConfig, device_key: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
              )}
              {["wecom_app", "feishu_app", "dingtalk_app", "wechat_mp_app"].includes(chType) && (
                <div className="rounded-xl bg-emerald-50 p-3 text-emerald-800">
                  应用提醒只发给已配对的个人账号。请先在“微信 / 机器人接入”中完成私聊配对，再测试通道。
                </div>
              )}
              {["wecom_webhook", "dingtalk", "feishu"].includes(chType) && (
                <p className="text-amber-800">群内成员都能看到提醒。请核对群成员和消息内容后再发送。</p>
              )}
              {chType === "windows_toast" && (
                <div className="rounded-xl bg-slate-50 p-3 text-slate-600">
                  无需填写密钥，保存后直接点「发条测试消息」就能在电脑右下角看到系统通知！
                </div>
              )}

              <div className="space-y-1.5 pt-1">
                <div className="font-medium text-slate-700">接收哪些场景的通知？</div>
                <div className="flex flex-wrap gap-2">
                  {SCENE_OPTIONS.map((sc) => {
                    const checked = chScenes.includes(sc.key);
                    return (
                      <label key={sc.key} className="inline-flex items-center gap-1 text-slate-700 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() =>
                            setChScenes(checked ? chScenes.filter((x) => x !== sc.key) : [...chScenes, sc.key])
                          }
                        />
                        {sc.label}
                      </label>
                    );
                  })}
                </div>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button onClick={() => setShowChannelModal(false)} className="px-4 py-2 rounded-xl border border-slate-200 text-sm cursor-pointer">
                取消
              </button>
              <button
                onClick={handleSaveChannel}
                disabled={!chName.trim()}
                className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 cursor-pointer"
              >
                保存通道
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
