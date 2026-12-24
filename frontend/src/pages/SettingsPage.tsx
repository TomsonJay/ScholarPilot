import { useCallback, useEffect, useRef, useState } from "react";
import {
  Camera,
  CheckCircle2,
  Copy,
  Database,
  Dices,
  Download,
  ExternalLink,
  Eye,
  EyeOff,
  Globe,
  KeyRound,
  Loader2,
  Lock,
  Plus,
  QrCode,
  RotateCcw,
  ShieldCheck,
  Smartphone,
  Trash2,
  Unlock,
  Upload,
  Wifi,
  X,
  Zap,
} from "lucide-react";
import { api } from "../api";
import type {
  BackupSnapshot,
  BotConfig,
  LLMProfile,
  LLMProvider,
  LLMRole,
  RemoteStatusResponse,
  SettingsResponse,
} from "../types";

interface Props {
  onDataChanged: () => void;
}

export function SettingsPage({ onDataChanged }: Props) {
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const [loading, setLoading] = useState(true);

  // 基础设置表单状态
  const [semesterStart, setSemesterStart] = useState("");
  const [reminderMinutes, setReminderMinutes] = useState(15);
  const [appTitle, setAppTitle] = useState("");

  // 大模型新增/编辑弹窗状态
  const [showModal, setShowModal] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [formName, setFormName] = useState("");
  const [formProvider, setFormProvider] = useState<LLMProvider>("deepseek");
  const [formBaseUrl, setFormBaseUrl] = useState("");
  const [formApiKey, setFormApiKey] = useState("");
  const [formModelName, setFormModelName] = useState("");
  const [formRole, setFormRole] = useState<LLMRole>("both");
  const [formVision, setFormVision] = useState(false);

  // 连通性测试结果与页面提示
  const [testingId, setTestingId] = useState<number | null>(null);
  const [testResults, setTestResults] = useState<
    Record<number, { ok: boolean; latency_ms: number; reply: string; error: string | null }>
  >({});
  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // 外网随行与个人密码锁状态
  const [remote, setRemote] = useState<RemoteStatusResponse | null>(null);
  const [authPasswordInput, setAuthPasswordInput] = useState("");
  const [currentPasswordInput, setCurrentPasswordInput] = useState("");
  const [showAuthPassword, setShowAuthPassword] = useState(false);
  const [savingAuth, setSavingAuth] = useState(false);

  const [tunnelMode, setTunnelMode] = useState<"quick" | "named">("quick");
  const [tunnelTokenInput, setTunnelTokenInput] = useState("");
  const [customUrlInput, setCustomUrlInput] = useState("");
  const [autoStartTunnel, setAutoStartTunnel] = useState(false);
  const [togglingTunnel, setTogglingTunnel] = useState(false);
  const [savingTunnelConfig, setSavingTunnelConfig] = useState(false);

  // 局域网地址扫码预览状态
  const [lanQrPreview, setLanQrPreview] = useState<{ url: string; qr_svg: string } | null>(null);
  // 阶段 3：快捷投喂入口信息（用于展示 Webhook Token 与一键书签）
  const [botInfo, setBotInfo] = useState<BotConfig | null>(null);
  // 阶段 4：数据保险箱 2.0（本地快照列表与 ZIP 一键安全还原）
  const [snapshots, setSnapshots] = useState<BackupSnapshot[]>([]);
  const [snapBusy, setSnapBusy] = useState(false);
  const [restoringZip, setRestoringZip] = useState(false);
  const restoreFileRef = useRef<HTMLInputElement | null>(null);

  // 将后端返回的外网随行状态同步到本地表单（不覆盖用户正在输入的空白密码框）
  const applyRemoteState = useCallback((r: RemoteStatusResponse) => {
    setRemote(r);
    setTunnelMode(r.tunnel_mode);
    setCustomUrlInput(r.custom_url || "");
    setAutoStartTunnel(r.auto_start);
  }, []);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    try {
      const [res, remoteRes, botRes, snapRes] = await Promise.all([
        api.getSettings(),
        api.getRemoteStatus(),
        api.getBotConfig().catch(() => null),
        api.listBackupSnapshots().catch(() => ({ snapshots: [], backups_dir: "" })),
      ]);
      setSettings(res);
      setSemesterStart(res.app_settings.semester_start_date);
      setReminderMinutes(res.app_settings.reminder_minutes_before);
      setAppTitle(res.app_settings.app_title);
      applyRemoteState(remoteRes);
      if (botRes) setBotInfo(botRes);
      setSnapshots(snapRes.snapshots || []);
    } finally {
      setLoading(false);
    }
  }, [applyRemoteState]);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  // 当隧道处于 starting 连接中时，每 2 秒自动轮询一次直至连通或报错
  useEffect(() => {
    if (remote?.tunnel.status !== "starting") return;
    const timer = window.setInterval(async () => {
      try {
        const latest = await api.getRemoteStatus();
        applyRemoteState(latest);
      } catch {
        // 轮询瞬时失败时忽略，等待下一轮
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [remote?.tunnel.status, applyRemoteState]);

  // 点击厂商快捷预设按钮，自动填好 Base URL、默认模型与识图能力标记
  const openPresetModal = (providerKey: LLMProvider) => {
    const preset = settings?.provider_presets[providerKey];
    setEditingId(null);
    setFormProvider(providerKey);
    setFormName(preset ? preset.name : "自定义大模型");
    setFormBaseUrl(preset ? preset.base_url : "");
    setFormModelName(preset ? preset.default_model : "");
    setFormApiKey("");
    setFormRole("both");
    setFormVision(preset ? preset.supports_vision : false);
    setShowModal(true);
  };

  const openEditModal = (p: LLMProfile) => {
    setEditingId(p.id);
    setFormProvider(p.provider);
    setFormName(p.name);
    setFormBaseUrl(p.base_url);
    setFormModelName(p.model_name);
    setFormApiKey("");
    setFormRole(p.role);
    setFormVision(p.supports_vision);
    setShowModal(true);
  };

  const handleSaveLLM = async () => {
    if (!formName.trim() || !formBaseUrl.trim() || !formModelName.trim()) return;
    if (!editingId && !formApiKey.trim()) {
      setToast({ type: "err", text: "新增配置时请填入 API Key！" });
      return;
    }

    setToast(null);
    try {
      if (editingId) {
        await api.updateLLMProfile(editingId, {
          name: formName.trim(),
          provider: formProvider,
          base_url: formBaseUrl.trim(),
          api_key: formApiKey.trim() || undefined,
          model_name: formModelName.trim(),
          role: formRole,
          supports_vision: formVision,
        });
      } else {
        await api.createLLMProfile({
          name: formName.trim(),
          provider: formProvider,
          base_url: formBaseUrl.trim(),
          api_key: formApiKey.trim(),
          model_name: formModelName.trim(),
          role: formRole,
          supports_vision: formVision,
          is_active: true,
        });
      }
      setShowModal(false);
      setToast({ type: "ok", text: "大模型配置已保存！建议点一下「测试连接」验证 Key 是否畅通。" });
      await loadSettings();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "保存模型失败" });
    }
  };

  const handleTestLLM = async (id: number) => {
    setTestingId(id);
    try {
      const res = await api.testLLMProfile(id);
      setTestResults((prev) => ({ ...prev, [id]: res }));
    } finally {
      setTestingId(null);
    }
  };

  const handleToggleActive = async (p: LLMProfile) => {
    await api.updateLLMProfile(p.id, { is_active: !p.is_active });
    await loadSettings();
    onDataChanged();
  };

  const handleDeleteLLM = async (id: number) => {
    await api.deleteLLMProfile(id);
    await loadSettings();
    onDataChanged();
  };

  const handleSaveAppSettings = async () => {
    try {
      await api.updateAppSettings({
        semester_start_date: semesterStart,
        reminder_minutes_before: Number(reminderMinutes),
        app_title: appTitle,
      });
      setToast({ type: "ok", text: "学期与提醒设置已更新！" });
      await loadSettings();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "保存基础设置失败" });
    }
  };

  const handleCopy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setToast({ type: "ok", text: `已复制访问地址：${text}` });
    } catch {
      setToast({ type: "err", text: "浏览器限制自动复制，请手动长按选中复制" });
    }
  };

  // 生成易读的 8 位随机访问口令（避开易混淆的 0/O/1/l）
  const handleGeneratePasscode = () => {
    const chars = "abcdefghjkmnpqrstuvwxyz23456789";
    let code = "sp";
    for (let i = 0; i < 6; i += 1) {
      code += chars[Math.floor(Math.random() * chars.length)];
    }
    setAuthPasswordInput(code);
    setShowAuthPassword(true);
  };

  // 保存或开启个人访问密码锁
  const handleEnableAuth = async () => {
    setSavingAuth(true);
    setToast(null);
    try {
      const updated = await api.updateRemoteAuth({
        enabled: true,
        password: authPasswordInput.trim() || undefined,
        current_password: currentPasswordInput.trim() || undefined,
      });
      applyRemoteState(updated);
      setAuthPasswordInput("");
      setCurrentPasswordInput("");
      setToast({
        type: "ok",
        text: "个人访问密码锁已开启！本机免密直连，外网或手机访问需凭此口令解锁。",
      });
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "设置密码锁失败" });
    } finally {
      setSavingAuth(false);
    }
  };

  // 关闭个人访问密码锁（需先关闭外网随行）
  const handleDisableAuth = async () => {
    setSavingAuth(true);
    setToast(null);
    try {
      const updated = await api.updateRemoteAuth({ enabled: false });
      applyRemoteState(updated);
      setToast({ type: "ok", text: "已关闭个人访问密码锁。" });
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "关闭密码锁失败" });
    } finally {
      setSavingAuth(false);
    }
  };

  // 保存隧道模式（临时免费 / 固定域名）与开机自启配置
  const handleSaveTunnelConfig = async (nextAutoStart?: boolean) => {
    setSavingTunnelConfig(true);
    setToast(null);
    try {
      const updated = await api.updateRemoteConfig({
        tunnel_mode: tunnelMode,
        tunnel_token: tunnelTokenInput.trim() || undefined,
        custom_url: customUrlInput.trim(),
        auto_start: nextAutoStart !== undefined ? nextAutoStart : autoStartTunnel,
      });
      applyRemoteState(updated);
      setTunnelTokenInput("");
      setToast({ type: "ok", text: "外网随行通道配置已保存！" });
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "保存通道配置失败" });
    } finally {
      setSavingTunnelConfig(false);
    }
  };

  // 一键开启或关闭 Cloudflare 外网随行通道
  const handleToggleTunnel = async () => {
    if (!remote) return;
    setTogglingTunnel(true);
    setToast(null);
    try {
      const isActive = remote.tunnel.status === "running" || remote.tunnel.status === "starting";
      const updated = isActive
        ? await api.stopRemoteTunnel()
        : await api.startRemoteTunnel({
            tunnel_mode: tunnelMode,
            tunnel_token: tunnelTokenInput.trim() || undefined,
            custom_url: customUrlInput.trim() || undefined,
          });
      applyRemoteState(updated);
      if (!isActive && updated.tunnel_mode === "named") {
        setTunnelTokenInput("");
      }
      setToast({
        type: "ok",
        text: isActive
          ? "已关闭外网随行通道，当前仅限本机和局域网访问。"
          : updated.tunnel.status === "running"
          ? "外网随行已打通！现在用手机扫码就能跨网访问啦～"
          : "正在连接 Cloudflare 节点，请稍候...",
      });
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "操作外网通道失败" });
    } finally {
      setTogglingTunnel(false);
    }
  };

  // 点击局域网地址旁的二维码按钮时，向后端请求对应离线 SVG 二维码
  const handlePreviewLanQr = async (url: string) => {
    if (lanQrPreview?.url === url) {
      setLanQrPreview(null);
      return;
    }
    try {
      const res = await api.getRemoteQr(url);
      setLanQrPreview({ url: res.url, qr_svg: res.qr_svg });
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "生成二维码失败" });
    }
  };

  if (loading || !settings) {
    return <div className="py-12 text-center text-slate-400 text-sm">正在读取系统设置...</div>;
  }

  const presetModels = settings.provider_presets[formProvider]?.models || [];

  return (
    <div className="space-y-6">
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

      {/* 1. 大模型 API Key 配置中心 */}
      <section className="rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="font-bold text-slate-900 flex items-center gap-2">
              <KeyRound className="w-5 h-5 text-indigo-600" /> 大模型 API Key 配置中心
            </h2>
            <p className="text-xs text-slate-500 mt-1">
              支持同时配置 DeepSeek（DeepSeek-V4.1-Flash 已原生支持识图）与 Google Gemini，全部保存在本地 SQLite。
            </p>
          </div>
        </div>

        {/* 快捷添加预设按钮 */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <button
            onClick={() => openPresetModal("deepseek")}
            className="rounded-xl border border-indigo-200 bg-indigo-50/60 hover:bg-indigo-100/70 p-3 text-left transition cursor-pointer"
          >
            <div className="font-semibold text-sm text-indigo-900 flex items-center gap-1.5">
              <Plus className="w-4 h-4" /> 配置 DeepSeek
            </div>
            <div className="text-[11px] text-indigo-700 mt-0.5">支持 DeepSeek-V4.1-Flash 识图与日常整理</div>
          </button>

          <button
            onClick={() => openPresetModal("gemini")}
            className="rounded-xl border border-sky-200 bg-sky-50/60 hover:bg-sky-100/70 p-3 text-left transition cursor-pointer"
          >
            <div className="font-semibold text-sm text-sky-900 flex items-center gap-1.5">
              <Plus className="w-4 h-4" /> 配置 Google Gemini
            </div>
            <div className="text-[11px] text-sky-700 mt-0.5">支持课表截图识别，AI Studio 可领免费 Key</div>
          </button>

          <button
            onClick={() => openPresetModal("openai_compatible")}
            className="rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 p-3 text-left transition cursor-pointer"
          >
            <div className="font-semibold text-sm text-slate-900 flex items-center gap-1.5">
              <Plus className="w-4 h-4" /> OpenAI 兼容 / 中转站
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">Kimi、智谱、硅基流动或自定义中转接口</div>
          </button>
        </div>

        {/* 贴心提示：如何确认或申请 Gemini API Key */}
        <div className="rounded-xl bg-slate-50 border border-slate-200/70 p-3.5 text-xs text-slate-600 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <span>
            💡 <b>不确定自己有没有 Gemini API Key？</b> 登录 Google AI Studio 看一眼就知道了，免费额度用来整理个人知识和识课表非常充裕：
          </span>
          <a
            href="https://aistudio.google.com/apikey"
            target="_blank"
            rel="noreferrer"
            className="shrink-0 inline-flex items-center gap-1 text-indigo-600 font-medium hover:underline"
          >
            打开 Google AI Studio <ExternalLink className="w-3.5 h-3.5" />
          </a>
        </div>

        {/* 已配置模型列表 */}
        {settings.llm_profiles.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-300 py-8 text-center text-slate-400 text-sm">
            还没有添加任何 API Key，点击上方任意卡片即可 10 秒完成接入～
          </div>
        ) : (
          <div className="space-y-3">
            {settings.llm_profiles.map((p) => {
              const testRes = testResults[p.id];
              return (
                <div
                  key={p.id}
                  className="rounded-xl border border-slate-200 p-3.5 flex flex-col gap-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-sm text-slate-900">{p.name}</span>
                        <span className="text-[11px] px-2 py-0.5 rounded-md bg-slate-100 text-slate-600">
                          {p.model_name}
                        </span>
                        <span className="text-[11px] px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700">
                          {p.role === "fast" ? "日常整理" : p.role === "strong" ? "深度解读" : "全能通用"}
                        </span>
                        {p.supports_vision && (
                          <span className="text-[11px] px-2 py-0.5 rounded-md bg-sky-50 text-sky-700">
                            支持识图
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-slate-400 mt-1">
                        Key：{p.masked_key} · 接口：{p.base_url}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        onClick={() => handleTestLLM(p.id)}
                        disabled={testingId === p.id}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-50 text-emerald-700 hover:bg-emerald-100 text-xs font-medium cursor-pointer"
                      >
                        <Zap className="w-3.5 h-3.5" />
                        {testingId === p.id ? "测试中..." : "测试连接"}
                      </button>
                      <button
                        onClick={() => handleToggleActive(p)}
                        className={`px-2.5 py-1.5 rounded-lg text-xs font-medium cursor-pointer ${
                          p.is_active ? "bg-indigo-600 text-white" : "bg-slate-200 text-slate-600"
                        }`}
                      >
                        {p.is_active ? "已启用" : "已停用"}
                      </button>
                      <button
                        onClick={() => openEditModal(p)}
                        className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs text-slate-600 hover:bg-slate-50 cursor-pointer"
                      >
                        编辑
                      </button>
                      <button
                        onClick={() => handleDeleteLLM(p.id)}
                        className="p-1.5 rounded-lg text-rose-500 hover:bg-rose-50 cursor-pointer"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>

                  {testRes && (
                    <div
                      className={`text-xs px-3 py-2 rounded-lg ${
                        testRes.ok ? "bg-emerald-50 text-emerald-800" : "bg-rose-50 text-rose-700"
                      }`}
                    >
                      {testRes.ok
                        ? `✅ 连接成功（耗时 ${testRes.latency_ms} ms）· 模型回复：${testRes.reply}`
                        : `❌ 连接失败（${testRes.latency_ms} ms）：${testRes.error}`}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* 2. 学期与上课提醒设置 */}
      <section className="rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs space-y-4">
        <h2 className="font-bold text-slate-900">学期校准与上课提醒</h2>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
          <label className="block">
            <span className="text-xs text-slate-500">开学第一周周一日期</span>
            <input
              type="date"
              value={semesterStart}
              onChange={(e) => setSemesterStart(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2"
            />
          </label>
          <label className="block">
            <span className="text-xs text-slate-500">课前提前提醒（分钟）</span>
            <input
              type="number"
              min={0}
              max={120}
              value={reminderMinutes}
              onChange={(e) => setReminderMinutes(Number(e.target.value))}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2"
            />
          </label>
          <label className="block">
            <span className="text-xs text-slate-500">工作台显示名称</span>
            <input
              type="text"
              value={appTitle}
              onChange={(e) => setAppTitle(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2"
            />
          </label>
        </div>
        <button
          onClick={handleSaveAppSettings}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 cursor-pointer"
        >
          <CheckCircle2 className="w-4 h-4" /> 保存基础设置
        </button>
      </section>

      {/* 3. 🌐 外网随行与手机扫码直连（含个人访问密码锁） */}
      {remote && (
        <section className="rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="font-bold text-slate-900 flex items-center gap-2">
                <Globe className="w-5 h-5 text-indigo-600" /> 外网随行与手机扫码直连
              </h2>
              <p className="text-xs text-slate-500 mt-1 leading-relaxed">
                出门用 4G/5G 或换到其他 Wi-Fi 也能安全连回家里的 ScholarPilot：电脑端自带加密隧道出站，无需公网 IP 或折腾路由器。
              </p>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold ${
                remote.tunnel.status === "running"
                  ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                  : remote.tunnel.status === "starting"
                  ? "bg-amber-50 text-amber-700 border border-amber-200"
                  : remote.tunnel.status === "error"
                  ? "bg-rose-50 text-rose-700 border border-rose-200"
                  : "bg-slate-100 text-slate-600"
              }`}
            >
              <span
                className={`w-2 h-2 rounded-full ${
                  remote.tunnel.status === "running"
                    ? "bg-emerald-500"
                    : remote.tunnel.status === "starting"
                    ? "bg-amber-500 animate-pulse"
                    : remote.tunnel.status === "error"
                    ? "bg-rose-500"
                    : "bg-slate-400"
                }`}
              />
              {remote.tunnel.status === "running"
                ? "外网随行运行中"
                : remote.tunnel.status === "starting"
                ? "正在打通外网..."
                : remote.tunnel.status === "error"
                ? "连接异常"
                : "未开启"}
            </span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* 左列：个人访问密码锁 + 外网通道控制 */}
            <div className="lg:col-span-7 space-y-4">
              {/* A. 个人访问密码锁 */}
              <div className="rounded-2xl border border-slate-200/90 bg-slate-50/70 p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-sm text-slate-900 flex items-center gap-1.5">
                    {remote.auth_enabled ? (
                      <Lock className="w-4 h-4 text-emerald-600" />
                    ) : (
                      <Unlock className="w-4 h-4 text-amber-600" />
                    )}
                    第 1 步：个人访问密码锁
                  </div>
                  <span
                    className={`text-[11px] px-2.5 py-0.5 rounded-full font-medium ${
                      remote.auth_enabled
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {remote.auth_enabled ? "已开启 · 本机免密 / 外网需口令" : "未开启 · 开启外网前必设"}
                  </span>
                </div>

                <p className="text-xs text-slate-500 leading-relaxed">
                  开启外网访问前必须先设一个个人口令，用来保护你的笔记与大模型 API Key；在电脑本地打开 <code className="px-1 py-0.5 rounded bg-white border border-slate-200">127.0.0.1:{window.location.port}</code> 永远免密。
                </p>

                {!remote.is_local && remote.has_password && (
                  <input
                    type="password"
                    value={currentPasswordInput}
                    onChange={(e) => setCurrentPasswordInput(e.target.value)}
                    placeholder="当前口令（外网修改口令时需验证）"
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
                  />
                )}

                <div className="flex flex-wrap items-center gap-2">
                  <div className="relative flex-1 min-w-[180px]">
                    <input
                      type={showAuthPassword ? "text" : "password"}
                      value={authPasswordInput}
                      onChange={(e) => setAuthPasswordInput(e.target.value)}
                      placeholder={
                        remote.has_password
                          ? "输入新口令（至少 4 位，留空则沿用原口令）"
                          : "设置至少 4 位个人口令（可点右侧随机生成）"
                      }
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 pr-9 text-xs text-slate-800"
                    />
                    <button
                      type="button"
                      onClick={() => setShowAuthPassword((v) => !v)}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 cursor-pointer"
                      title={showAuthPassword ? "隐藏" : "显示"}
                    >
                      {showAuthPassword ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                    </button>
                  </div>

                  <button
                    type="button"
                    onClick={handleGeneratePasscode}
                    className="inline-flex items-center gap-1 px-2.5 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-100 text-xs text-slate-700 cursor-pointer"
                    title="随机生成一组 8 位好记口令"
                  >
                    <Dices className="w-3.5 h-3.5 text-indigo-600" /> 随机生成
                  </button>

                  <button
                    type="button"
                    onClick={handleEnableAuth}
                    disabled={savingAuth || (!remote.has_password && authPasswordInput.trim().length < 4)}
                    className="inline-flex items-center gap-1 px-3.5 py-2 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold disabled:opacity-50 cursor-pointer"
                  >
                    <ShieldCheck className="w-3.5 h-3.5" />
                    {savingAuth
                      ? "保存中..."
                      : remote.auth_enabled
                      ? authPasswordInput.trim()
                        ? "更新口令"
                        : "已开启保护"
                      : "保存并开启密码锁"}
                  </button>

                  {remote.auth_enabled && (
                    <button
                      type="button"
                      onClick={handleDisableAuth}
                      disabled={savingAuth || remote.tunnel.status === "running" || remote.tunnel.status === "starting"}
                      title={
                        remote.tunnel.status === "running"
                          ? "请先关闭外网通道再关闭密码锁"
                          : "关闭个人访问密码锁"
                      }
                      className="px-2.5 py-2 rounded-xl border border-slate-200 bg-white text-slate-500 hover:text-rose-600 text-xs disabled:opacity-40 cursor-pointer"
                    >
                      关闭锁
                    </button>
                  )}
                </div>
              </div>

              {/* B. 外网随行模式与一键开关 */}
              <div className="rounded-2xl border border-slate-200/90 p-4 space-y-3.5">
                <div className="font-semibold text-sm text-slate-900">第 2 步：选择外网随行通道并一键开启</div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setTunnelMode("quick")}
                    className={`rounded-xl border p-3 text-left transition cursor-pointer ${
                      tunnelMode === "quick"
                        ? "border-indigo-500 bg-indigo-50/70"
                        : "border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <div className="font-semibold text-xs text-slate-900">⚡ 零配置免费通道（内置秒连 · 推荐）</div>
                    <div className="text-[11px] text-slate-500 mt-1">
                      无需域名、无需额外软件，自动走内置加密通道（备选 Cloudflare）；换 Wi-Fi 10 分钟内自动重连且网址不变，关闭重开会换新网址。
                    </div>
                  </button>

                  <button
                    type="button"
                    onClick={() => setTunnelMode("named")}
                    className={`rounded-xl border p-3 text-left transition cursor-pointer ${
                      tunnelMode === "named"
                        ? "border-indigo-500 bg-indigo-50/70"
                        : "border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <div className="font-semibold text-xs text-slate-900">📌 固定域名通道（永不变网址）</div>
                    <div className="text-[11px] text-slate-500 mt-1">
                      填入 Cloudflare Tunnel Token 与自有域名，重启电脑和换网络网址永远不变。
                    </div>
                  </button>
                </div>

                {tunnelMode === "named" && (
                  <div className="space-y-2.5 rounded-xl bg-slate-50 border border-slate-200/80 p-3 text-xs">
                    <label className="block text-slate-600">
                      固定访问网址（如 https://study.你的域名.com）
                      <input
                        type="text"
                        value={customUrlInput}
                        onChange={(e) => setCustomUrlInput(e.target.value)}
                        placeholder="https://study.example.com"
                        className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
                      />
                    </label>
                    <label className="block text-slate-600">
                      Cloudflare Tunnel Token{" "}
                      {remote.has_tunnel_token ? `（已保存：${remote.masked_tunnel_token}，留空保持不变）` : ""}
                      <input
                        type="password"
                        value={tunnelTokenInput}
                        onChange={(e) => setTunnelTokenInput(e.target.value)}
                        placeholder={remote.has_tunnel_token ? "如需更换请粘贴新 Token" : "粘贴 eyJhIjoi... 开头的隧道 Token"}
                        className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
                      />
                    </label>
                    <button
                      type="button"
                      onClick={() => handleSaveTunnelConfig()}
                      disabled={savingTunnelConfig}
                      className="px-3 py-1.5 rounded-lg bg-slate-800 text-white hover:bg-slate-900 font-medium cursor-pointer disabled:opacity-50"
                    >
                      {savingTunnelConfig ? "保存中..." : "保存固定域名配置"}
                    </button>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                  <label className="inline-flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={autoStartTunnel}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        setAutoStartTunnel(checked);
                        handleSaveTunnelConfig(checked);
                      }}
                      className="rounded border-slate-300"
                    />
                    每次启动 ScholarPilot 时自动开启外网随行
                  </label>

                  <button
                    type="button"
                    onClick={handleToggleTunnel}
                    // quick 模式已内置纯 Python 通道，仅在固定域名模式且缺少 cloudflared 时禁用启动按钮
                    disabled={togglingTunnel || (tunnelMode === "named" && !remote.tunnel.cloudflared_available)}
                    className={`inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl text-xs sm:text-sm font-semibold transition cursor-pointer disabled:opacity-50 ${
                      remote.tunnel.status === "running" || remote.tunnel.status === "starting"
                        ? "bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-100"
                        : "bg-indigo-600 text-white hover:bg-indigo-700 shadow-xs"
                    }`}
                  >
                    {(togglingTunnel || remote.tunnel.status === "starting") && (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    )}
                    {remote.tunnel.status === "running"
                      ? "关闭外网通道"
                      : remote.tunnel.status === "starting"
                      ? "正在打通外网..."
                      : "一键开启外网随行"}
                  </button>
                </div>

                {tunnelMode === "named" && !remote.tunnel.cloudflared_available && (
                  <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs text-amber-800">
                    固定域名模式需要本机 <code>cloudflared.exe</code>，请先安装或放到项目 <code>bin/cloudflared.exe</code> 后刷新页面。
                  </div>
                )}

                {remote.tunnel.status === "error" && remote.tunnel.last_error && (
                  <div className="rounded-xl bg-rose-50 border border-rose-200 p-3 text-xs text-rose-700 space-y-1">
                    <div className="font-semibold">外网通道未能连上：{remote.tunnel.last_error}</div>
                    <div className="text-[11px] opacity-80">
                      提示：若处于校园网或代理环境，可检查本机能否访问 Cloudflare 边缘节点后再次点击开启。
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* 右列：手机扫码即连卡片 */}
            <div className="lg:col-span-5 rounded-2xl border border-slate-200/90 bg-gradient-to-br from-indigo-50/50 via-white to-sky-50/50 p-5 flex flex-col justify-between space-y-4">
              {remote.tunnel.status === "running" && remote.tunnel.public_url ? (
                <>
                  <div className="space-y-3 text-center">
                    <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-100 text-emerald-800 text-xs font-semibold">
                      📱 手机扫码直接连回家
                      {remote.tunnel.provider === "hostc"
                        ? " · 内置高速通道"
                        : remote.tunnel.provider === "cloudflared"
                        ? " · Cloudflare 通道"
                        : ""}
                    </div>

                    {remote.qr_svg && (
                      <div
                        className="mx-auto w-44 h-44 rounded-2xl bg-white border border-slate-200 p-2.5 shadow-xs flex items-center justify-center [&>svg]:w-full [&>svg]:h-full"
                        dangerouslySetInnerHTML={{ __html: remote.qr_svg }}
                      />
                    )}

                    <div className="rounded-xl bg-white border border-slate-200 px-3 py-2 text-xs font-mono text-slate-700 break-all">
                      {remote.tunnel.public_url}
                    </div>

                    <div className="flex items-center justify-center gap-2">
                      <button
                        type="button"
                        onClick={() => handleCopy(remote.tunnel.public_url)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-medium cursor-pointer"
                      >
                        <Copy className="w-3.5 h-3.5" /> 复制外网地址
                      </button>
                      <a
                        href={remote.tunnel.public_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 text-xs font-medium"
                      >
                        <ExternalLink className="w-3.5 h-3.5" /> 打开测试
                      </a>
                    </div>
                  </div>

                  <div className="rounded-xl bg-white/90 border border-slate-200/80 p-3 text-[11px] text-slate-600 space-y-1 leading-relaxed">
                    <div>1. 手机（即使用 5G 流量）微信或浏览器扫一扫上方二维码</div>
                    <div>2. 输入第 1 步设好的个人口令解锁（30 天免重复输）</div>
                    <div>3. 浏览器菜单点「添加到主屏幕」，秒变独立 App；电脑切 Wi-Fi 会自动重连，保持电脑开机不休眠即可</div>
                  </div>
                </>
              ) : (
                <div className="h-full flex flex-col items-center justify-center text-center py-8 space-y-2.5">
                  <div className="w-12 h-12 rounded-2xl bg-indigo-100 text-indigo-600 flex items-center justify-center">
                    <QrCode className="w-6 h-6" />
                  </div>
                  <div className="font-semibold text-sm text-slate-800">外网直连二维码</div>
                  <p className="text-xs text-slate-500 max-w-xs leading-relaxed">
                    在左侧设好个人口令并点击「一键开启外网随行」后，这里会立刻生成专属加密 HTTPS 网址与手机二维码，出门用 5G 也能随时背闪卡、记错题。
                  </p>
                </div>
              )}
            </div>
          </div>
        </section>
      )}

      {/* 4. 安卓手机同 Wi-Fi 访问 & 本地数据管理 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <section className="rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs space-y-3">
          <h2 className="font-bold text-slate-900 flex items-center gap-2">
            <Smartphone className="w-5 h-5 text-sky-600" /> 同 Wi-Fi 局域网直连（零延迟）
          </h2>
          <p className="text-xs text-slate-500 leading-relaxed">
            如果手机和电脑刚好连着同一个 Wi-Fi，优先扫或打开下面局域网地址，本地直连不绕云端，速度最快！
          </p>
          {settings.lan_urls.length === 0 ? (
            <div className="text-xs text-slate-400">当前仅本机访问。手机同网使用时请先设置口令，再停止服务并用 start.ps1 -Lan 启动。</div>
          ) : (
            <div className="space-y-2">
              {settings.lan_urls.map((url) => (
                <div
                  key={url}
                  className="flex items-center justify-between gap-2 rounded-xl bg-slate-50 border border-slate-200 px-3 py-2"
                >
                  <span className="text-xs font-mono text-slate-700 flex items-center gap-1.5 truncate">
                    <Wifi className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                    {url}
                  </span>
                  <div className="flex items-center gap-2.5 shrink-0">
                    <button
                      onClick={() => handlePreviewLanQr(url)}
                      className="inline-flex items-center gap-1 text-xs text-slate-600 hover:text-indigo-600 cursor-pointer"
                    >
                      <QrCode className="w-3.5 h-3.5" /> 二维码
                    </button>
                    <button
                      onClick={() => handleCopy(url)}
                      className="inline-flex items-center gap-1 text-xs text-indigo-600 hover:underline cursor-pointer"
                    >
                      <Copy className="w-3.5 h-3.5" /> 复制
                    </button>
                  </div>
                </div>
              ))}
              {lanQrPreview && (
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 flex items-center gap-3">
                  <div
                    className="w-24 h-24 shrink-0 rounded-xl bg-white border border-slate-200 p-1.5 [&>svg]:w-full [&>svg]:h-full"
                    dangerouslySetInnerHTML={{ __html: lanQrPreview.qr_svg }}
                  />
                  <div className="min-w-0 flex-1 space-y-1 text-xs">
                    <div className="font-semibold text-slate-800">同 Wi-Fi 手机扫码直连</div>
                    <div className="font-mono text-[11px] text-slate-500 break-all">{lanQrPreview.url}</div>
                    <button
                      onClick={() => setLanQrPreview(null)}
                      className="text-[11px] text-slate-400 hover:text-slate-600 cursor-pointer"
                    >
                      收起二维码
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </section>

        <section className="rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs space-y-3">
          <h2 className="font-bold text-slate-900 flex items-center gap-2">
            <Database className="w-5 h-5 text-emerald-600" /> D 盘数据保险箱 2.0 & 示例管理
          </h2>
          <div className="text-xs text-slate-600 space-y-1 bg-slate-50 rounded-xl p-3 border border-slate-100">
            <div>数据库目录：{settings.storage_info.data_dir}</div>
            <div>Markdown 笔记：{settings.storage_info.notes_dir}</div>
            <div>本地自动快照（每周自动轮转最多留 5 份，绝不占 C 盘）：{settings.storage_info.data_dir}\backups</div>
          </div>
          <div className="flex flex-wrap gap-2 pt-1">
            <a
              href="/api/backup/export"
              download
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 text-white hover:bg-emerald-700 text-xs font-semibold cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" /> 一键打包备份全部数据（ZIP）
            </a>
            <button
              type="button"
              disabled={snapBusy}
              onClick={async () => {
                setSnapBusy(true);
                try {
                  const res = await api.createBackupSnapshot();
                  setToast({ type: "ok", text: `已生成本地快照 ${res.snapshot.filename}（${res.snapshot.size_kb} KB）` });
                  await loadSettings();
                } catch (err) {
                  setToast({ type: "err", text: err instanceof Error ? err.message : "快照失败" });
                } finally {
                  setSnapBusy(false);
                }
              }}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-sky-50 text-sky-700 hover:bg-sky-100 text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              <Camera className="w-3.5 h-3.5" /> {snapBusy ? "保存中..." : "立刻存本地快照"}
            </button>
            <input
              ref={restoreFileRef}
              type="file"
              accept=".zip"
              className="hidden"
              onChange={async (e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (!file) return;
                if (
                  !window.confirm(
                    `确定要用「${file.name}」还原工作台数据吗？\n\n放心：还原前会自动在 D 盘给你先留一份防呆快照（pre_restore_*.zip），随时能后悔！`
                  )
                ) {
                  return;
                }
                setRestoringZip(true);
                try {
                  const res = await api.restoreBackupZip(file);
                  setToast({ type: "ok", text: res.message });
                  await loadSettings();
                  onDataChanged();
                } catch (err) {
                  setToast({ type: "err", text: err instanceof Error ? err.message : "还原失败" });
                } finally {
                  setRestoringZip(false);
                }
              }}
            />
            <button
              type="button"
              disabled={restoringZip}
              onClick={() => restoreFileRef.current?.click()}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-amber-50 text-amber-800 hover:bg-amber-100 text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              <Upload className="w-3.5 h-3.5" /> {restoringZip ? "安全校验还原中..." : "从 ZIP 一键还原"}
            </button>
            <a
              href="/api/backup/flashcards.csv"
              download
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200 text-slate-700 hover:bg-slate-50 text-xs font-medium cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" /> 导出闪卡 CSV（Anki 通用）
            </a>
            <button
              onClick={async () => {
                const res = await api.seedDemoData();
                setToast({ type: "ok", text: res.message });
                onDataChanged();
              }}
              className="px-3.5 py-2 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-medium cursor-pointer"
            >
              载入体验示例数据
            </button>
            <button
              onClick={async () => {
                await api.clearDemoData();
                setToast({ type: "ok", text: "已清理所有带 [示例] 标记的演示数据！" });
                onDataChanged();
              }}
              className="px-3.5 py-2 rounded-xl border border-slate-200 text-slate-600 hover:bg-slate-50 text-xs font-medium cursor-pointer"
            >
              清空示例数据
            </button>
          </div>

          {snapshots.length > 0 && (
            <div className="pt-2 space-y-1.5 text-xs">
              <div className="font-semibold text-slate-700">📦 最近本地快照（D 盘 data\backups）</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {snapshots.slice(0, 6).map((s) => (
                  <div
                    key={s.filename}
                    className="flex items-center justify-between gap-2 rounded-xl bg-slate-50 border border-slate-200/70 px-3 py-2"
                  >
                    <div className="min-w-0">
                      <div className="font-mono text-[11px] text-slate-800 truncate">{s.filename}</div>
                      <div className="text-[10px] text-slate-400">
                        {s.created_at} · {s.size_kb} KB
                      </div>
                    </div>
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-white border border-slate-200 text-slate-600 shrink-0">
                      {s.kind === "auto" ? "每周自动" : s.kind === "pre_restore" ? "还原前防呆" : "手动快照"}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {botInfo && (
            <div className="mt-3 pt-3 border-t border-slate-100 space-y-2 text-xs">
              <div className="font-semibold text-slate-800">⚡ 任意门快捷投喂接口（手机快捷指令 / 浏览器一键剪藏）</div>
              <div className="rounded-xl bg-slate-50 border border-slate-200/70 p-2.5 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[11px] text-slate-600 truncate">
                    POST {botInfo.endpoints.ingest_webhook_url}?token={botInfo.ingest_webhook_token}
                  </span>
                  <button
                    onClick={() =>
                      handleCopy(`${botInfo.endpoints.ingest_webhook_url}?token=${botInfo.ingest_webhook_token}`)
                    }
                    className="text-indigo-600 hover:underline shrink-0 cursor-pointer"
                  >
                    复制地址
                  </button>
                </div>
                <div className="text-[11px] text-slate-400">
                  请求体传 {`{"url": "网页链接"}`} 或 {`{"text": "任意内容"}`}，1 秒自动扔进消息暂存箱并 AI 整理。
                </div>
              </div>
            </div>
          )}
        </section>
      </div>

      {/* 4. 新增 / 编辑大模型弹窗 */}
      {showModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">
                {editingId ? "编辑模型配置" : "添加大模型 API 配置"}
              </h3>
              <button onClick={() => setShowModal(false)} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3 text-sm">
              <label className="block text-xs text-slate-500">
                配置名称
                <input
                  type="text"
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                />
              </label>

              <label className="block text-xs text-slate-500">
                接口地址（Base URL）
                <input
                  type="text"
                  value={formBaseUrl}
                  onChange={(e) => setFormBaseUrl(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                />
              </label>

              <label className="block text-xs text-slate-500">
                API Key {editingId ? "（留空表示保持原有 Key 不变）" : "（必填）"}
                <input
                  type="password"
                  placeholder={editingId ? "如需更换请粘贴新 Key" : "sk-... 或 AIza..."}
                  value={formApiKey}
                  onChange={(e) => setFormApiKey(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                />
              </label>

              <label className="block text-xs text-slate-500">
                模型名称
                <input
                  type="text"
                  value={formModelName}
                  onChange={(e) => setFormModelName(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                />
                {presetModels.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 mt-1.5">
                    {presetModels.map((m) => (
                      <button
                        key={m}
                        type="button"
                        onClick={() => setFormModelName(m)}
                        className="text-[11px] px-2 py-0.5 rounded-md bg-slate-100 text-slate-600 hover:bg-indigo-50 hover:text-indigo-700 cursor-pointer"
                      >
                        {m}
                      </button>
                    ))}
                  </div>
                )}
              </label>

              <div className="grid grid-cols-2 gap-3">
                <label className="block text-xs text-slate-500">
                  用途分工
                  <select
                    value={formRole}
                    onChange={(e) => setFormRole(e.target.value as LLMRole)}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800 bg-white"
                  >
                    <option value="both">全能通用</option>
                    <option value="fast">日常整理（省钱快）</option>
                    <option value="strong">深度解读（更聪明）</option>
                  </select>
                </label>

                <label className="flex items-center gap-2 text-xs text-slate-700 pt-5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={formVision}
                    onChange={(e) => setFormVision(e.target.checked)}
                    className="rounded border-slate-300"
                  />
                  支持识别图片（识课表）
                </label>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                onClick={() => setShowModal(false)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-sm cursor-pointer"
              >
                取消
              </button>
              <button
                onClick={handleSaveLLM}
                className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 cursor-pointer"
              >
                保存配置
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
