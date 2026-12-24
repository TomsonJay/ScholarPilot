import type { ReactNode } from "react";

/**
 * 通关向导高保真矢量红框示意图组件集合
 * 严格与 ScholarPilot 清爽界面风格一致，且直接绑定真实状态（botName、真实地址、真实绿灯态）
 */

function SvgWindowShell({
  title,
  height = 350,
  children,
}: {
  title: string;
  height?: number;
  children: ReactNode;
}) {
  return (
    <svg
      viewBox={`0 0 640 ${height}`}
      className="w-full h-auto block rounded-xl"
      xmlns="http://www.w3.org/2000/svg"
      fontFamily="PingFang SC, Microsoft YaHei, sans-serif"
    >
      <defs>
        <filter id="spWizardShadow" x="-5%" y="-5%" width="110%" height="115%">
          <feDropShadow dx="0" dy="3" stdDeviation="4" floodColor="#0f172a" floodOpacity="0.08" />
        </filter>
      </defs>
      <rect x="4" y="4" width="632" height={height - 8} rx="14" fill="#ffffff" stroke="#cbd5e1" strokeWidth="1.5" />
      <rect x="4" y="4" width="632" height="34" rx="14" fill="#f1f5f9" />
      <rect x="4" y="24" width="632" height="14" fill="#f1f5f9" />
      <line x1="4" y1="38" x2="636" y2="38" stroke="#e2e8f0" strokeWidth="1" />
      <circle cx="22" cy="21" r="5" fill="#fb7185" />
      <circle cx="38" cy="21" r="5" fill="#fbbf24" />
      <circle cx="54" cy="21" r="5" fill="#34d399" />
      <rect x="110" y="11" width="420" height="20" rx="6" fill="#ffffff" stroke="#cbd5e1" />
      <text x="320" y="25" textAnchor="middle" fontSize="11.5" fill="#475569" fontWeight="600">
        {title}
      </text>
      {children}
    </svg>
  );
}

function SvgRedFocus({
  x,
  y,
  w,
  h,
  num,
  labelText = "",
  labelAbove = false,
}: {
  x: number;
  y: number;
  w: number;
  h: number;
  num: string;
  labelText?: string;
  labelAbove?: boolean;
}) {
  const ly = labelAbove ? y - 10 : y + h + 18;
  const badgeW = Math.max(96, labelText.length * 12 + 16);
  return (
    <g>
      <rect
        x={x}
        y={y}
        width={w}
        height={h}
        rx="8"
        fill="rgba(239,68,68,0.06)"
        stroke="#ef4444"
        strokeWidth="2.5"
        strokeDasharray="6 4"
      />
      <circle cx={x + w - 2} cy={y + 2} r="12" fill="#ef4444" stroke="#ffffff" strokeWidth="2" />
      <text x={x + w - 2} y={y + 6} textAnchor="middle" fontSize="12" fontWeight="800" fill="#ffffff">
        {num}
      </text>
      {labelText && (
        <>
          <rect x={x} y={ly - 13} width={badgeW} height="20" rx="6" fill="#ef4444" />
          <text x={x + 8} y={ly + 1} fontSize="11" fontWeight="700" fill="#ffffff">
            {labelText}
          </text>
        </>
      )}
    </g>
  );
}

export interface WizardIllustrationProps {
  plan: "plan1" | "plan2" | "plan3";
  stepIndex: number;
  botName: string;
  platform: "feishu" | "dingtalk";
  plan1Mode?: "email" | "ntfy";
  pushConfigured: boolean;
  chatUrl: string;
  wsRunning: boolean;
  tunnelActive: boolean;
  mpCallbackUrl: string;
  mpToken: string;
}

/**
 * 根据当前选中的方案与步骤编号渲染对应高保真红框标注 SVG 界面图
 */
