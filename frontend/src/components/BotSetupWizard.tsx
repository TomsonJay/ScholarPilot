import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  BellRing,
  Camera,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  ExternalLink,
  Loader2,
  PlugZap,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Wifi,
  X,
} from "lucide-react";
import { api } from "../api";
import type { BotConfig, RemoteStatusResponse } from "../types";
import { WizardIllustration } from "./BotWizardIllustrations";

interface Props {
  botConfig: BotConfig;
  onRefresh: () => Promise<void>;
  onToast: (type: "ok" | "err", text: string) => void;
}

type PlanKey = "plan1" | "plan2" | "plan3";

/**
 * 「微信 / 机器人接入」全新 ELI12 图文通关向导组件
 * 1. 首屏仅展示 3 张人话场景卡片（方案 1/2/3），不再把十几个英文表单直接甩给用户；
 * 2. 原有的企业微信自建应用与通用 Webhook 完整保留在底部「极客折叠区」；
 * 3. 每一步均绑定真实后端接口（PushPlus 一键测、真实二维码、飞书/钉钉长连接开关、测试号异步防超时 + 内联隧道）。
 */
export function BotSetupWizard({ botConfig, onRefresh, onToast }: Props) {
  const [activePlan, setActivePlan] = useState<PlanKey | null>(null);
  const [stepIndex, setStepIndex] = useState(0);
  const [platform, setPlatform] = useState<"feishu" | "dingtalk">("feishu");
  const [showDiagModal, setShowDiagModal] = useState(false);
  const [showGeekZone, setShowGeekZone] = useState(false);
  const [showPersonaBox, setShowPersonaBox] = useState(false);

  // 机器人人设与头像
  const [botName, setBotName] = useState(botConfig.bot_name || "AI 助手");
  const [botAvatar, setBotAvatar] = useState(botConfig.bot_avatar || "");
  const [botPersona, setBotPersona] = useState(botConfig.bot_persona || "");
  const [uploadingAvatar, setUploadingAvatar] = useState(false);
  const avatarFileInputRef = useRef<HTMLInputElement | null>(null);

  // 方案 1 状态（0 元永久免费：QQ邮箱微信提醒 / ntfy 极速弹窗）
  const [plan1Mode, setPlan1Mode] = useState<"email" | "ntfy">("email");
  const [emailAddr, setEmailAddr] = useState(botConfig.email_push?.email || "");
  const [emailAuthCode, setEmailAuthCode] = useState("");
  const [ntfyTopic, setNtfyTopic] = useState(botConfig.ntfy_push?.topic || "");
  const [ntfyServer, setNtfyServer] = useState(botConfig.ntfy_push?.server_url || "https://ntfy.sh");
  const [plan1Saving, setPlan1Saving] = useState(false);
  const [networkMode, setNetworkMode] = useState<"lan" | "tunnel">("lan");
  const [qrSvg, setQrSvg] = useState("");
  const [loadingQr, setLoadingQr] = useState(false);

  // 外网隧道内联状态（供方案 1 外网模式 & 方案 3 第 1 步直接使用，不用跳转设置页）
  const [remoteStatus, setRemoteStatus] = useState<RemoteStatusResponse | null>(null);
  const [inlineLockPwd, setInlineLockPwd] = useState("");
  const [startingTunnel, setStartingTunnel] = useState(false);

  // 方案 2 状态（飞书 & 钉钉长连接）
  const [feishuAppId, setFeishuAppId] = useState(botConfig.feishu?.app_id || "");
  const [feishuAppSecret, setFeishuAppSecret] = useState("");
  const [dingClientId, setDingClientId] = useState(botConfig.dingtalk?.client_id || "");
  const [dingClientSecret, setDingClientSecret] = useState("");
  const [savingStreamCfg, setSavingStreamCfg] = useState(false);
  const [togglingStream, setTogglingStream] = useState(false);
  const [checkLongConn, setCheckLongConn] = useState(true);
  const [checkPerm, setCheckPerm] = useState(true);
  const [checkPublish, setCheckPublish] = useState(true);

  // 方案 3 状态（微信测试号满血版）
  const [mpToken, setMpToken] = useState(botConfig.wechat_mp?.token || "");
  const [mpAppId, setMpAppId] = useState(botConfig.wechat_mp?.app_id || "");
  const [mpAppSecret, setMpAppSecret] = useState("");
  const [mpTemplateId, setMpTemplateId] = useState(botConfig.wechat_mp?.template_id || "");
  const [savingMp, setSavingMp] = useState(false);
  const [testingMp, setTestingMp] = useState(false);

  // 极客折叠区：原有企业微信自建应用状态
  const [corpId, setCorpId] = useState(botConfig.wecom?.corp_id || "");
  const [agentId, setAgentId] = useState(botConfig.wecom?.agent_id || "");
  const [corpSecret, setCorpSecret] = useState("");
  const [wecomToken, setWecomToken] = useState(botConfig.wecom?.token || "");
  const [wecomAesKey, setWecomAesKey] = useState("");
  const [wecomApiBase, setWecomApiBase] = useState(botConfig.wecom?.api_base || "https://qyapi.weixin.qq.com");
  const [wecomTouser, setWecomTouser] = useState(botConfig.wecom?.default_touser || "@all");
  const [savingGeek, setSavingGeek] = useState(false);

  // 同步外部配置更新
  useEffect(() => {
    setBotName(botConfig.bot_name || "AI 助手");
    setBotAvatar(botConfig.bot_avatar || "");
    setBotPersona(botConfig.bot_persona || "");
    if (botConfig.email_push?.email) setEmailAddr(botConfig.email_push.email);
    if (botConfig.ntfy_push?.topic) setNtfyTopic(botConfig.ntfy_push.topic);
    if (botConfig.ntfy_push?.server_url) setNtfyServer(botConfig.ntfy_push.server_url);
    setFeishuAppId(botConfig.feishu?.app_id || "");
    setDingClientId(botConfig.dingtalk?.client_id || "");
    setMpToken(botConfig.wechat_mp?.token || "");
    setMpAppId(botConfig.wechat_mp?.app_id || "");
    setMpTemplateId(botConfig.wechat_mp?.template_id || "");
    setCorpId(botConfig.wecom?.corp_id || "");
    setAgentId(botConfig.wecom?.agent_id || "");
    setWecomToken(botConfig.wecom?.token || "");
    setWecomApiBase(botConfig.wecom?.api_base || "https://qyapi.weixin.qq.com");
    setWecomTouser(botConfig.wecom?.default_touser || "@all");
  }, [botConfig]);

  // 加载实时外网随行状态（用于内联启动隧道和生成二维码）
  const loadRemoteStatus = useCallback(async () => {
    try {
      const res = await api.getRemoteStatus();
      setRemoteStatus(res);
    } catch {
      // 忽略瞬时网络错误
    }
  }, []);

  useEffect(() => {
    loadRemoteStatus();
  }, [loadRemoteStatus]);

  // 当方案 2 停留在第 4 步时，定期刷新长连接在线状态
  useEffect(() => {
    if (activePlan !== "plan2" || stepIndex !== 3) return;
    const timer = window.setInterval(() => {
      onRefresh();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [activePlan, stepIndex, onRefresh]);

  // 计算手机直达聊天的目标地址并自动请求真实 SVG 二维码
  const targetChatUrl =
    networkMode === "tunnel" && botConfig.endpoints.bot_chat_public_url
      ? botConfig.endpoints.bot_chat_public_url
      : botConfig.endpoints.bot_chat_lan_url;

  useEffect(() => {
    if (activePlan !== "plan1" || stepIndex !== 2 || !targetChatUrl) return;
    let cancelled = false;
    setLoadingQr(true);
    api
      .getRemoteQr(targetChatUrl)
      .then((res) => {
        if (!cancelled) setQrSvg(res.qr_svg);
      })
      .catch(() => {
        if (!cancelled) setQrSvg("");
      })
      .finally(() => {
        if (!cancelled) setLoadingQr(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activePlan, stepIndex, targetChatUrl]);

  const handleCopy = async (val: string, label = "内容") => {
    try {
      await navigator.clipboard.writeText(val);
      onToast("ok", `${label}已复制到剪贴板！`);
    } catch {
      onToast("err", "浏览器禁止自动复制，请手动选中复制。");
    }
  };

  // 上传机器人头像
  const handleAvatarUpload = async (file: File | undefined) => {
    if (!file) return;
    setUploadingAvatar(true);
    try {
      const res = await api.uploadBotAvatar(file);
      setBotAvatar(res.bot_avatar);
      await onRefresh();
      onToast("ok", "机器人头像已上传并生效！");
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "上传头像失败");
    } finally {
      setUploadingAvatar(false);
    }
  };

  // 保存人设
  const handleSavePersona = async () => {
    try {
      await api.updateBotConfig({
        bot_name: botName.trim() || "AI 助手",
        bot_avatar: botAvatar.trim(),
        bot_persona: botPersona.trim(),
      });
      await onRefresh();
      onToast("ok", "机器人名称与人设已保存！");
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "保存失败");
    }
  };

  // 内联一键开启外网随行通道（若用户还没设密码锁，顺手一步设好并开启，避免跑去设置页迷路）
  const handleInlineStartTunnel = async () => {
    setStartingTunnel(true);
    try {
      const st = remoteStatus || (await api.getRemoteStatus());
      if (!st.auth_enabled) {
        if (inlineLockPwd.trim().length < 4) {
          onToast("err", "为了保护你的笔记和 API Key，首次开启外网通道请先在框里设一个至少 4 位的访问口令！");
          setStartingTunnel(false);
          return;
        }
        await api.updateRemoteAuth({ enabled: true, password: inlineLockPwd.trim() });
      }
      await api.startRemoteTunnel({ tunnel_mode: st.tunnel_mode });
      await Promise.all([loadRemoteStatus(), onRefresh()]);
      onToast("ok", "外网通道已开启！公网门牌号与回调地址已经自动拼好。");
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "开启外网通道失败");
    } finally {
      setStartingTunnel(false);
    }
  };

  // 方案 1（永久免费版）：绑定 QQ 邮箱或 ntfy 并可选立刻发送真实测试提醒
  const handleSavePlan1Push = async (testNow: boolean) => {
    setPlan1Saving(true);
    try {
      if (plan1Mode === "email") {
        const addr = emailAddr.trim();
        if (!addr || !addr.includes("@")) {
          onToast("err", "请先填写你的 QQ 邮箱或 163 邮箱地址！");
          setPlan1Saving(false);
          return;
        }
        const res = await api.setupEmailWizard({
          email: addr,
          auth_code: emailAuthCode.trim() || undefined,
          bot_name: botName.trim() || "AI 助手",
          test_now: testNow,
        });
        setEmailAuthCode("");
        await onRefresh();
        if (testNow) {
          if (res.test_ok) {
            onToast("ok", "恭喜！0 元免费测试提醒已发出，打开微信就能看到「QQ邮箱提醒」啦～");
          } else {
            onToast("err", res.error || "发送测试失败，请检查是否填成了 QQ 密码而不是 16 位授权码");
          }
        } else {
          onToast("ok", "QQ/163 邮箱提醒通道已保存！");
        }
      } else {
        const topic = ntfyTopic.trim();
        if (topic.length < 3) {
          onToast("err", "请先起一个至少 3 个字符的专属频道名（建议像密码一样长一点）！");
          setPlan1Saving(false);
          return;
        }
        const res = await api.setupNtfyWizard({
          topic,
          server_url: ntfyServer.trim() || "https://ntfy.sh",
          test_now: testNow,
        });
        await onRefresh();
        if (testNow) {
          if (res.test_ok) {
            onToast("ok", "恭喜！ntfy 测试弹窗已发出，快看手机通知栏吧～");
          } else {
            onToast("err", res.error || "ntfy 发送失败，请检查网络后重试");
          }
        } else {
          onToast("ok", "ntfy 免费推送频道已保存！");
        }
      }
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "保存方案 1 推送失败");
    } finally {
      setPlan1Saving(false);
    }
  };

  // 方案 2：保存飞书或钉钉 2 个凭据
  const handleSaveStreamCredentials = async () => {
    setSavingStreamCfg(true);
    try {
      if (platform === "feishu") {
        await api.updateBotConfig({
          feishu_app_id: feishuAppId.trim(),
          feishu_app_secret: feishuAppSecret.trim() || undefined,
          sync_push_channel: true,
        });
        setFeishuAppSecret("");
      } else {
        await api.updateBotConfig({
          dingtalk_client_id: dingClientId.trim(),
          dingtalk_client_secret: dingClientSecret.trim() || undefined,
          sync_push_channel: true,
        });
        setDingClientSecret("");
      }
      await onRefresh();
      onToast("ok", `${platform === "feishu" ? "飞书" : "钉钉"}两个凭据已保存，继续点下一步开启长连接！`);
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "保存凭据失败");
    } finally {
      setSavingStreamCfg(false);
    }
  };

  // 方案 2：一键拨通 / 断开长连接
  const handleToggleStream = async (start: boolean) => {
    setTogglingStream(true);
    try {
      const res = start ? await api.startStreamBot(platform) : await api.stopStreamBot(platform);
      await onRefresh();
      if (start) {
        if (res.ok) {
          onToast("ok", `${platform === "feishu" ? "飞书" : "钉钉"}长连接已拨通！现在去手机给机器人发句「你好」吧～`);
        } else {
          onToast("err", res.runtime.last_error || "正在重连中，请检查 ID/Secret 与是否发布了应用版本");
        }
      } else {
        onToast("ok", "已断开长连接。");
      }
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "操作长连接失败");
    } finally {
      setTogglingStream(false);
    }
  };

  // 方案 3：保存微信测试号参数
  const handleSaveMpConfig = async () => {
    setSavingMp(true);
    try {
      await api.updateBotConfig({
        wechat_mp_token: mpToken.trim(),
        wechat_mp_app_id: mpAppId.trim(),
        wechat_mp_app_secret: mpAppSecret.trim() || undefined,
        wechat_mp_template_id: mpTemplateId.trim(),
        sync_push_channel: true,
      });
      setMpAppSecret("");
      await onRefresh();
      onToast("ok", "测试号设置已保存到本地！现在去测试号网页点绿色「提交」就不会失败了。");
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "保存失败");
    } finally {
      setSavingMp(false);
    }
  };

  // 方案 3：向已绑定的个人微信号发一条测试消息
  const handleTestMp = async (preferTemplate: boolean) => {
    setTestingMp(true);
    try {
      await api.testWechatMpWizard(preferTemplate);
      onToast("ok", "测试消息已通过微信接口发出！快看你的手机微信吧～");
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "发送测试失败");
    } finally {
      setTestingMp(false);
    }
  };

  // 极客折叠区：保存原有企业微信自建应用参数
  const handleSaveGeekWecom = async () => {
    setSavingGeek(true);
    try {
      await api.updateBotConfig({
        wecom_corp_id: corpId.trim(),
        wecom_agent_id: agentId.trim(),
        wecom_corp_secret: corpSecret.trim() || undefined,
        wecom_token: wecomToken.trim(),
        wecom_encoding_aes_key: wecomAesKey.trim() || undefined,
        wecom_api_base: wecomApiBase.trim() || "https://qyapi.weixin.qq.com",
        wecom_default_touser: wecomTouser.trim() || "@all",
        sync_wecom_push_channel: true,
      });
      setCorpSecret("");
      setWecomAesKey("");
      await onRefresh();
      onToast("ok", "企业微信应用参数已保存！");
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "保存企业微信参数失败");
    } finally {
      setSavingGeek(false);
    }
  };

  const renderAvatarPreview = (sizeCls = "w-12 h-12 rounded-xl text-base") => {
    if (botAvatar) {
      return <img src={botAvatar} alt={botName} className={`${sizeCls} object-cover border border-slate-200 shrink-0`} />;
    }
    return (
      <div
        className={`${sizeCls} bg-gradient-to-br from-emerald-500 to-sky-500 text-white flex items-center justify-center font-bold shrink-0`}
      >
        {botName.slice(0, 1) || "AI"}
      </div>
    );
  };

  // 当前选择的方案元信息与 4 步结构
  const feishuRt = botConfig.feishu?.runtime;
  const dingRt = botConfig.dingtalk?.runtime;
  const currentStreamRt = platform === "feishu" ? feishuRt : dingRt;
  const wsRunning = currentStreamRt?.status === "running";
  const streamReady = platform === "feishu" ? botConfig.feishu?.ready : botConfig.dingtalk?.ready;

  const STEP_META: Record<
    PlanKey,
    {
      badge: string;
      badgeCls: string;
      title: string;
      desc: string;
      navTitles: string[];
    }
  > = {
    plan1: {
      badge: "🥇 方案 1 · 0 元永久免费",
      badgeCls: "bg-emerald-50 text-emerald-700",
      title: "QQ邮箱微信提醒（或 ntfy 弹窗）+ 手机桌面图标",
      desc: "彻底告别付费实名！0 元、0 服务器、0 隧道，最适合自己快速跑通",
      navTitles: ["开免费提醒", "测一响手机", "装桌面图标", "通关顺手投喂"],
    },
    plan2: {
      badge: "🥈 方案 2 · 2 分钟免隧道版",
      badgeCls: "bg-sky-50 text-sky-700",
      title: `${platform === "feishu" ? "飞书" : "钉钉"}长连接双向机器人（真正免公网隧道！）`,
      desc: "右上角可随时切换「飞书」或「钉钉」，全程只需要填 2 个框！",
      navTitles: ["领养机器人", "只抄两个框", "开长连接开关", "一键拨通开聊"],
    },
    plan3: {
      badge: "🟣 方案 3 · 微信内直接聊（满血版）",
      badgeCls: "bg-violet-50 text-violet-700",
      title: "微信公众号测试号（打破 5 秒超时 + 主动推送）",
      desc: "不用企业微信、不用固定 IP 白名单，就在个人微信里聊天！",
      navTitles: ["开外网门牌号", "拿防超时钥匙", "填网址点提交", "微信里开聊"],
    },
  };

  return (
    <div className="space-y-4">
      {/* 顶部栏：机器人外观快捷条 + 人话急救箱 */}
      <div className="rounded-2xl bg-white border border-slate-200/80 px-4 py-3 shadow-2xs flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          {renderAvatarPreview("w-11 h-11 rounded-xl text-base")}
          <div className="min-w-0">
            <div className="font-bold text-sm text-slate-900 flex items-center gap-2">
              <span className="truncate">把「{botName}」接到你手机上</span>
              <button
                type="button"
                onClick={() => setShowPersonaBox((v) => !v)}
                className="text-xs font-medium text-indigo-600 hover:underline cursor-pointer shrink-0"
              >
                {showPersonaBox ? "收起外观设置" : "改名 / 换头像 / 人设"}
              </button>
            </div>
            <div className="text-xs text-slate-500 truncate">
              别怕英文黑话！选一个你最顺手的方式，跟着图片红框点 4 下就能通关
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => setShowDiagModal(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs font-semibold hover:bg-amber-100 cursor-pointer"
          >
            <Stethoscope className="w-3.5 h-3.5" /> 人话诊断急救箱
          </button>
          {activePlan && (
            <button
              type="button"
              onClick={() => setActivePlan(null)}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-slate-200 text-slate-700 text-xs font-semibold hover:bg-slate-50 cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> 换个方案
            </button>
          )}
        </div>
      </div>

      {/* 可折叠的机器人名称、头像与人设编辑卡片 */}
      {showPersonaBox && (
        <section className="rounded-2xl bg-white border border-indigo-200/80 p-4 shadow-2xs space-y-3">
          <div className="flex flex-wrap items-center gap-4">
            {renderAvatarPreview("w-14 h-14 rounded-2xl text-lg")}
            <div className="flex flex-wrap items-center gap-2">
              <input
                ref={avatarFileInputRef}
                type="file"
                accept="image/png,image/jpeg,image/webp,image/gif"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  handleAvatarUpload(f);
                  e.target.value = "";
                }}
              />
              <button
                type="button"
                onClick={() => avatarFileInputRef.current?.click()}
                disabled={uploadingAvatar}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold cursor-pointer"
              >
                <Camera className="w-3.5 h-3.5" />
                {uploadingAvatar ? "上传中..." : "上传本地图片当头像"}
              </button>
              {botAvatar && (
                <button
                  type="button"
                  onClick={async () => {
                    await api.deleteBotAvatar();
                    setBotAvatar("");
                    await onRefresh();
                    onToast("ok", "已恢复默认头像！");
                  }}
                  className="px-3 py-1.5 rounded-xl border border-slate-200 text-slate-600 text-xs cursor-pointer"
                >
                  恢复默认
                </button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs text-slate-500">
            <label>
              机器人昵称（手机图标和对话里都会用这个名字）
              <input
                type="text"
                value={botName}
                onChange={(e) => setBotName(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
              />
            </label>
            <label>
              说话风格 / 人设指令
              <input
                type="text"
                value={botPersona}
                onChange={(e) => setBotPersona(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
              />
            </label>
          </div>
          <div className="flex justify-end">
            <button
              type="button"
              onClick={handleSavePersona}
              className="px-4 py-1.5 rounded-xl bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-700 cursor-pointer"
            >
              保存外观与人设
            </button>
          </div>
        </section>
      )}

      {/* ================= 首屏：3 选 1 场景决策卡片 ================= */}
      {!activePlan && (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            {/* 方案 1 卡片 */}
            <article
              onClick={() => {
                setActivePlan("plan1");
                setStepIndex(0);
              }}
              className="rounded-2xl bg-white border-2 border-slate-200 hover:border-emerald-500 p-5 flex flex-col justify-between gap-4 cursor-pointer transition hover:-translate-y-0.5 shadow-2xs"
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs px-2.5 py-1 rounded-full font-bold bg-emerald-50 text-emerald-700">
                    🥇 推荐纯小白 · 0 元永久免费
                  </span>
                  <span className="text-xs font-bold text-emerald-600">
                    {botConfig.email_push?.configured || botConfig.ntfy_push?.configured ? "✅ 免费提醒已就绪" : "难度 ★☆☆☆☆"}
                  </span>
                </div>
                <div>
                  <h3 className="text-base font-extrabold text-slate-900">方案 1：微信免费收提醒 + 桌面图标</h3>
                  <p className="text-xs text-slate-500 mt-0.5">走微信自带「QQ邮箱提醒」或开源 ntfy，绝不花一分冤枉钱。</p>
                </div>
                <div className="rounded-xl bg-slate-50 border border-dashed border-slate-300 p-3 text-xs text-slate-700 leading-relaxed">
                  <strong>💡 12 岁都能听懂：</strong>
                  不用给第三方交实名费！用自己本来就有的 QQ 邮箱（开微信「QQ邮箱提醒」）或免注册的 ntfy 收早晚报；再把机器人图标贴到手机桌面，点开就能无限畅聊！
                </div>
                <ul className="text-xs text-slate-600 space-y-1">
                  <li>✅ <strong>0 元永久免费</strong> · 0 实名费用 · 0 隧道</li>
                  <li>✅ 聊天不限 5 秒超时，可直接点课表/日程卡片</li>
                </ul>
              </div>
              <button
                type="button"
                className="w-full py-2.5 rounded-xl bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700 cursor-pointer"
              >
                进入 0 元通关向导 →
              </button>
            </article>

            {/* 方案 2 卡片 */}
            <article
              onClick={() => {
                setActivePlan("plan2");
                setStepIndex(0);
              }}
              className="rounded-2xl bg-white border-2 border-slate-200 hover:border-sky-500 p-5 flex flex-col justify-between gap-4 cursor-pointer transition hover:-translate-y-0.5 shadow-2xs"
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs px-2.5 py-1 rounded-full font-bold bg-sky-50 text-sky-700">
                    🥈 免隧道双向聊 · 2 分钟
                  </span>
                  <span className="text-xs font-bold text-sky-600">
                    {feishuRt?.status === "running" || dingRt?.status === "running" ? "🟢 长连接在线中" : "难度 ★★☆☆☆"}
                  </span>
                </div>
                <div>
                  <h3 className="text-base font-extrabold text-slate-900">方案 2：飞书 / 钉钉长连接机器人</h3>
                  <p className="text-xs text-slate-500 mt-0.5">在飞书或钉钉里跟机器人私聊发号施令，顺便收早晚报。</p>
                </div>
                <div className="rounded-xl bg-slate-50 border border-dashed border-slate-300 p-3 text-xs text-slate-700 leading-relaxed">
                  <strong>💡 12 岁都能听懂：</strong>
                  飞书/钉钉允许你的电脑<strong>主动打电话过去</strong>一直挂着不挂断！所以完全不用公网隧道，只需抄 2 串密码！
                </div>
                <ul className="text-xs text-slate-600 space-y-1">
                  <li>✅ <strong>完全不需要</strong>外网隧道 &amp; 回调网址</li>
                  <li>✅ 真 IM 双向私聊 + 主动推早晚报</li>
                </ul>
              </div>
              <button
                type="button"
                className="w-full py-2.5 rounded-xl bg-sky-600 text-white text-xs font-bold hover:bg-sky-700 cursor-pointer"
              >
                进入 2 分钟通关向导 →
              </button>
            </article>

            {/* 方案 3 卡片 */}
            <article
              onClick={() => {
                setActivePlan("plan3");
                setStepIndex(0);
              }}
              className="rounded-2xl bg-white border-2 border-slate-200 hover:border-violet-500 p-5 flex flex-col justify-between gap-4 cursor-pointer transition hover:-translate-y-0.5 shadow-2xs"
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs px-2.5 py-1 rounded-full font-bold bg-violet-50 text-violet-700">
                    🥉 微信内直接聊 · 3 分钟
                  </span>
                  <span className="text-xs font-bold text-violet-600">
                    {botConfig.wechat_mp?.async_ready && botConfig.wechat_mp?.last_openid
                      ? "✅ 已绑定微信号"
                      : "难度 ★★★☆☆"}
                  </span>
                </div>
                <div>
                  <h3 className="text-base font-extrabold text-slate-900">方案 3：微信测试号（满血不超时版）</h3>
                  <p className="text-xs text-slate-500 mt-0.5">就在个人微信里打字聊天、顺手收早晚报。</p>
                </div>
                <div className="rounded-xl bg-slate-50 border border-dashed border-slate-300 p-3 text-xs text-slate-700 leading-relaxed">
                  <strong>💡 12 岁都能听懂：</strong>
                  微信官方给的“免费练习生测试号”，扫码就能领！填上顶部“两把钥匙”就能打破 5 秒超时魔咒，想多长都发得回来！
                </div>
                <ul className="text-xs text-slate-600 space-y-1">
                  <li>✅ 不用注册企业微信，<strong>不用固定公网 IP</strong></li>
                  <li>✅ 客服消息异步回复 + 模板消息主动推</li>
                </ul>
              </div>
              <button
                type="button"
                className="w-full py-2.5 rounded-xl bg-violet-600 text-white text-xs font-bold hover:bg-violet-700 cursor-pointer"
              >
                进入 3 分钟通关向导 →
              </button>
            </article>
          </div>

          {/* 极客折叠区：保留企业微信自建应用与通用 Webhook + 方案 4 归档说明 */}
          <section className="rounded-2xl bg-white border border-slate-200/80 shadow-2xs overflow-hidden">
            <button
              type="button"
              onClick={() => setShowGeekZone((v) => !v)}
              className="w-full px-5 py-3.5 flex items-center justify-between gap-2 text-xs font-semibold text-slate-600 hover:bg-slate-50 cursor-pointer"
            >
              <span>⚙️ 极客折叠区：企业微信自建应用 / 通用 JSON Webhook（& 方案 4 云端中继规划说明）</span>
              {showGeekZone ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
            </button>

            {showGeekZone && (
              <div className="p-5 border-t border-slate-100 space-y-5">
                <div className="rounded-xl bg-amber-50 border border-amber-200 px-3.5 py-2.5 text-xs text-amber-900">
                  <strong>📌 关于方案 4（10 秒扫码云端中继）：</strong>
                  已按规划归档至项目文档 <code>docs/FUTURE_CLOUD_RELAY_PLAN.md</code>，待未来开源推广阶段再启用；当前自用请优先使用上方 3 个向导。
                </div>

                {/* 原有企业微信自建应用 */}
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="font-bold text-slate-900 text-sm flex items-center gap-1.5">
                      <ShieldCheck className="w-4 h-4 text-emerald-600" /> 企业微信自建应用（需固定公网 IP 白名单反代）
                    </h4>
                    <span
                      className={`text-xs px-2.5 py-0.5 rounded-full font-medium ${
                        botConfig.wecom.ready ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {botConfig.wecom.ready ? "凭据已配齐" : "未配置"}
                    </span>
                  </div>
                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-2.5 flex items-center justify-between gap-2 text-xs">
                    <span className="font-mono text-slate-700 truncate">{botConfig.endpoints.wecom_callback_url}</span>
                    <button
                      type="button"
                      onClick={() => handleCopy(botConfig.endpoints.wecom_callback_url, "企微回调地址")}
                      className="text-indigo-600 hover:underline shrink-0 cursor-pointer"
                    >
                      复制 URL
                    </button>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 text-xs text-slate-500">
                    <label>
                      企业 ID（CorpID）
                      <input
                        type="text"
                        value={corpId}
                        onChange={(e) => setCorpId(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                      />
                    </label>
                    <label>
                      应用 AgentId
                      <input
                        type="text"
                        value={agentId}
                        onChange={(e) => setAgentId(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                      />
                    </label>
                    <label>
                      应用 Secret {botConfig.wecom.has_corp_secret ? `（${botConfig.wecom.masked_corp_secret}）` : ""}
                      <input
                        type="password"
                        value={corpSecret}
                        onChange={(e) => setCorpSecret(e.target.value)}
                        placeholder={botConfig.wecom.has_corp_secret ? "留空保持原值" : "粘贴 Secret"}
                        className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                      />
                    </label>
                    <label>
                      回调 Token
                      <input
                        type="text"
                        value={wecomToken}
                        onChange={(e) => setWecomToken(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                      />
                    </label>
                    <label>
                      EncodingAESKey {botConfig.wecom.has_aes_key ? `（${botConfig.wecom.masked_aes_key}）` : ""}
                      <input
                        type="password"
                        value={wecomAesKey}
                        onChange={(e) => setWecomAesKey(e.target.value)}
                        placeholder={botConfig.wecom.has_aes_key ? "留空保持原值" : "43 位密钥"}
                        className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                      />
                    </label>
                    <label>
                      企微接口代理基址
                      <input
                        type="text"
                        value={wecomApiBase}
                        onChange={(e) => setWecomApiBase(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                      />
                    </label>
                  </div>
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={handleSaveGeekWecom}
                      disabled={savingGeek}
                      className="px-4 py-2 rounded-xl bg-slate-800 text-white text-xs font-semibold hover:bg-slate-900 cursor-pointer"
                    >
                      {savingGeek ? "保存中..." : "保存企业微信应用参数"}
                    </button>
                  </div>
                </div>

                {/* 通用 Webhook */}
                <div className="pt-4 border-t border-slate-100 space-y-2 text-xs">
                  <div className="font-bold text-slate-900 text-sm">通用机器人双向 JSON Webhook</div>
                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-2.5 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-slate-700 truncate">{botConfig.endpoints.bot_webhook_url}</span>
                      <button
                        type="button"
                        onClick={() => handleCopy(botConfig.endpoints.bot_webhook_url, "Webhook 地址")}
                        className="text-indigo-600 hover:underline shrink-0 cursor-pointer"
                      >
                        复制地址
                      </button>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-slate-500 truncate">
                        X-Bot-Token: {botConfig.bot_webhook_token}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleCopy(botConfig.bot_webhook_token, "Bot Token")}
                        className="text-indigo-600 hover:underline shrink-0 cursor-pointer"
                      >
                        复制 Token
                      </button>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      await api.updateBotConfig({ rotate_bot_token: true });
                      await onRefresh();
                      onToast("ok", "机器人 Webhook Token 已重置！");
                    }}
                    className="inline-flex items-center gap-1 text-slate-500 hover:text-indigo-600 cursor-pointer"
                  >
                    <RefreshCw className="w-3.5 h-3.5" /> 重置安全 Token
                  </button>
                </div>
              </div>
            )}
          </section>
        </>
      )}

      {/* ================= 分步图文通关向导视图 ================= */}
      {activePlan && (
        <div className="space-y-4">
          {/* 顶部向导进度条 */}
          <div className="rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <span className={`inline-block text-xs px-2.5 py-1 rounded-full font-bold ${STEP_META[activePlan].badgeCls}`}>
                  {STEP_META[activePlan].badge}
                </span>
                <h2 className="text-lg font-extrabold text-slate-900 mt-1.5">{STEP_META[activePlan].title}</h2>
                <p className="text-xs text-slate-500">{STEP_META[activePlan].desc}</p>
              </div>

              {activePlan === "plan1" && (
                <div className="inline-flex bg-slate-100 p-1 rounded-xl gap-1">
                  <button
                    type="button"
                    onClick={() => setPlan1Mode("email")}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer transition ${
                      plan1Mode === "email" ? "bg-white text-emerald-700 shadow-2xs" : "text-slate-600"
                    }`}
                  >
                    📧 QQ邮箱 → 微信提醒（0元推荐）
                  </button>
                  <button
                    type="button"
                    onClick={() => setPlan1Mode("ntfy")}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer transition ${
                      plan1Mode === "ntfy" ? "bg-white text-emerald-700 shadow-2xs" : "text-slate-600"
                    }`}
                  >
                    📱 ntfy 手机弹窗（免注册）
                  </button>
                </div>
              )}

              {activePlan === "plan2" && (
                <div className="inline-flex bg-slate-100 p-1 rounded-xl gap-1">
                  <button
                    type="button"
                    onClick={() => setPlatform("feishu")}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer transition ${
                      platform === "feishu" ? "bg-white text-sky-600 shadow-2xs" : "text-slate-600"
                    }`}
                  >
                    🪶 飞书长连接
                  </button>
                  <button
                    type="button"
                    onClick={() => setPlatform("dingtalk")}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer transition ${
                      platform === "dingtalk" ? "bg-white text-sky-600 shadow-2xs" : "text-slate-600"
                    }`}
                  >
                    🔵 钉钉 Stream 模式
                  </button>
                </div>
              )}
            </div>

            <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
              {STEP_META[activePlan].navTitles.map((label, idx) => {
                const isCur = idx === stepIndex;
                const isDone = idx < stepIndex;
                return (
                  <button
                    key={label}
                    type="button"
                    onClick={() => setStepIndex(idx)}
                    className={`flex items-center gap-2.5 px-3 py-2.5 rounded-xl border text-left cursor-pointer transition ${
                      isCur
                        ? "bg-indigo-50 border-indigo-500"
                        : isDone
                          ? "bg-emerald-50 border-emerald-300"
                          : "bg-slate-50 border-slate-200 hover:border-slate-300"
                    }`}
                  >
                    <span
                      className={`w-6 h-6 rounded-full text-xs font-extrabold flex items-center justify-center shrink-0 text-white ${
                        isCur ? "bg-indigo-600" : isDone ? "bg-emerald-600" : "bg-slate-300"
                      }`}
                    >
                      {isDone ? "✓" : idx + 1}
                    </span>
                    <span className="text-xs font-bold text-slate-800 truncate">
                      第 {idx + 1} 步 · {label}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* 左右双栏：左讲 ELI12 原理与真实操作，右放高清红框图 */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
            <div className="lg:col-span-5 rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs space-y-3.5">
              <div className="text-xs font-extrabold text-indigo-600">STEP {stepIndex + 1} / 4</div>

              {/* ---------- 方案 1 左侧内容（0 元永久免费：QQ邮箱微信提醒 / ntfy） ---------- */}
              {activePlan === "plan1" && stepIndex === 0 && (
                <>
                  {plan1Mode === "email" ? (
                    <>
                      <h3 className="text-lg font-extrabold text-slate-900">用 QQ 邮箱 + 微信「QQ邮箱提醒」（0 元永久免费）</h3>
                      <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                        <div className="font-extrabold mb-1">💡 用 12 岁都能听懂的话讲原理</div>
                        那些第三方推送网站开始收实名费了，咱们不花冤枉钱！腾讯微信里自带官方的<strong>「QQ邮箱提醒」</strong>功能——电脑用你自己的 QQ 邮箱给自己发信，微信秒弹窗！永久免费、不限条数、永不跑路！
                      </div>
                      <ol className="space-y-2 text-xs text-slate-700">
                        <li className="flex gap-2 bg-slate-50 p-2.5 rounded-xl border border-slate-100">
                          <span className="w-5 h-5 rounded-full bg-rose-500 text-white font-bold flex items-center justify-center shrink-0">1</span>
                          <span>
                            电脑打开{" "}
                            <a
                              href="https://mail.qq.com"
                              target="_blank"
                              rel="noreferrer"
                              className="text-emerald-700 font-semibold underline inline-flex items-center gap-0.5"
                            >
                              QQ 邮箱网页版 <ExternalLink className="w-3 h-3" />
                            </a>
                            → 点顶部「设置」→「账号」→ 往下找 <strong>POP3/IMAP/SMTP 服务</strong> 点开启，生成一串 <strong>16 位授权码</strong>（也支持 163 邮箱）。
                          </span>
                        </li>
                        <li className="flex gap-2 bg-slate-50 p-2.5 rounded-xl border border-slate-100">
                          <span className="w-5 h-5 rounded-full bg-rose-500 text-white font-bold flex items-center justify-center shrink-0">2</span>
                          <span>
                            手机打开 <strong>微信 → 我 → 设置 → 通用 → 辅助功能 → 启用「QQ邮箱提醒」</strong>，以后每条早晚报都直接在微信里弹出来！
                          </span>
                        </li>
                      </ol>
                      <div className="rounded-2xl bg-slate-50 border border-slate-200 p-3.5 space-y-2.5 text-xs">
                        <div className="flex items-center justify-between font-bold text-slate-700">
                          <span>填写你的免费邮箱与 16 位授权码</span>
                          {botConfig.email_push?.configured && (
                            <span className="text-emerald-600">已存：{botConfig.email_push.masked_auth_code}</span>
                          )}
                        </div>
                        <input
                          type="email"
                          value={emailAddr}
                          onChange={(e) => setEmailAddr(e.target.value)}
                          placeholder="你的邮箱（如 123456@qq.com 或 xxx@163.com）"
                          className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                        />
                        <input
                          type="password"
                          value={emailAuthCode}
                          onChange={(e) => setEmailAuthCode(e.target.value)}
                          placeholder={
                            botConfig.email_push?.configured
                              ? "授权码已保存（留空保持不变，或输入新 16 位授权码）"
                              : "粘贴 16 位 SMTP 授权码（注意：不是 QQ 登录密码！）"
                          }
                          className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                        />
                        <button
                          type="button"
                          onClick={() => handleSavePlan1Push(false)}
                          disabled={plan1Saving || !emailAddr.trim()}
                          className="w-full py-2 rounded-xl bg-emerald-600 text-white font-bold hover:bg-emerald-700 disabled:opacity-50 cursor-pointer"
                        >
                          {plan1Saving ? "保存中..." : "💾 保存免费邮箱通道，准备下一步点火！"}
                        </button>
                      </div>
                    </>
                  ) : (
                    <>
                      <h3 className="text-lg font-extrabold text-slate-900">用 ntfy（免注册 · 免实名 · 10 秒手机弹窗）</h3>
                      <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                        <div className="font-extrabold mb-1">💡 用 12 岁都能听懂的话讲原理</div>
                        ntfy 是个开源免费的纯洁通知站：不用手机号、不用微信扫码、不用实名认证！你只需自己瞎编一个不容易撞车的“暗号频道名”，手机 App 订阅它，电脑一发手机就震动！
                      </div>
                      <ol className="space-y-2 text-xs text-slate-700">
                        <li className="flex gap-2 bg-slate-50 p-2.5 rounded-xl border border-slate-100">
                          <span className="w-5 h-5 rounded-full bg-rose-500 text-white font-bold flex items-center justify-center shrink-0">1</span>
                          <span>
                            手机装一个免费 App <strong>ntfy</strong>（App Store / 安卓应用市场或{" "}
                            <a href="https://ntfy.sh" target="_blank" rel="noreferrer" className="text-emerald-700 underline font-semibold">
                              ntfy.sh
                            </a>
                            ），打开点右下角 <strong>+</strong>。
                          </span>
                        </li>
                        <li className="flex gap-2 bg-slate-50 p-2.5 rounded-xl border border-slate-100">
                          <span className="w-5 h-5 rounded-full bg-rose-500 text-white font-bold flex items-center justify-center shrink-0">2</span>
                          <span>两边填上完全一样的专属频道名（建议加上随机字母数字，防止别人猜到）。</span>
                        </li>
                      </ol>
                      <div className="rounded-2xl bg-slate-50 border border-slate-200 p-3.5 space-y-2.5 text-xs">
                        <input
                          type="text"
                          value={ntfyTopic}
                          onChange={(e) => setNtfyTopic(e.target.value)}
                          placeholder="自己起个秘密频道名（如 sp_tom_9821a）"
                          className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                        />
                        <input
                          type="text"
                          value={ntfyServer}
                          onChange={(e) => setNtfyServer(e.target.value)}
                          placeholder="默认 https://ntfy.sh"
                          className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-slate-600"
                        />
                        <button
                          type="button"
                          onClick={() => handleSavePlan1Push(false)}
                          disabled={plan1Saving || !ntfyTopic.trim()}
                          className="w-full py-2 rounded-xl bg-emerald-600 text-white font-bold hover:bg-emerald-700 disabled:opacity-50 cursor-pointer"
                        >
                          {plan1Saving ? "保存中..." : "💾 保存 ntfy 频道，准备下一步测试！"}
                        </button>
                      </div>
                    </>
                  )}
                </>
              )}

              {activePlan === "plan1" && stepIndex === 1 && (
                <>
                  <h3 className="text-lg font-extrabold text-slate-900">点一下「测试连通」，让手机响一声！</h3>
                  <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                    <div className="font-extrabold mb-1">💡 用 12 岁都能听懂的话讲原理</div>
                    就像刚买来对讲机总要喊一句“喂喂听得到吗？”。点这个按钮会通过你刚才选的<strong>0 元免费通道</strong>真发一条打招呼消息，手机响了就说明百分百打通！
                  </div>
                  <div className="rounded-2xl bg-slate-50 border border-slate-200 p-3.5 space-y-2.5 text-xs">
                    <div className="flex items-center justify-between font-bold text-slate-700">
                      <span>当前选用：{plan1Mode === "email" ? "📧 QQ/163 邮箱 → 微信提醒" : "📱 ntfy 免费弹窗"}</span>
                      <span
                        className={
                          (plan1Mode === "email" ? botConfig.email_push?.last_test_ok : botConfig.ntfy_push?.last_test_ok)
                            ? "text-emerald-600"
                            : "text-slate-500"
                        }
                      >
                        {(plan1Mode === "email" ? botConfig.email_push?.last_test_ok : botConfig.ntfy_push?.last_test_ok)
                          ? "✅ 上次测试已成功"
                          : "等待点火"}
                      </span>
                    </div>
                    <button
                      type="button"
                      disabled={plan1Saving}
                      onClick={async () => {
                        if (plan1Mode === "email") {
                          if (emailAddr.trim()) {
                            await handleSavePlan1Push(true);
                          } else if (botConfig.email_push?.channel_id) {
                            setPlan1Saving(true);
                            try {
                              const r = await api.testPushChannel(botConfig.email_push.channel_id);
                              await onRefresh();
                              if (r.ok) onToast("ok", "免费微信邮箱测试通知已发出，快看手机微信！");
                              else onToast("err", r.error || "发送失败");
                            } finally {
                              setPlan1Saving(false);
                            }
                          } else {
                            onToast("err", "请先回第 1 步填好邮箱和 16 位授权码！");
                          }
                        } else {
                          if (ntfyTopic.trim()) {
                            await handleSavePlan1Push(true);
                          } else if (botConfig.ntfy_push?.channel_id) {
                            setPlan1Saving(true);
                            try {
                              const r = await api.testPushChannel(botConfig.ntfy_push.channel_id);
                              await onRefresh();
                              if (r.ok) onToast("ok", "ntfy 测试通知已发出！");
                              else onToast("err", r.error || "发送失败");
                            } finally {
                              setPlan1Saving(false);
                            }
                          } else {
                            onToast("err", "请先回第 1 步起一个 ntfy 频道名！");
                          }
                        }
                      }}
                      className="w-full py-2.5 rounded-xl bg-emerald-600 text-white font-bold hover:bg-emerald-700 disabled:opacity-50 cursor-pointer inline-flex items-center justify-center gap-1.5"
                    >
                      {plan1Saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <BellRing className="w-3.5 h-3.5" />}
                      🔔 立刻发一条 0 元免费测试提醒
                    </button>
                  </div>
                </>
              )}

              {activePlan === "plan1" && stepIndex === 2 && (
                <>
                  <h3 className="text-lg font-extrabold text-slate-900">扫码，把机器人「贴」成手机桌面小图标</h3>
                  <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                    <div className="font-extrabold mb-1">💡 用 12 岁都能听懂的话讲原理</div>
                    手机浏览器扫下面真码后点「添加到主屏幕」，桌面上就会多出机器人图标——点开直接聊天，<strong>没有 5 秒超时</strong>，还能直接点回执跳课表！
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => setNetworkMode("lan")}
                      className={`px-3 py-1.5 rounded-xl text-xs font-bold cursor-pointer border ${
                        networkMode === "lan"
                          ? "bg-emerald-600 text-white border-emerald-600"
                          : "bg-white text-slate-600 border-slate-200"
                      }`}
                    >
                      🏠 在宿舍/家里（同 Wi-Fi 免配置）
                    </button>
                    <button
                      type="button"
                      onClick={() => setNetworkMode("tunnel")}
                      className={`px-3 py-1.5 rounded-xl text-xs font-bold cursor-pointer border ${
                        networkMode === "tunnel"
                          ? "bg-indigo-600 text-white border-indigo-600"
                          : "bg-white text-slate-600 border-slate-200"
                      }`}
                    >
                      🚇 出门在外（外网随行通道）
                    </button>
                  </div>

                  {networkMode === "tunnel" && !botConfig.endpoints.tunnel_active && (
                    <div className="rounded-xl bg-indigo-50 border border-indigo-200 p-3 space-y-2 text-xs">
                      <div className="font-bold text-indigo-900">当前外网通道未开，可以直接在这里一键打开：</div>
                      {remoteStatus && !remoteStatus.auth_enabled && (
                        <input
                          type="password"
                          value={inlineLockPwd}
                          onChange={(e) => setInlineLockPwd(e.target.value)}
                          placeholder="首次开启请顺便设一个至少 4 位访问口令"
                          className="w-full rounded-lg border border-indigo-200 bg-white px-2.5 py-1.5 text-xs"
                        />
                      )}
                      <button
                        type="button"
                        onClick={handleInlineStartTunnel}
                        disabled={startingTunnel}
                        className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white font-bold cursor-pointer"
                      >
                        {startingTunnel ? "正在打通外网..." : "🚀 一键开启外网通道"}
                      </button>
                    </div>
                  )}

                  <div className="rounded-2xl bg-slate-50 border border-slate-200 p-3.5 flex flex-col items-center gap-2">
                    {loadingQr ? (
                      <div className="py-6 text-xs text-slate-400 flex items-center gap-1.5">
                        <Loader2 className="w-4 h-4 animate-spin" /> 正在生成专属二维码...
                      </div>
                    ) : qrSvg ? (
                      <div
                        className="w-40 h-40 bg-white p-2 rounded-xl border border-slate-200 [&>svg]:w-full [&>svg]:h-full"
                        dangerouslySetInnerHTML={{ __html: qrSvg }}
                      />
                    ) : (
                      <div className="text-xs text-slate-400 py-4">请先开启对应网络通道</div>
                    )}
                    <div className="w-full flex items-center justify-between gap-2 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 text-[11px] font-mono">
                      <span className="truncate text-slate-700">{targetChatUrl}</span>
                      <button
                        type="button"
                        onClick={() => handleCopy(targetChatUrl, "专属聊天网址")}
                        className="text-indigo-600 hover:underline shrink-0 cursor-pointer"
                      >
                        复制
                      </button>
                    </div>
                  </div>
                </>
              )}

              {activePlan === "plan1" && stepIndex === 3 && (
                <>
                  <h3 className="text-lg font-extrabold text-slate-900">恭喜通关！再解锁「群通知秒变日程」</h3>
                  <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                    <div className="font-extrabold mb-1">💡 用 12 岁都能听懂的话讲原理</div>
                    以后在微信群看到长篇比赛通知或作业要求，不用自己抄日期！直接把链接/文本甩到下面的「任意门投喂口」，AI 自动提炼重点加进日程！
                  </div>
                  <div className="rounded-2xl bg-emerald-50 border border-emerald-200 p-3.5 flex items-center gap-3 text-xs text-emerald-900">
                    <Sparkles className="w-6 h-6 text-emerald-600 shrink-0" />
                    <div>
                      <strong>方案 1 已全部就绪！</strong> 每日早 07:50 / 晚 21:30 简报会自动送往你的微信，聊天点手机桌面小图标就行。
                    </div>
                  </div>
                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 space-y-2 text-xs">
                    <div className="font-bold text-slate-700">手机快捷指令 / 书签投喂地址：</div>
                    <div className="flex items-center justify-between gap-2 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 font-mono">
                      <span className="truncate">{botConfig.endpoints.ingest_webhook_url}</span>
                      <button
                        type="button"
                        onClick={() => handleCopy(botConfig.endpoints.ingest_webhook_url, "投喂接口地址")}
                        className="text-indigo-600 shrink-0 cursor-pointer"
                      >
                        复制
                      </button>
                    </div>
                    <div className="flex items-center justify-between gap-2 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 font-mono">
                      <span className="truncate">X-Ingest-Token: {botConfig.ingest_webhook_token}</span>
                      <button
                        type="button"
                        onClick={() => handleCopy(botConfig.ingest_webhook_token, "投喂密钥")}
                        className="text-indigo-600 shrink-0 cursor-pointer"
                      >
                        复制
                      </button>
                    </div>
                  </div>
                </>
              )}

              {/* ---------- 方案 2 左侧内容（飞书 / 钉钉长连接） ---------- */}
              {activePlan === "plan2" && stepIndex === 0 && (
                <>
                  <h3 className="text-lg font-extrabold text-slate-900">
                    在{platform === "feishu" ? "飞书" : "钉钉"}免费领养一只私人机器人
                  </h3>
                  <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                    <div className="font-extrabold mb-1">💡 用 12 岁都能听懂的话讲原理</div>
                    个人免费建一个 1 人小团队（不用营业执照，30 秒搞定），点「创建企业自建应用」并开启「机器人」能力，你就拥有了一只专属私聊机器人！
                  </div>
                  <ol className="space-y-2 text-xs text-slate-700">
                    <li className="flex gap-2 bg-slate-50 p-2.5 rounded-xl border border-slate-100">
                      <span className="w-5 h-5 rounded-full bg-rose-500 text-white font-bold flex items-center justify-center shrink-0">1</span>
                      <span>
                        打开{" "}
                        <a
                          href={
                            platform === "feishu"
                              ? "https://open.feishu.cn/app"
                              : "https://open-dev.dingtalk.com/fe/app"
                          }
                          target="_blank"
                          rel="noreferrer"
                          className="text-sky-600 font-semibold underline inline-flex items-center gap-0.5"
                        >
                          {platform === "feishu" ? "飞书开放平台" : "钉钉开放平台"} <ExternalLink className="w-3 h-3" />
                        </a>
                        ，扫码登录自己的 1 人小团队，点「创建企业自建应用」。
                      </span>
                    </li>
                    <li className="flex gap-2 bg-slate-50 p-2.5 rounded-xl border border-slate-100">
                      <span className="w-5 h-5 rounded-full bg-rose-500 text-white font-bold flex items-center justify-center shrink-0">2</span>
                      <span>在「添加应用能力」里点开「机器人」开关。</span>
                    </li>
                  </ol>
                </>
              )}

              {activePlan === "plan2" && stepIndex === 1 && (
                <>
                  <h3 className="text-lg font-extrabold text-slate-900">找到「身份证号」和「密码」，只抄这两个框！</h3>
                  <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                    <div className="font-extrabold mb-1">💡 用 12 岁都能听懂的话讲原理</div>
                    后台左边菜单一堆英文词统统不用看！点开「凭证与基础信息」，把 ID 和 Secret 这两个框复制过来就行。
                  </div>
                  <div className="rounded-2xl bg-slate-50 border border-slate-200 p-3.5 space-y-2.5 text-xs">
                    {platform === "feishu" ? (
                      <>
                        <label className="block text-slate-600 font-semibold">
                          飞书 App ID
                          <input
                            type="text"
                            value={feishuAppId}
                            onChange={(e) => setFeishuAppId(e.target.value)}
                            placeholder="cli_..."
                            className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800"
                          />
                        </label>
                        <label className="block text-slate-600 font-semibold">
                          飞书 App Secret {botConfig.feishu?.has_app_secret ? `（已保存：${botConfig.feishu.masked_app_secret}）` : ""}
                          <input
                            type="password"
                            value={feishuAppSecret}
                            onChange={(e) => setFeishuAppSecret(e.target.value)}
                            placeholder={botConfig.feishu?.has_app_secret ? "留空保持原 Secret 不变" : "粘贴 App Secret"}
                            className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800"
                          />
                        </label>
                      </>
                    ) : (
                      <>
                        <label className="block text-slate-600 font-semibold">
                          钉钉 Client ID (AppKey)
                          <input
                            type="text"
                            value={dingClientId}
                            onChange={(e) => setDingClientId(e.target.value)}
                            placeholder="ding..."
                            className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800"
                          />
                        </label>
                        <label className="block text-slate-600 font-semibold">
                          钉钉 Client Secret {botConfig.dingtalk?.has_client_secret ? `（已保存：${botConfig.dingtalk.masked_client_secret}）` : ""}
                          <input
                            type="password"
                            value={dingClientSecret}
                            onChange={(e) => setDingClientSecret(e.target.value)}
                            placeholder={botConfig.dingtalk?.has_client_secret ? "留空保持原 Secret 不变" : "粘贴 Client Secret"}
                            className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800"
                          />
                        </label>
                      </>
                    )}
                    <button
                      type="button"
                      onClick={handleSaveStreamCredentials}
                      disabled={savingStreamCfg}
                      className="w-full py-2 rounded-xl bg-sky-600 text-white font-bold hover:bg-sky-700 cursor-pointer"
                    >
                      {savingStreamCfg ? "保存中..." : "💾 保存这两个凭据"}
                    </button>
                  </div>
                </>
              )}

              {activePlan === "plan2" && stepIndex === 2 && (
                <>
                  <h3 className="text-lg font-extrabold text-slate-900">选「使用长连接」，千万别选请求网址！</h3>
                  <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                    <div className="font-extrabold mb-1">💡 用 12 岁都能听懂的话讲原理</div>
                    「长连接」就是你家电脑自己主动打电话连上{platform === "feishu" ? "飞书" : "钉钉"}并一直挂着不挂断！所以彻底免公网 IP、免外网隧道！
                  </div>
                  <div className="rounded-2xl bg-slate-50 border border-slate-200 p-3.5 space-y-2 text-xs text-slate-700">
                    <div className="font-bold">✅ 后台自检清单（全打勾再去下一步）：</div>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input type="checkbox" checked={checkLongConn} onChange={(e) => setCheckLongConn(e.target.checked)} />
                      <span>
                        已选「{platform === "feishu" ? "使用长连接接收事件" : "Stream 模式"}」（没选填写请求网址）
                      </span>
                    </label>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input type="checkbox" checked={checkPerm} onChange={(e) => setCheckPerm(e.target.checked)} />
                      <span>
                        {platform === "feishu"
                          ? "已添加「接收消息 (im.message.receive_v1)」事件并开通读取/发送消息权限"
                          : "已保存机器人 Stream 模式配置"}
                      </span>
                    </label>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input type="checkbox" checked={checkPublish} onChange={(e) => setCheckPublish(e.target.checked)} />
                      <span>已经在开放平台点过「创建版本并发布」（自己小团队秒过审）</span>
                    </label>
                  </div>
                </>
              )}

              {activePlan === "plan2" && stepIndex === 3 && (
                <>
                  <h3 className="text-lg font-extrabold text-slate-900">一键拨通长连接，打开手机直接聊！</h3>
                  <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                    <div className="font-extrabold mb-1">💡 用 12 岁都能听懂的话讲原理</div>
                    点击下面按钮后，你的电脑会和{platform === "feishu" ? "飞书" : "钉钉"}建立一条加密专线。接通后去手机端给机器人发一句「你好」，系统还会顺手记住你，以后早晚报直接发过来！
                  </div>
                  <div className="rounded-2xl bg-slate-50 border border-slate-200 p-3.5 space-y-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-700">当前连接状态：</span>
                      <span
                        className={`inline-flex items-center gap-1.5 font-bold ${
                          wsRunning
                            ? "text-emerald-600"
                            : currentStreamRt?.status === "error"
                              ? "text-rose-600"
                              : "text-slate-500"
                        }`}
                      >
                        <span
                          className={`w-2 h-2 rounded-full ${
                            wsRunning ? "bg-emerald-500 animate-pulse" : currentStreamRt?.status === "error" ? "bg-rose-500" : "bg-slate-400"
                          }`}
                        />
                        {wsRunning
                          ? "🟢 在线中（已拨通）"
                          : currentStreamRt?.status === "connecting"
                            ? "🟡 正在拨号..."
                            : currentStreamRt?.status === "error"
                              ? "🔴 连接异常"
                              : "⚪ 未启动"}
                      </span>
                    </div>

                    {currentStreamRt?.last_error && (
                      <div className="rounded-xl bg-rose-50 border border-rose-200 p-2.5 text-rose-800 leading-relaxed">
                        <strong>人话排错提示：</strong> {currentStreamRt.last_error}
                      </div>
                    )}

                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={togglingStream || !streamReady}
                        onClick={() => handleToggleStream(true)}
                        className="flex-1 py-2.5 px-3 rounded-xl bg-sky-600 text-white font-bold hover:bg-sky-700 disabled:opacity-50 cursor-pointer inline-flex items-center justify-center gap-1.5"
                      >
                        {togglingStream ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <PlugZap className="w-3.5 h-3.5" />}
                        {wsRunning ? "🔄 重新拨通长连接" : "🔌 一键拨通长连接"}
                      </button>
                      {wsRunning && (
                        <button
                          type="button"
                          disabled={togglingStream}
                          onClick={() => handleToggleStream(false)}
                          className="py-2.5 px-3 rounded-xl border border-slate-300 bg-white text-slate-700 font-semibold hover:bg-slate-100 cursor-pointer"
                        >
                          断开
                        </button>
                      )}
                    </div>

                    {!streamReady && (
                      <div className="text-amber-700">⚠️ 还没填写 ID/Secret，请先回第 2 步保存凭据。</div>
                    )}

                    <div className="text-[11px] text-slate-500">
                      主动推送绑定对象：
                      {platform === "feishu"
                        ? botConfig.feishu?.last_chat_id
                          ? `✅ 已记住你的飞书会话（${botConfig.feishu.last_chat_id}）`
                          : "⏳ 在手机飞书给机器人发 1 句消息后自动记住"
                        : botConfig.dingtalk?.last_staff_id
                          ? `✅ 已记住你的钉钉账号（${botConfig.dingtalk.last_staff_id}）`
                          : "⏳ 在手机钉钉给机器人发 1 句消息后自动记住"}
                    </div>
                  </div>
                </>
              )}

              {/* ---------- 方案 3 左侧内容（微信测试号满血版） ---------- */}
              {activePlan === "plan3" && stepIndex === 0 && (
                <>
                  <h3 className="text-lg font-extrabold text-slate-900">就在这里一键开个「外网门牌号」</h3>
                  <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                    <div className="font-extrabold mb-1">💡 用 12 岁都能听懂的话讲原理</div>
                    微信服务器要把消息递到你家电脑，需要一个公网门牌号。不用切去别的页面，直接在这里点按钮，门牌号和暗号就会自动拼好！
                  </div>
                  <div className="rounded-2xl bg-slate-50 border border-slate-200 p-3.5 space-y-2.5 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-700">外网通道状态：</span>
                      <span className={botConfig.endpoints.tunnel_active ? "text-emerald-600 font-bold" : "text-amber-700 font-bold"}>
                        {botConfig.endpoints.tunnel_active ? "🟢 已开启外网门牌号" : "⚪ 尚未开启"}
                      </span>
                    </div>

                    {!botConfig.endpoints.tunnel_active && remoteStatus && !remoteStatus.auth_enabled && (
                      <input
                        type="password"
                        value={inlineLockPwd}
                        onChange={(e) => setInlineLockPwd(e.target.value)}
                        placeholder="首次开通道请先设个至少 4 位的个人访问口令"
                        className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                      />
                    )}

                    <button
                      type="button"
                      disabled={startingTunnel}
                      onClick={handleInlineStartTunnel}
                      className="w-full py-2.5 rounded-xl bg-violet-600 text-white font-bold hover:bg-violet-700 disabled:opacity-50 cursor-pointer inline-flex items-center justify-center gap-1.5"
                    >
                      {startingTunnel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Wifi className="w-3.5 h-3.5" />}
                      {botConfig.endpoints.tunnel_active ? "🔄 刷新/重连外网门牌号" : "🚀 一键开启外网通道"}
                    </button>

                    <div className="flex items-center justify-between gap-2 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 font-mono">
                      <span className="truncate">{botConfig.endpoints.wechat_mp_callback_url}</span>
                      <button
                        type="button"
                        onClick={() => handleCopy(botConfig.endpoints.wechat_mp_callback_url, "测试号 URL")}
                        className="text-violet-600 shrink-0 cursor-pointer inline-flex items-center gap-0.5"
                      >
                        <Copy className="w-3 h-3" /> 复制 URL
                      </button>
                    </div>
                    <div className="flex items-center justify-between gap-2 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 font-mono">
                      <span className="truncate">Token: {mpToken || botConfig.wechat_mp?.token}</span>
                      <button
                        type="button"
                        onClick={() => handleCopy(mpToken || botConfig.wechat_mp?.token || "", "测试号 Token")}
                        className="text-violet-600 shrink-0 cursor-pointer inline-flex items-center gap-0.5"
                      >
                        <Copy className="w-3 h-3" /> 复制暗号
                      </button>
                    </div>
                  </div>
                </>
              )}

              {activePlan === "plan3" && stepIndex === 1 && (
                <>
                  <h3 className="text-lg font-extrabold text-slate-900">微信扫一扫进测试号，抄走「防超时双钥匙」</h3>
                  <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                    <div className="font-extrabold mb-1">💡 为什么一定要抄这两行？</div>
                    微信有个坏脾气：只等 5 秒就挂电话！填上顶部的 <code>appID</code> 和 <code>appsecret</code> 后，ScholarPilot 会先回“收到”，想完再通过<strong>客服消息</strong>把长答案完整推回你微信，永不超时！
                  </div>
                  <div className="text-xs">
                    <a
                      href="https://mp.weixin.qq.com/debug/cgi-bin/sandbox?t=sandbox/login"
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-violet-700 font-bold underline"
                    >
                      点这里打开微信公众平台测试号网页 <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  </div>
                  <div className="rounded-2xl bg-slate-50 border border-slate-200 p-3.5 space-y-2.5 text-xs">
                    <label className="block font-semibold text-slate-600">
                      测试号 appID
                      <input
                        type="text"
                        value={mpAppId}
                        onChange={(e) => setMpAppId(e.target.value)}
                        placeholder="wx..."
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800"
                      />
                    </label>
                    <label className="block font-semibold text-slate-600">
                      测试号 appsecret {botConfig.wechat_mp?.has_app_secret ? `（已保存：${botConfig.wechat_mp.masked_app_secret}）` : ""}
                      <input
                        type="password"
                        value={mpAppSecret}
                        onChange={(e) => setMpAppSecret(e.target.value)}
                        placeholder={botConfig.wechat_mp?.has_app_secret ? "留空保持原 appsecret 不变" : "粘贴 appsecret"}
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800"
                      />
                    </label>
                  </div>
                </>
              )}

              {activePlan === "plan3" && stepIndex === 2 && (
                <>
                  <h3 className="text-lg font-extrabold text-slate-900">把门牌号和暗号贴回测试号，记住顺序！</h3>
                  <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                    <div className="font-extrabold mb-1">💡 顺序口诀</div>
                    先点下面紫色的<strong>「第一步：保存本地设置」</strong>，等提示成功了，再去微信测试号网页的「接口配置信息」贴入 URL 和 Token 点绿色「提交」！
                  </div>
                  <div className="rounded-2xl bg-slate-50 border border-slate-200 p-3.5 space-y-2.5 text-xs">
                    <label className="block font-semibold text-slate-600">
                      接口暗号 Token（已自动生成，可直接用）
                      <input
                        type="text"
                        value={mpToken}
                        onChange={(e) => setMpToken(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-mono text-slate-800"
                      />
                    </label>
                    <button
                      type="button"
                      disabled={savingMp}
                      onClick={handleSaveMpConfig}
                      className="w-full py-2.5 rounded-xl bg-violet-600 text-white font-bold hover:bg-violet-700 cursor-pointer"
                    >
                      {savingMp ? "保存中..." : "💾 第一步：先保存测试号全部参数"}
                    </button>
                    <div className="flex items-center justify-between gap-2 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 font-mono">
                      <span className="truncate">{botConfig.endpoints.wechat_mp_callback_url}</span>
                      <button
                        type="button"
                        onClick={() => handleCopy(botConfig.endpoints.wechat_mp_callback_url, "URL")}
                        className="text-violet-600 shrink-0 cursor-pointer"
                      >
                        复制 URL
                      </button>
                    </div>
                  </div>
                </>
              )}

              {activePlan === "plan3" && stepIndex === 3 && (
                <>
                  <h3 className="text-lg font-extrabold text-slate-900">微信扫码关注，发一句「你好」就通关！</h3>
                  <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 leading-relaxed">
                    <div className="font-extrabold mb-1">💡 最后一步</div>
                    用自己微信扫测试号网页下面的「测试号二维码」点关注，给它发一句「你好」！系统会自动记住你的微信，以后长回答和早晚报全都能送达！
                  </div>
                  <div className="rounded-2xl bg-slate-50 border border-slate-200 p-3.5 space-y-2.5 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-700">微信绑定状态：</span>
                      <span className={botConfig.wechat_mp?.last_openid ? "text-emerald-600 font-bold" : "text-amber-700 font-bold"}>
                        {botConfig.wechat_mp?.last_openid
                          ? `✅ 已绑定（${botConfig.wechat_mp.last_openid.slice(0, 10)}...）`
                          : "⏳ 请先关注并给测试号发句「你好」"}
                      </span>
                    </div>

                    <label className="block font-semibold text-slate-600">
                      可选：测试号模板消息 ID（填了后就算 48 小时不聊天也能推早晚报）
                      <div className="flex gap-2 mt-1">
                        <input
                          type="text"
                          value={mpTemplateId}
                          onChange={(e) => setMpTemplateId(e.target.value)}
                          placeholder="留空则默认走客服消息推送"
                          className="flex-1 rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-800"
                        />
                        <button
                          type="button"
                          onClick={handleSaveMpConfig}
                          className="px-3 py-1.5 rounded-xl bg-slate-800 text-white font-semibold cursor-pointer"
                        >
                          保存
                        </button>
                      </div>
                    </label>

                    <button
                      type="button"
                      disabled={testingMp || !botConfig.wechat_mp?.async_ready}
                      onClick={() => handleTestMp(Boolean(mpTemplateId.trim()))}
                      className="w-full py-2.5 rounded-xl bg-violet-600 text-white font-bold hover:bg-violet-700 disabled:opacity-50 cursor-pointer inline-flex items-center justify-center gap-1.5"
                    >
                      {testingMp ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <CheckCircle2 className="w-3.5 h-3.5" />}
                      📨 立刻发一条微信测试消息验收
                    </button>
                  </div>
                </>
              )}
            </div>

            {/* 右侧：高保真矢量红框图 */}
            <div className="lg:col-span-7 rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-extrabold text-slate-900">🖼️ 看图照着点（高保真界面示意图）</span>
                <span className="text-xs px-2.5 py-0.5 rounded-full font-bold bg-rose-50 text-rose-600">
                  红圈 = 你要点的位置
                </span>
              </div>
              <div className="bg-slate-100 border border-slate-200 rounded-2xl p-2.5">
                <WizardIllustration
                  plan={activePlan}
                  stepIndex={stepIndex}
                  botName={botName}
                  platform={platform}
                  plan1Mode={plan1Mode}
                  pushConfigured={Boolean(
                    plan1Mode === "email" ? botConfig.email_push?.configured : botConfig.ntfy_push?.configured
                  )}
                  chatUrl={targetChatUrl}
                  wsRunning={wsRunning}
                  tunnelActive={botConfig.endpoints.tunnel_active}
                  mpCallbackUrl={botConfig.endpoints.wechat_mp_callback_url}
                  mpToken={mpToken || botConfig.wechat_mp?.token || ""}
                />
              </div>
              <div className="text-xs text-slate-400 flex items-center justify-between">
                <span>画面里的网址、昵称与绿灯状态实时同步当前系统</span>
                <span>矢量高清</span>
              </div>
            </div>
          </div>

          {/* 底部上一步 / 下一步导航 */}
          <div className="rounded-2xl bg-white border border-slate-200/80 px-5 py-3.5 shadow-2xs flex items-center justify-between gap-3">
            <button
              type="button"
              disabled={stepIndex === 0}
              onClick={() => setStepIndex((i) => Math.max(0, i - 1))}
              className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-bold text-slate-700 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
            >
              ← 上一步
            </button>
            <span className="text-xs font-semibold text-slate-500">当前第 {stepIndex + 1} 步，共 4 步</span>
            <button
              type="button"
              onClick={() => {
                if (stepIndex < 3) {
                  setStepIndex((i) => i + 1);
                } else {
                  setActivePlan(null);
                  onToast("ok", "恭喜通关！已返回方案总览页。");
                }
              }}
              className={`px-4 py-2 rounded-xl text-xs font-bold text-white cursor-pointer ${
                stepIndex === 3 ? "bg-emerald-600 hover:bg-emerald-700" : "bg-indigo-600 hover:bg-indigo-700"
              }`}
            >
              {stepIndex === 3 ? "🎉 完成配置，返回总览" : "这一步做好了，下一步 →"}
            </button>
          </div>
        </div>
      )}

      {/* ================= 人话诊断急救箱弹窗 ================= */}
      {showDiagModal && (
        <div
          className="fixed inset-0 bg-slate-900/45 backdrop-blur-xs z-50 flex items-center justify-center p-4"
          onClick={() => setShowDiagModal(false)}
        >
          <div
            className="bg-white rounded-2xl max-w-2xl w-full max-h-[85vh] overflow-y-auto p-6 shadow-xl space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-lg font-extrabold text-slate-900">🩺 人话诊断急救箱</h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  先把你当前的系统实况帮你扫一遍，再附上小白最常遇到的 3 个卡壳翻译：
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowDiagModal(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* 实时报错自检 */}
            {(feishuRt?.last_error || dingRt?.last_error) && (
              <div className="rounded-xl bg-rose-50 border border-rose-200 p-3.5 text-xs text-rose-900 space-y-1">
                <div className="font-bold flex items-center gap-1">
                  <AlertTriangle className="w-4 h-4" /> 检测到当前长连接异常：
                </div>
                {feishuRt?.last_error && <div>• 飞书：{feishuRt.last_error}</div>}
                {dingRt?.last_error && <div>• 钉钉：{dingRt.last_error}</div>}
              </div>
            )}

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-1.5 text-xs">
              <span className="inline-block font-mono bg-rose-50 text-rose-700 px-2 py-0.5 rounded">
                QQ/163 邮箱提示：535 认证失败
              </span>
              <div className="font-bold text-slate-900">💬 翻译成人话：</div>
              <p className="text-slate-600 leading-relaxed">
                九成是因为把 <strong>QQ 登录密码</strong> 填进授权码框了！请去 QQ 邮箱网页版「设置 → 账号 → POP3/IMAP/SMTP 服务」点开启并生成一串 16 位英文授权码填进去。
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-1.5 text-xs">
              <span className="inline-block font-mono bg-rose-50 text-rose-700 px-2 py-0.5 rounded">
                企微报错：errcode=60020, not allow to access from your ip
              </span>
              <div className="font-bold text-slate-900">💬 翻译成人话：</div>
              <p className="text-slate-600 leading-relaxed">
                你家电脑宽带的公网 IP 会变，企微安全门卫把门锁住了！不想花钱租云服务器搭反代的话，直接用<strong>方案 1（QQ邮箱微信提醒 / ntfy）</strong>或<strong>方案 2（飞书/钉钉长连接）</strong>，零成本秒通。
              </p>
              <button
                type="button"
                onClick={() => {
                  setShowDiagModal(false);
                  setActivePlan("plan2");
                  setStepIndex(0);
                }}
                className="mt-1 px-3 py-1 rounded-lg bg-emerald-600 text-white font-semibold cursor-pointer"
              >
                一键切去方案 2 →
              </button>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-1.5 text-xs">
              <span className="inline-block font-mono bg-rose-50 text-rose-700 px-2 py-0.5 rounded">
                微信测试号提示：配置失败（Token 验证未通过）
              </span>
              <div className="font-bold text-slate-900">💬 翻译成人话：</div>
              <p className="text-slate-600 leading-relaxed">
                九成是顺序反了或外网通道没开！请确认：① 方案 3 第 1 步已开启外网通道；② 先在本页面点「保存测试号全部参数」，再去测试号网页点绿色的「提交」。
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-1.5 text-xs">
              <span className="inline-block font-mono bg-rose-50 text-rose-700 px-2 py-0.5 rounded">
                飞书/钉钉里发消息给机器人，已读不回？
              </span>
              <div className="font-bold text-slate-900">💬 翻译成人话：</div>
              <p className="text-slate-600 leading-relaxed">
                99% 是忘了开放平台最后那一下<strong>「创建版本并发布」</strong>，或者事件订阅里不小心选了“填写请求网址”而不是「使用长连接接收事件」。改好重发布一次立刻就好！
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