export function WizardIllustration(props: WizardIllustrationProps) {
  const {
    plan,
    stepIndex,
    botName,
    platform,
    plan1Mode = "email",
    pushConfigured,
    chatUrl,
    wsRunning,
    tunnelActive,
    mpCallbackUrl,
    mpToken,
  } = props;

  const pName = platform === "feishu" ? "飞书" : "钉钉";
  const pIdLabel = platform === "feishu" ? "App ID" : "Client ID (AppKey)";
  const pSecLabel = platform === "feishu" ? "App Secret" : "Client Secret";

  // ===================== 方案 1：4 步插图（0 元永久免费：QQ邮箱微信提醒 / ntfy） =====================
  if (plan === "plan1") {
    if (stepIndex === 0) {
      if (plan1Mode === "ntfy") {
        return (
          <SvgWindowShell title="ntfy · 零注册免实名 10 秒手机弹窗">
            <rect x="24" y="54" width="276" height="276" rx="12" fill="#f8fafc" stroke="#e2e8f0" />
            <text x="44" y="84" fontSize="13.5" fontWeight="800" fill="#0f172a">
              1. 手机装个免费开源 App：ntfy
            </text>
            <text x="44" y="108" fontSize="11.5" fill="#475569">
              • 不用手机号、不用微信扫码、不用实名
            </text>
            <text x="44" y="128" fontSize="11.5" fill="#475569">
              • 苹果 App Store / 安卓酷安 F-Droid 都有
            </text>
            <rect x="44" y="148" width="236" height="156" rx="12" fill="#ffffff" stroke="#cbd5e1" />
            <text x="62" y="176" fontSize="12.5" fontWeight="800" fill="#059669">
              2. 给自己起一个秘密频道名
            </text>
            <text x="62" y="200" fontSize="11.5" fill="#475569">
              例如：sp_tom_9821（越像密码越好）
            </text>
            <text x="62" y="222" fontSize="11.5" fill="#475569">
              只要两边填一样的频道名，电脑一发，
            </text>
            <text x="62" y="242" fontSize="11.5" fill="#475569">
              你的手机 1 秒就会震动弹窗！
            </text>
            <rect x="62" y="258" width="200" height="32" rx="8" fill="#ecfdf5" stroke="#6ee7b7" />
            <text x="162" y="278" textAnchor="middle" fontSize="12" fontWeight="700" fill="#065f46">
              ✓ 100% 永久免费开源
            </text>

            <rect x="338" y="54" width="268" height="282" rx="22" fill="#1e293b" />
            <rect x="348" y="64" width="248" height="262" rx="16" fill="#ffffff" />
            <rect x="348" y="64" width="248" height="40" rx="16" fill="#059669" />
            <rect x="348" y="88" width="248" height="16" fill="#059669" />
            <text x="370" y="90" fontSize="13" fontWeight="800" fill="#fff">
              ntfy 手机端 · 订阅频道
            </text>
            <text x="368" y="132" fontSize="12" fontWeight="700" fill="#475569">
              点右下角「+」输入频道名：
            </text>
            <rect x="368" y="144" width="208" height="36" rx="8" fill="#f8fafc" stroke="#cbd5e1" />
            <text x="380" y="167" fontSize="12.5" fontFamily="monospace" fill="#0f172a">
              sp_learn_8392a
            </text>
            <rect x="368" y="194" width="208" height="36" rx="8" fill="#059669" />
            <text x="472" y="217" textAnchor="middle" fontSize="12.5" fontWeight="800" fill="#fff">
              Subscribe（订阅）
            </text>
            <circle cx="560" cy="290" r="18" fill="#059669" />
            <text x="560" y="296" textAnchor="middle" fontSize="20" fontWeight="800" fill="#fff">
              +
            </text>

            <SvgRedFocus x={536} y={266} w={48} h={48} num="1" labelText="① 点 + 号" labelAbove />
            <SvgRedFocus x={364} y={140} w={216} h={94} num="2" labelText="② 填一样频道名" />
          </SvgWindowShell>
        );
      }

      return (
        <SvgWindowShell title="QQ邮箱网页版 · 免费领 16 位授权码 + 打开微信提醒">
          {/* 左半边：QQ邮箱网页版开启 SMTP */}
          <rect x="20" y="52" width="356" height="282" rx="12" fill="#ffffff" stroke="#cbd5e1" />
          <rect x="20" y="52" width="356" height="36" rx="12" fill="#1d4ed8" />
          <rect x="20" y="72" width="356" height="16" fill="#1d4ed8" />
          <text x="36" y="75" fontSize="12.5" fontWeight="800" fill="#fff">
            QQ 邮箱网页版 → 设置 → 账号
          </text>
          <text x="36" y="112" fontSize="12" fontWeight="800" fill="#0f172a">
            POP3 / IMAP / SMTP 服务（免费！）
          </text>
          <rect x="36" y="124" width="324" height="72" rx="10" fill="#f8fafc" stroke="#cbd5e1" />
          <text x="48" y="146" fontSize="11.5" fill="#334155">
            POP3/SMTP服务：已开启
          </text>
          <rect x="48" y="158" width="142" height="28" rx="6" fill="#059669" />
          <text x="119" y="176" textAnchor="middle" fontSize="11.5" fontWeight="700" fill="#fff">
            生成授权码（16位）
          </text>

          <rect x="36" y="212" width="324" height="104" rx="10" fill="#ecfdf5" stroke="#6ee7b7" />
          <text x="50" y="236" fontSize="12" fontWeight="800" fill="#065f46">
            生成的 16 位授权码（类似密码）：
          </text>
          <rect x="50" y="246" width="296" height="30" rx="6" fill="#ffffff" stroke="#a7f3d0" />
          <text x="64" y="266" fontSize="12.5" fontFamily="monospace" fontWeight="800" fill="#047857">
            abcd efgh ijkl mnop
          </text>
          <text x="50" y="298" fontSize="11" fill="#065f46">
            ⚠️ 填左边框里的就是这 16 位码，不是 QQ 密码！
          </text>

          {/* 右半边：微信里顺手打开QQ邮箱提醒 */}
          <rect x="392" y="52" width="228" height="282" rx="22" fill="#1e293b" />
          <rect x="402" y="62" width="208" height="262" rx="16" fill="#f8fafc" />
          <text x="506" y="88" textAnchor="middle" fontSize="12" fontWeight="800" fill="#0f172a">
            微信自带「QQ邮箱提醒」
          </text>
          <rect x="414" y="102" width="184" height="106" rx="10" fill="#ffffff" stroke="#e2e8f0" />
          <text x="426" y="124" fontSize="11.5" fill="#475569">
            微信 → 我 → 设置 → 通用
          </text>
          <text x="426" y="144" fontSize="11.5" fill="#475569">
            → 辅助功能 →
          </text>
          <rect x="424" y="156" width="164" height="36" rx="8" fill="#ecfdf5" stroke="#10b981" />
          <text x="506" y="178" textAnchor="middle" fontSize="12" fontWeight="800" fill="#065f46">
            📧 启用 QQ邮箱提醒
          </text>
          <rect x="414" y="222" width="184" height="86" rx="10" fill="#fffbeb" stroke="#fde68a" />
          <text x="426" y="244" fontSize="11.5" fontWeight="800" fill="#92400e">
            🎉 0 元永久免费！
          </text>
          <text x="426" y="264" fontSize="11" fill="#78350f">
            腾讯官方通道，不收实名费、
          </text>
          <text x="426" y="282" fontSize="11" fill="#78350f">
            不限条数、永远不会跑路～
          </text>

          <SvgRedFocus x={44} y={154} w={152} h={36} num="1" labelText="① 点生成 16 位授权码" />
          <SvgRedFocus x={420} y={152} w={172} h={44} num="2" labelText="② 微信打开提醒" />
        </SvgWindowShell>
      );
    }

    if (stepIndex === 1) {
      return (
        <SvgWindowShell title="ScholarPilot · 0 元免费通道点火测试">
          <rect x="26" y="58" width="276" height="270" rx="12" fill="#f8fafc" stroke="#cbd5e1" />
          <text x="46" y="88" fontSize="13.5" fontWeight="800" fill="#0f172a">
            💻 电脑端配置状态
          </text>
          <rect x="46" y="106" width="236" height="58" rx="10" fill="#ffffff" stroke="#e2e8f0" />
          <text x="60" y="128" fontSize="12" fill="#64748b">
            机器人昵称：{botName}
          </text>
          <text x="60" y="150" fontSize="12" fill={pushConfigured ? "#059669" : "#d97706"} fontWeight="700">
            {pushConfigured ? `✓ ${plan1Mode === "ntfy" ? "ntfy 免费频道" : "免费邮箱通道"}已保存` : "⏳ 请先填入并保存暗号"}
          </text>
          <rect x="46" y="184" width="236" height="42" rx="10" fill="#059669" />
          <text x="164" y="210" textAnchor="middle" fontSize="13" fontWeight="800" fill="#fff">
            🔔 点这里测试发一条免费提醒
          </text>
          <text x="46" y="256" fontSize="11.5" fill="#64748b">
            以后自动推送：早 7:50 早报
          </text>
          <text x="46" y="276" fontSize="11.5" fill="#64748b">
            课前提醒 · DDL 倒计时 · 雷达新公告
          </text>

          <path d="M 312 195 L 366 195" stroke="#10b981" strokeWidth="3" strokeDasharray="6 4" />
          <polygon points="364,188 378,195 364,202" fill="#10b981" />

          <rect x="386" y="54" width="222" height="282" rx="24" fill="#1e293b" stroke="#0f172a" strokeWidth="3" />
          <rect x="396" y="64" width="202" height="262" rx="18" fill="#f1f5f9" />
          <rect x="468" y="70" width="58" height="10" rx="5" fill="#0f172a" />
          <rect x="406" y="92" width="182" height="86" rx="12" fill="#ffffff" filter="url(#spWizardShadow)" />
          <rect x="416" y="103" width="22" height="22" rx="6" fill={plan1Mode === "ntfy" ? "#059669" : "#07c160"} />
          <text x="427" y="118" textAnchor="middle" fontSize="11" fontWeight="800" fill="#fff">
            {plan1Mode === "ntfy" ? "N" : "邮"}
          </text>
          <text x="444" y="118" fontSize="12" fontWeight="800" fill="#0f172a">
            {plan1Mode === "ntfy" ? "ntfy 免费通知" : "微信 · QQ邮箱提醒"}
          </text>
          <text x="416" y="139" fontSize="11.5" fontWeight="700" fill="#059669">
            🔔 {botName}测试通知
          </text>
          <text x="416" y="156" fontSize="11" fill="#475569">
            恭喜！0 元免费通道打通啦，
          </text>
          <text x="416" y="170" fontSize="11" fill="#475569">
            上课和 DDL 都会准时叫你～
          </text>
          <rect x="406" y="192" width="182" height="46" rx="10" fill="#ecfdf5" stroke="#a7f3d0" />
          <text x="497" y="213" textAnchor="middle" fontSize="11.5" fontWeight="700" fill="#065f46">
            💬 聊天点手机桌面小图标
          </text>
          <text x="497" y="229" textAnchor="middle" fontSize="11" fill="#047857">
            下一步教你 10 秒装好它
          </text>

          <SvgRedFocus x={42} y={180} w={244} h={50} num="1" labelText="① 点左侧保存并测试" />
          <SvgRedFocus x={402} y={88} w={190} h={94} num="2" labelText="② 手机秒弹通知" />
        </SvgWindowShell>
      );
    }

    if (stepIndex === 2) {
      return (
        <SvgWindowShell title="ScholarPilot · 手机专属聊天入口（PWA）">
          <rect x="26" y="56" width="276" height="274" rx="12" fill="#f8fafc" stroke="#cbd5e1" />
          <text x="164" y="84" textAnchor="middle" fontSize="13.5" fontWeight="800" fill="#0f172a">
            📱 用手机浏览器扫左侧真码
          </text>
          <rect x="92" y="100" width="144" height="144" rx="12" fill="#ffffff" stroke="#cbd5e1" />
          <rect x="110" y="118" width="28" height="28" fill="#0f172a" />
          <rect x="116" y="124" width="16" height="16" fill="#fff" />
          <rect x="120" y="128" width="8" height="8" fill="#0f172a" />
          <rect x="190" y="118" width="28" height="28" fill="#0f172a" />
          <rect x="196" y="124" width="16" height="16" fill="#fff" />
          <rect x="200" y="128" width="8" height="8" fill="#0f172a" />
          <rect x="110" y="198" width="28" height="28" fill="#0f172a" />
          <rect x="116" y="204" width="16" height="16" fill="#fff" />
          <rect x="120" y="208" width="8" height="8" fill="#0f172a" />
          <rect x="150" y="128" width="28" height="18" fill="#0f172a" />
          <rect x="148" y="160" width="34" height="24" fill="#4f46e5" rx="4" />
          <text x="165" y="176" textAnchor="middle" fontSize="11" fontWeight="800" fill="#fff">
            学
          </text>
          <rect x="150" y="198" width="26" height="28" fill="#0f172a" />
          <rect x="188" y="180" width="28" height="44" fill="#0f172a" />
          <text x="164" y="268" textAnchor="middle" fontSize="10.5" fill="#475569">
            {chatUrl.slice(0, 38)}
          </text>
          <text x="164" y="290" textAnchor="middle" fontSize="11.5" fontWeight="700" fill="#059669">
            扫码打开直达「和{botName}聊天」
          </text>

          <rect x="348" y="52" width="256" height="284" rx="24" fill="#1e293b" />
          <rect x="358" y="62" width="236" height="264" rx="18" fill="#ffffff" />
          <rect x="370" y="76" width="212" height="36" rx="10" fill="#eef2ff" />
          <circle cx="388" cy="94" r="11" fill="#10b981" />
          <text x="388" y="98" textAnchor="middle" fontSize="11" fontWeight="800" fill="#fff">
            学
          </text>
          <text x="406" y="98" fontSize="12" fontWeight="800" fill="#312e81">
            {botName} · 专属聊天
          </text>
          <rect x="430" y="122" width="146" height="28" rx="10" fill="#4f46e5" />
          <text x="503" y="140" textAnchor="middle" fontSize="11" fill="#fff">
            帮我记周五交高数作业
          </text>
          <rect x="372" y="158" width="166" height="44" rx="10" fill="#f8fafc" stroke="#e2e8f0" />
          <text x="382" y="176" fontSize="11" fill="#0f172a">
            记好啦！已加入日程并设
          </text>
          <text x="382" y="192" fontSize="11" fill="#059669" fontWeight="700">
            ✓ 高数作业 · 周五截止 →
          </text>

          <rect x="366" y="220" width="220" height="96" rx="12" fill="#f8fafc" stroke="#cbd5e1" />
          <text x="476" y="242" textAnchor="middle" fontSize="11.5" fontWeight="700" fill="#475569">
            手机浏览器底部菜单
          </text>
          <rect x="382" y="254" width="188" height="46" rx="10" fill="#ffffff" stroke="#cbd5e1" />
          <text x="476" y="282" textAnchor="middle" fontSize="12.5" fontWeight="800" fill="#4f46e5">
            ➕ 添加到主屏幕（变桌面 App）
          </text>

          <SvgRedFocus x={86} y={94} w={156} h={156} num="1" labelText="① 扫左侧真二维码" labelAbove />
          <SvgRedFocus x={378} y={250} w={196} h={54} num="2" labelText="② 点添加到主屏幕" labelAbove />
        </SvgWindowShell>
      );
    }

    return (
      <SvgWindowShell title="🎉 方案 1 通关闭环图（0 元永久免费）">
        <rect x="28" y="66" width="176" height="236" rx="14" fill="#ecfdf5" stroke="#6ee7b7" strokeWidth="1.5" />
        <text x="116" y="102" textAnchor="middle" fontSize="24">
          🔔
        </text>
        <text x="116" y="130" textAnchor="middle" fontSize="14" fontWeight="800" fill="#065f46">
          1. 零成本收提醒
        </text>
        <text x="116" y="156" textAnchor="middle" fontSize="11.5" fill="#047857">
          早报 / 晚报
        </text>
        <text x="116" y="176" textAnchor="middle" fontSize="11.5" fill="#047857">
          课前 15 分钟叫人
        </text>
        <text x="116" y="196" textAnchor="middle" fontSize="11.5" fill="#047857">
          DDL 3/1/0 天预警
        </text>
        <rect x="48" y="232" width="136" height="34" rx="8" fill="#059669" />
        <text x="116" y="253" textAnchor="middle" fontSize="12" fontWeight="700" fill="#fff">
          ✓ {plan1Mode === "ntfy" ? "ntfy" : "QQ邮箱"} 0 元就绪
        </text>

        <rect x="232" y="66" width="176" height="236" rx="14" fill="#eef2ff" stroke="#a5b4fc" strokeWidth="1.5" />
        <text x="320" y="102" textAnchor="middle" fontSize="24">
          💬
        </text>
        <text x="320" y="130" textAnchor="middle" fontSize="14" fontWeight="800" fill="#312e81">
          2. 桌面直接聊
        </text>
        <text x="320" y="156" textAnchor="middle" fontSize="11.5" fill="#4338ca">
          手机桌面独立图标
        </text>
        <text x="320" y="176" textAnchor="middle" fontSize="11.5" fill="#4338ca">
          不限 5 秒随便问
        </text>
        <text x="320" y="196" textAnchor="middle" fontSize="11.5" fill="#4338ca">
          可点卡片跳转课表
        </text>
        <rect x="252" y="232" width="136" height="34" rx="8" fill="#4f46e5" />
        <text x="320" y="253" textAnchor="middle" fontSize="12" fontWeight="700" fill="#fff">
          ✓ 手机小 App 就绪
        </text>

        <rect x="436" y="66" width="176" height="236" rx="14" fill="#fffbeb" stroke="#fcd34d" strokeWidth="1.5" />
        <text x="524" y="102" textAnchor="middle" fontSize="24">
          ⚡
        </text>
        <text x="524" y="130" textAnchor="middle" fontSize="14" fontWeight="800" fill="#92400e">
          3. 群消息秒投喂
        </text>
        <text x="524" y="156" textAnchor="middle" fontSize="11.5" fill="#b45309">
          群里长按分享通知
        </text>
        <text x="524" y="176" textAnchor="middle" fontSize="11.5" fill="#b45309">
          自动提取报名截止
        </text>
        <text x="524" y="196" textAnchor="middle" fontSize="11.5" fill="#b45309">
          沉淀成 .md 知识库
        </text>
        <rect x="456" y="232" width="136" height="34" rx="8" fill="#d97706" />
        <text x="524" y="253" textAnchor="middle" fontSize="12" fontWeight="700" fill="#fff">
          ✓ 任意门待命
        </text>
      </SvgWindowShell>
    );
  }

  // ===================== 方案 2：4 步插图 =====================
  if (plan === "plan2") {
    if (stepIndex === 0) {
      return (
        <SvgWindowShell title={`${pName}开放平台 · 创建你的私人机器人`}>
          <rect x="20" y="52" width="160" height="282" rx="10" fill="#f8fafc" stroke="#e2e8f0" />
          <text x="36" y="80" fontSize="12.5" fontWeight="800" fill="#0f172a">
            {pName}后台导航
          </text>
          <rect x="30" y="96" width="140" height="32" rx="8" fill="#e0f2fe" />
          <text x="42" y="116" fontSize="12" fontWeight="700" fill="#0284c7">
            1. 我的应用列表
          </text>
          <text x="42" y="150" fontSize="12" fill="#475569">
            2. 添加应用能力
          </text>
          <text x="42" y="178" fontSize="12" fill="#64748b">
            3. 凭证与基础信息
          </text>
          <text x="42" y="206" fontSize="12" fill="#64748b">
            4. 事件与回调
          </text>

          <rect x="196" y="52" width="420" height="282" rx="10" fill="#ffffff" stroke="#e2e8f0" />
          <rect x="216" y="70" width="174" height="40" rx="10" fill="#0284c7" />
          <text x="303" y="95" textAnchor="middle" fontSize="13" fontWeight="800" fill="#fff">
            ＋ 创建企业自建应用
          </text>
          <text x="216" y="138" fontSize="13" fontWeight="800" fill="#0f172a">
            添加应用能力（选下面这个就行）：
          </text>

          <rect x="216" y="156" width="182" height="122" rx="12" fill="#f0f9ff" stroke="#7dd3fc" strokeWidth="1.5" />
          <text x="234" y="188" fontSize="22">
            🤖
          </text>
          <text x="266" y="186" fontSize="13.5" fontWeight="800" fill="#0369a1">
            机器人
          </text>
          <text x="234" y="212" fontSize="11.5" fill="#475569">
            允许在私聊/群里和你
          </text>
          <text x="234" y="228" fontSize="11.5" fill="#475569">
            对话发指令
          </text>
          <rect x="234" y="242" width="146" height="24" rx="6" fill="#0284c7" />
          <text x="307" y="258" textAnchor="middle" fontSize="11.5" fontWeight="700" fill="#fff">
            ＋ 开启机器人能力
          </text>

          <rect x="414" y="156" width="182" height="122" rx="12" fill="#f8fafc" stroke="#e2e8f0" opacity="0.45" />
          <text x="505" y="220" textAnchor="middle" fontSize="12" fill="#94a3b8">
            网页应用 / 小程序
          </text>
          <text x="505" y="238" textAnchor="middle" fontSize="11" fill="#94a3b8">
            （不用管）
          </text>

          <SvgRedFocus x={212} y={66} w={182} h={48} num="1" labelText="① 点这里建应用" />
          <SvgRedFocus x={212} y={152} w={190} h={130} num="2" labelText="② 打开机器人能力" />
        </SvgWindowShell>
      );
    }

    if (stepIndex === 1) {
      return (
        <SvgWindowShell title={`${pName}开放平台 · 凭证与基础信息`}>
          <rect x="24" y="54" width="592" height="276" rx="12" fill="#ffffff" stroke="#e2e8f0" />
          <text x="46" y="88" fontSize="14" fontWeight="800" fill="#0f172a">
            应用凭证（只拿这两样就够了）
          </text>

          <text x="46" y="122" fontSize="12" fontWeight="700" fill="#475569">
            {pIdLabel}：
          </text>
          <rect x="46" y="130" width="380" height="36" rx="8" fill="#f8fafc" stroke="#cbd5e1" />
          <text x="60" y="153" fontSize="12.5" fontFamily="monospace" fill="#0f172a">
            {platform === "feishu" ? "cli_a729c81f9b38d00d" : "dingv8k3m2p9x1q0z"}
          </text>
          <rect x="438" y="130" width="70" height="36" rx="8" fill="#0284c7" />
          <text x="473" y="152" textAnchor="middle" fontSize="12" fontWeight="700" fill="#fff">
            复制
          </text>

          <text x="46" y="196" fontSize="12" fontWeight="700" fill="#475569">
            {pSecLabel}：
          </text>
          <rect x="46" y="204" width="380" height="36" rx="8" fill="#f8fafc" stroke="#cbd5e1" />
          <text x="60" y="227" fontSize="12.5" fontFamily="monospace" fill="#0f172a">
            K9mP•••••••••••••••••••••
          </text>
          <rect x="438" y="204" width="70" height="36" rx="8" fill="#0284c7" />
          <text x="473" y="226" textAnchor="middle" fontSize="12" fontWeight="700" fill="#fff">
            复制
          </text>

          <rect x="46" y="264" width="540" height="44" rx="10" fill="#f8fafc" stroke="#e2e8f0" opacity="0.55" />
          <text x="60" y="290" fontSize="12" fill="#94a3b8">
            Encrypt Key / Verification Token / 重定向 URL ……（长连接模式统统不用填！）
          </text>

          <SvgRedFocus x={42} y={126} w={472} h={44} num="1" labelText="① 抄这个 ID" />
          <SvgRedFocus x={42} y={200} w={472} h={44} num="2" labelText="② 抄这个 Secret" />
        </SvgWindowShell>
      );
    }

    if (stepIndex === 2) {
      return (
        <SvgWindowShell title={`${pName}开放平台 · 接收方式选择`}>
          <rect x="24" y="54" width="592" height="276" rx="12" fill="#ffffff" stroke="#e2e8f0" />
          <text x="46" y="86" fontSize="14" fontWeight="800" fill="#0f172a">
            订阅方式（二选一，千万选对这个！）
          </text>

          <rect x="46" y="106" width="264" height="142" rx="12" fill="#ecfdf5" stroke="#10b981" strokeWidth="2" />
          <circle cx="70" cy="134" r="9" fill="#059669" />
          <circle cx="70" cy="134" r="4" fill="#ffffff" />
          <text x="88" y="139" fontSize="13.5" fontWeight="800" fill="#065f46">
            {platform === "feishu" ? "✅ 使用长连接接收事件" : "✅ 选择 Stream 模式"}
          </text>
          <text x="64" y="168" fontSize="11.5" fill="#047857">
            • 不需要公网 IP 和域名
          </text>
          <text x="64" y="188" fontSize="11.5" fill="#047857">
            • 不需要开 Cloudflare 隧道
          </text>
          <text x="64" y="208" fontSize="11.5" fill="#047857">
            • 电脑主动连出，断线重连
          </text>
          <rect x="64" y="218" width="110" height="20" rx="6" fill="#059669" />
          <text x="119" y="232" textAnchor="middle" fontSize="10.5" fontWeight="700" fill="#fff">
            新手就选它！
          </text>

          <rect x="330" y="106" width="264" height="142" rx="12" fill="#fff1f2" stroke="#fda4af" opacity="0.75" />
          <circle cx="354" cy="134" r="9" fill="#ffffff" stroke="#e11d48" strokeWidth="2" />
          <text x="372" y="139" fontSize="13.5" fontWeight="800" fill="#9f1239">
            ❌ 填写服务器请求网址
          </text>
          <text x="348" y="168" fontSize="11.5" fill="#be123c">
            需要填写 https:// 回调网址
          </text>
          <text x="348" y="188" fontSize="11.5" fill="#be123c">
            需要校验签名和解密密钥
          </text>
          <text x="348" y="214" fontSize="12" fontWeight="800" fill="#e11d48">
            🚫 别选这个麻烦鬼！
          </text>

          <rect x="46" y="266" width="380" height="46" rx="10" fill="#f8fafc" stroke="#cbd5e1" />
          <text x="62" y="294" fontSize="12" fill="#334155">
            {platform === "feishu" ? "添加「接收消息」事件与权限，再点右边 →" : "保存模式后点右上角发布版本 →"}
          </text>
          <rect x="444" y="266" width="150" height="46" rx="10" fill="#0284c7" />
          <text x="519" y="294" textAnchor="middle" fontSize="13" fontWeight="800" fill="#fff">
            创建版本并发布
          </text>

          <SvgRedFocus x={42} y={102} w={272} h={150} num="1" labelText="① 选长连接模式" />
          <SvgRedFocus x={440} y={262} w={158} h={54} num="2" labelText="② 别忘点发布" labelAbove />
        </SvgWindowShell>
      );
    }

    return (
      <SvgWindowShell title="ScholarPilot ↔ 手机双向对话打通">
        <rect x="26" y="64" width="232" height="252" rx="14" fill="#f8fafc" stroke="#cbd5e1" />
        <text x="142" y="96" textAnchor="middle" fontSize="13.5" fontWeight="800" fill="#0f172a">
          💻 D 盘 ScholarPilot
        </text>
        <rect
          x="46"
          y="114"
          width="192"
          height="44"
          rx="10"
          fill={wsRunning ? "#ecfdf5" : "#fef3c7"}
          stroke={wsRunning ? "#6ee7b7" : "#fcd34d"}
        />
        <circle cx="68" cy="136" r="6" fill={wsRunning ? "#10b981" : "#f59e0b"} />
        <text x="82" y="140" fontSize="12.5" fontWeight="800" fill={wsRunning ? "#065f46" : "#92400e"}>
          {wsRunning ? "长连接在线中 (已就绪)" : "点左侧按钮一键拨通"}
        </text>
        <text x="48" y="186" fontSize="11.5" fill="#475569">
          • 数据 100% 留本地 D 盘
        </text>
        <text x="48" y="206" fontSize="11.5" fill="#475569">
          • 下次开机自动连线
        </text>
        <text x="48" y="226" fontSize="11.5" fill="#475569">
          • 顺手开启早晚报主动推
        </text>

        <path d="M 268 178 L 368 178" stroke="#0284c7" strokeWidth="3.5" strokeDasharray="7 5" />
        <rect x="276" y="144" width="84" height="24" rx="8" fill="#0284c7" />
        <text x="318" y="160" textAnchor="middle" fontSize="11" fontWeight="700" fill="#fff">
          WSS 专线
        </text>

        <rect x="378" y="52" width="232" height="284" rx="24" fill="#1e293b" />
        <rect x="388" y="62" width="212" height="264" rx="18" fill="#f8fafc" />
        <rect x="398" y="74" width="192" height="32" rx="8" fill="#0284c7" />
        <text x="494" y="95" textAnchor="middle" fontSize="12" fontWeight="800" fill="#fff">
          {pName} · {botName}
        </text>

        <rect x="448" y="118" width="136" height="28" rx="10" fill="#0284c7" />
        <text x="516" y="136" textAnchor="middle" fontSize="11" fill="#fff">
          今天下午有什么课？
        </text>

        <rect x="398" y="156" width="176" height="72" rx="10" fill="#ffffff" stroke="#e2e8f0" />
        <text x="408" y="175" fontSize="11" fontWeight="700" fill="#0f172a">
          下午 14:00《操作系统》
        </text>
        <text x="408" y="192" fontSize="11" fill="#475569">
          地点：二教 305
        </text>
        <text x="408" y="212" fontSize="10.5" fill="#059669" fontWeight="700">
          ✓ 另外你还有 1 个作业明天截止
        </text>

        <rect x="398" y="242" width="176" height="62" rx="10" fill="#ecfdf5" stroke="#a7f3d0" />
        <text x="408" y="262" fontSize="11" fontWeight="800" fill="#065f46">
          ☀️ 每日早报也会发到这里
        </text>
        <text x="408" y="280" fontSize="10.5" fill="#047857">
          发完第一句消息自动记住你
        </text>
      </SvgWindowShell>
    );
  }

  // ===================== 方案 3：4 步插图 =====================
  if (stepIndex === 0) {
    return (
      <SvgWindowShell title="ScholarPilot · 一键申请外网门牌号">
        <rect x="28" y="64" width="236" height="252" rx="14" fill="#f8fafc" stroke="#cbd5e1" />
        <text x="146" y="96" textAnchor="middle" fontSize="13.5" fontWeight="800" fill="#0f172a">
          🏠 你电脑 D 盘
        </text>
        <rect
          x="48"
          y="114"
          width="196"
          height="44"
          rx="10"
          fill={tunnelActive ? "#ecfdf5" : "#fef3c7"}
          stroke={tunnelActive ? "#6ee7b7" : "#fcd34d"}
        />
        <text x="146" y="141" textAnchor="middle" fontSize="12.5" fontWeight="800" fill={tunnelActive ? "#065f46" : "#92400e"}>
          {tunnelActive ? "🟢 外网门牌号已生效" : "⚪ 点击左侧按钮一键开启"}
        </text>
        <text x="50" y="188" fontSize="11.5" fill="#475569">
          • 内置纯 Python 隧道
        </text>
        <text x="50" y="208" fontSize="11.5" fill="#475569">
          • 免装软件、免注册
        </text>
        <text x="50" y="228" fontSize="11.5" fill="#475569">
          • 自动附带访问密码锁
        </text>

        <path d="M 274 180 L 340 180" stroke="#7c3aed" strokeWidth="3" strokeDasharray="6 4" />
        <polygon points="338,173 352,180 338,187" fill="#7c3aed" />

        <rect x="358" y="64" width="252" height="252" rx="14" fill="#f5f3ff" stroke="#c4b5fd" />
        <text x="378" y="96" fontSize="13.5" fontWeight="800" fill="#5b21b6">
          📬 自动拼好的门牌与暗号
        </text>
        <text x="378" y="128" fontSize="11.5" fontWeight="700" fill="#6d28d9">
          接口网址 URL：
        </text>
        <rect x="378" y="136" width="212" height="46" rx="8" fill="#ffffff" stroke="#ddd6fe" />
        <text x="388" y="156" fontSize="10.5" fontFamily="monospace" fill="#0f172a">
          {mpCallbackUrl.slice(0, 28)}...
        </text>
        <text x="388" y="172" fontSize="10.5" fontFamily="monospace" fill="#0f172a">
          /api/bot/wechat-mp/callback
        </text>

        <text x="378" y="208" fontSize="11.5" fontWeight="700" fill="#6d28d9">
          自动生成的暗号 Token：
        </text>
        <rect x="378" y="216" width="212" height="34" rx="8" fill="#ffffff" stroke="#ddd6fe" />
        <text x="388" y="238" fontSize="12" fontFamily="monospace" fill="#0f172a">
          {mpToken || "sp_自动生成"}
        </text>
        <text x="378" y="276" fontSize="11" fill="#6d28d9">
          不用你费脑子编，直接复制就行
        </text>

        <SvgRedFocus x={44} y={110} w={204} h={52} num="1" labelText="① 点左侧开外网通道" />
      </SvgWindowShell>
    );
  }

  if (stepIndex === 1) {
    return (
      <SvgWindowShell title="mp.weixin.qq.com/debug/cgi-bin/sandbox?t=sandbox/login">
        <rect x="24" y="54" width="592" height="276" rx="12" fill="#ffffff" stroke="#e2e8f0" />
        <rect x="24" y="54" width="592" height="44" rx="12" fill="#07c160" />
        <rect x="24" y="80" width="592" height="18" fill="#07c160" />
        <text x="46" y="82" fontSize="14" fontWeight="800" fill="#fff">
          微信公众平台 · 接口测试帐号（个人微信扫码即得）
        </text>

        <text x="46" y="128" fontSize="13.5" fontWeight="800" fill="#0f172a">
          测试号信息（在网页最最顶部！）
        </text>
        <rect x="46" y="142" width="548" height="92" rx="10" fill="#f8fafc" stroke="#cbd5e1" />
        <text x="64" y="172" fontSize="13" fontWeight="700" fill="#475569">
          appID
        </text>
        <text x="172" y="172" fontSize="13" fontFamily="monospace" fill="#0f172a">
          wx8d4f29a10c5e7b32
        </text>
        <text x="64" y="208" fontSize="13" fontWeight="700" fill="#475569">
          appsecret
        </text>
        <text x="172" y="208" fontSize="13" fontFamily="monospace" fill="#0f172a">
          9c4b8e71a2d3f4098e6a112233445566
        </text>

        <rect x="46" y="252" width="548" height="60" rx="10" fill="#fffbeb" stroke="#fde68a" />
        <text x="64" y="276" fontSize="12" fontWeight="800" fill="#92400e">
          ✨ 填了这两行的两大超能力：
        </text>
        <text x="64" y="296" fontSize="11.5" fill="#78350f">
          1. 彻底告别“正在思考中”兜底，长篇回答 100% 推回微信  2. 解锁微信模板消息推早晚报！
        </text>

        <SvgRedFocus x={42} y={138} w={556} h={100} num="1" labelText="① 抄走这两行钥匙" />
      </SvgWindowShell>
    );
  }

  if (stepIndex === 2) {
    return (
      <SvgWindowShell title="测试号网页 · 接口配置信息填写">
        <rect x="24" y="54" width="592" height="276" rx="12" fill="#ffffff" stroke="#e2e8f0" />
        <text x="46" y="88" fontSize="14" fontWeight="800" fill="#0f172a">
          接口配置信息（只需填 2 个框）
        </text>

        <text x="46" y="128" fontSize="13" fontWeight="700" fill="#475569">
          URL
        </text>
        <rect x="130" y="106" width="440" height="36" rx="8" fill="#f8fafc" stroke="#cbd5e1" />
        <text x="142" y="129" fontSize="11" fontFamily="monospace" fill="#0f172a">
          {mpCallbackUrl.slice(0, 52)}
        </text>

        <text x="46" y="182" fontSize="13" fontWeight="700" fill="#475569">
          Token
        </text>
        <rect x="130" y="160" width="440" height="36" rx="8" fill="#f8fafc" stroke="#cbd5e1" />
        <text x="142" y="183" fontSize="12" fontFamily="monospace" fill="#0f172a">
          {mpToken}
        </text>

        <rect x="130" y="216" width="110" height="36" rx="8" fill="#07c160" />
        <text x="185" y="239" textAnchor="middle" fontSize="13" fontWeight="800" fill="#fff">
          提交
        </text>

        <rect x="260" y="216" width="188" height="36" rx="8" fill="#ecfdf5" stroke="#6ee7b7" />
        <text x="354" y="239" textAnchor="middle" fontSize="12.5" fontWeight="800" fill="#059669">
          ✓ 页面上方弹出：配置成功
        </text>

        <rect x="46" y="272" width="524" height="40" rx="10" fill="#fff1f2" stroke="#fecdd3" />
        <text x="64" y="297" fontSize="12" fontWeight="700" fill="#be123c">
          ⚠️ 顺序口诀：先点我左侧的「保存」，再去测试号点绿色的「提交」！
        </text>

        <SvgRedFocus x={126} y={102} w={448} h={98} num="1" labelText="① 贴入 URL 与 Token" labelAbove />
        <SvgRedFocus x={126} y={212} w={118} h={44} num="2" labelText="② 点提交变绿" />
      </SvgWindowShell>
    );
  }

  return (
    <SvgWindowShell title="🎉 微信测试号满血对话效果">
      <rect x="26" y="56" width="218" height="272" rx="14" fill="#f8fafc" stroke="#cbd5e1" />
      <text x="135" y="86" textAnchor="middle" fontSize="13" fontWeight="800" fill="#0f172a">
        测试号二维码
      </text>
      <rect x="70" y="102" width="130" height="130" rx="10" fill="#ffffff" stroke="#cbd5e1" />
      <rect x="86" y="118" width="24" height="24" fill="#0f172a" />
      <rect x="160" y="118" width="24" height="24" fill="#0f172a" />
      <rect x="86" y="192" width="24" height="24" fill="#0f172a" />
      <rect x="122" y="148" width="28" height="28" fill="#07c160" rx="6" />
      <rect x="124" y="188" width="54" height="24" fill="#0f172a" />
      <text x="135" y="258" textAnchor="middle" fontSize="11.5" fontWeight="700" fill="#059669">
        微信号列表直接可见
      </text>
      <text x="135" y="278" textAnchor="middle" fontSize="11" fill="#64748b">
        关注后发句「你好」即绑定
      </text>

      <rect x="272" y="52" width="336" height="284" rx="22" fill="#1e293b" />
      <rect x="282" y="62" width="316" height="264" rx="16" fill="#ededed" />
      <rect x="282" y="62" width="316" height="36" rx="16" fill="#f7f7f7" />
      <rect x="282" y="82" width="316" height="16" fill="#f7f7f7" />
      <text x="440" y="85" textAnchor="middle" fontSize="12.5" fontWeight="800" fill="#0f172a">
        微信 · {botName}（测试号）
      </text>

      <rect x="372" y="110" width="212" height="30" rx="8" fill="#95ec69" />
      <text x="478" y="129" textAnchor="middle" fontSize="11.5" fill="#0f172a">
        帮我总结一下明天的课和 DDL
      </text>

      <rect x="296" y="150" width="246" height="86" rx="8" fill="#ffffff" />
      <text x="308" y="170" fontSize="11" fontWeight="800" fill="#059669">
        ✓ 通过客服消息完整推送（不超时！）
      </text>
      <text x="308" y="188" fontSize="11" fill="#0f172a">
        明天共有 2 节课：08:00 高等数学、
      </text>
      <text x="308" y="204" fontSize="11" fill="#0f172a">
        14:00 计算机网络。另有「大物报告」
      </text>
      <text x="308" y="220" fontSize="11" fill="#e11d48" fontWeight="700">
        还剩 1 天截止，记得今晚收尾哦～
      </text>

      <rect x="296" y="246" width="246" height="64" rx="8" fill="#ffffff" stroke="#c4b5fd" />
      <text x="308" y="266" fontSize="11.5" fontWeight="800" fill="#6d28d9">
        ☀️ [模板/客服消息] 今日学习早报
      </text>
      <text x="308" y="284" fontSize="11" fill="#475569">
        待复习闪卡 · 今日课程 · DDL 倒计时
      </text>
      <text x="308" y="300" fontSize="10.5" fill="#7c3aed">
        已彻底打破 5 秒超时限制 →
      </text>

      <SvgRedFocus x={66} y={98} w={138} h={138} num="1" labelText="① 微信扫它关注" />
    </SvgWindowShell>
  );
}
