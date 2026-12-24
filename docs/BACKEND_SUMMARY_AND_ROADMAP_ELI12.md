# ScholarPilot 后端全貌体检与未来进化指南（12 岁都能秒懂版 🚀）

> **一句话总结**：ScholarPilot 的后端就像一座 **“住在你电脑 D 盘里的 24 小时智能学业秘密基地”** —— 不用租云服务器、不用装复杂的数据库或消息队列，靠一个轻量 Python 服务（`0.0.0.0:8765`）同时扛起了 **电脑浏览器 + 手机 PWA + 微信/飞书/钉钉分身 + 网页雷达 + 试卷工厂** 整整 6 大部门的运转！
>
> **最新状态（2026-12-13 已完成全套 P0~P3 工程化升级）**：下方第 1~10 条除「3 项暂缓小能力（已写入本地长期记忆 `agi-memory`）」外，其余全部已落地并通过 16 项自动化测试与线上真机重启验收 ✅。

---

## 一、先看家底：这座“秘密基地”现在有多大？

经过前 4 个阶段和万能学习画布的持续扩建，目前的后端家底非常扎实（以下数字均为逐文件核对后的真实体量）：

| 体检维度 | 真实家底 | 通俗翻译（ELI12） |
| :--- | :--- | :--- |
| **核心代码文件** | `backend/app/` 共 **43 个** Python 文件，合计约 **16,998 行** 代码 | 相当于 43 个分工明确的“功能小房间”，总代码量堪比一本厚实的实战百科全书 |
| **对外服务窗口** | **15 个**路由模块，共 **173 个** REST API 接口 | 基地外墙开了 173 个“办事窗口”，前端点一下按钮，对应窗口就立刻干活 |
| **本地记忆仓库** | **1 个**单文件 SQLite 数据库（`data/scholarpilot.db`），含 **26 张表** | 所有课表、DDL、闪卡、错题、聊天记录、考卷全放在 D 盘一个大账本里，零 MySQL/Redis |
| **配套实体文件** | `data/notes/`（Markdown 笔记）、`data/backups/`（快照）、`data/exports/`（Word 试卷） | 笔记、备份和打印卷都是开放标准文件，就算哪天不用本软件，文件依然归你 |
| **单端口全包架构** | FastAPI 同时托管 `/api/*` 接口与 `frontend/dist` 前端网页（`8765` 端口） | 开一个窗口就够了：电脑、同 Wi-Fi 手机、外网隧道全走同一道门，省心又省内存 |

### 🗺️ 基地内部是怎么协同工作的？（一张图看懂）

```mermaid
flowchart LR
    U["电脑浏览器 / 手机 PWA"] -->|"HTTPS 或局域网 8765"| GATE["门卫与安检 (main.py + auth.py)"]
    CHAT["微信 / 飞书 / 钉钉 / Webhook"] -->|"WSS 长连接或加密回调"| GATE

    GATE --> API["15 个业务办事窗口 (173 个接口)"]
    API --> CORE["核心大脑群 (AI 消化 / 搜全站 / 画布出卷 / 机器人)"]
    CORE --> LLM["大模型翻译官 (DeepSeek / Gemini / OpenAI 兼容)"]
    CORE --> DB[("D 盘大账本 scholarpilot.db + 26 张表")]
    CORE --> FILES["D 盘实体仓库 (notes / backups / exports)"]

    BG["30 秒后台巡逻员 (scheduler.py)"] -->|"到点自动发早晚报 / 课前提醒 / 周报 / 备份"| PUSH["全渠道大喇叭 (notifier.py 10+ 通道)"]
    BG -->|"到点巡检公告与行情"| RADAR["千里眼雷达 (httpx + Scrapling 透视)"]
    RADAR --> DB
```

---

## 二、已经干完了哪些大事？（6 大核心部门盘点）

### 1. 🏠 管家大厅 & 日常运转（阶段 1 基座）
- **文件担当**：`main.py`、`config.py`、`database.py`、`ai_analyzer.py`，以及 `dashboard.py`、`schedule.py`、`events.py`、`inbox.py`、`settings.py`。
- **干了什么**：
  - **课表与教学周**：支持单双周、起止周自动算“今天第几周”，还能直接粘教务文本或丢课表截图让 AI 一键批量导入。
  - **DDL 与日程倒计时**：把考试、竞赛、作业、政策手续分类管好，精确到分钟的日程也能临近提醒。
  - **消息暂存箱（Inbox）**：群里转发的乱七八糟通知、网页链接（URL 一键吞咽），或者外部系统通过 `POST /api/webhook/ingest` 隔空投喂的内容，AI 都会自动总结成“人话摘要 + 关键日期”，还能一键送进日程或转成笔记。
  - **模型配置中心**：内置 DeepSeek 官方（支持 `deepseek-flash` 识图）、Google Gemini 官方、以及各类 OpenAI 兼容中转站预设，支持 `fast` / `strong` / `vision` 按场景选将。

### 2. 📚 知识工厂 & 科学防遗忘（阶段 2 学习闭环）
- **文件担当**：`doc_parser.py`、`ai_study.py`、`fsrs_lite.py`，以及 `notes.py`、`spaces.py`、`flashcards.py`、`focus.py`、`scores.py`。
- **干了什么**：
  - **全能资料消化炉**：丢进 PDF（含纯扫描件自动转图识字）、Word（`.docx`）、PPT（`.pptx`）、TXT/MD/CSV 或板书截图，一次打包吐出 **Markdown 笔记 + 4~6 张记忆闪卡 + 3~5 道自测题 + 顺手提取的截止日期**。
  - **新旧文件找不同 & 翻书问答**：新版竞赛章程发下来，AI 帮你挑出改了哪几行；还能直接基于本地 `.md` 笔记做翻书问答（本地 RAG）。
  - **备考闯关空间 + 红绿知识地图**：按考试/比赛建空间，配备 AI 模拟评委答辩、**费曼教练 3 维体检**（用大白话给 AI 讲一遍知识点，AI 给你打分查漏）。
  - **FSRS 记忆闪卡 + 错题本 + 番茄热力图 + 成绩曲线**：4 档熟练度反馈自动算下次复习日，专治“刚背就忘”；搭配 84 天学习打卡热力图和成绩趋势分析。

### 3. 📡 千里眼雷达 & 全渠道主动喊人（阶段 3 自动化）
- **文件担当**：`radar_engine.py`、`scrapling_bridge.py`、`notifier.py`、`scheduler.py`，以及 `routers/radar.py`。
- **干了什么**：
  - **双引擎网页侦察**：平时用极速 `httpx`（快眼）抓静态网页；遇到需要 JS 渲染的动态网站，`auto` 模式自动召唤 D 盘的 **Scrapling 无头浏览器（透视眼）** 补抓。
  - **4 种盯梢模式**：支持盯网页公告列表、单页正文变动、RSS/Atom 订阅，甚至直接看 **A 股大盘/个股实时行情**；内置关键词黑白名单、哈希两级去重、AI 降噪和“一句话 AI 智能寻源”。
  - **10+ 渠道大喇叭 + 30 秒后台巡逻员**：`scheduler.py` 每 30 秒转一圈，负责课前提醒、精准时刻日程提醒、DDL 阶梯预警（提前 3 天/1 天/当天）、每日早晚报、每周日学业体检、每周自动本地快照和到期雷达巡检。支持企业微信、企微/钉钉/飞书机器人、PushPlus、Server酱、ntfy、Bark、自定义 Webhook、Windows 桌面弹窗，带 **跨午夜勿扰时段** 和 `dedup_key` **防重复发刷屏机制**。

### 4. 🤖 全能 AI 双向分身 & 免穿透随行（阶段 3 互联）
- **文件担当**：`bot_brain.py`、`stream_bots.py`、`wecom_crypto.py`、`tunnel.py`、`hostc_tunnel.py`、`auth.py`、`qr_svg.py`，以及 `routers/bot.py`（30 个接口）、`routers/remote.py`。
- **干了什么**：
  - **活在全站里的 AI 分身**：不管你在网页聊天框还是微信/飞书/钉钉里跟它说话，它都会实时偷看你今天的课表、近期 DDL、到期闪卡、红灯知识点、错题和最近成绩再开口，还能直接帮你执行 **13 种本地动作**（记日程、存暂存箱、写笔记、查股价、查课表、加雷达、AI 寻源、搜笔记、查错题、抽背闪卡、收错题、生成 Word 模拟卷、调用外部 API 技能）。
  - **零配置免穿透连接**：`stream_bots.py` 用纯 Python 手搓了 **飞书 PBBP2 Protobuf 二进制帧** 和 **钉钉 WSS 长连接**，不用买服务器也不用开内网穿透；企业微信和公众号回调也完整支持 AES-256-CBC 加解密与 5 秒超时异步客服消息分段回传。
  - **外网随行 + 门卫密码锁**：支持 Cloudflare Tunnel 和纯 Python 实现的 `hostc v6` 零配置公网隧道；`auth.py` 会严格识别 `cf-connecting-ip` / `x-forwarded-for` 代理头（防止把隧道流量误当成本机免密访问），口令用 12 万次 PBKDF2-SHA256 哈希，Cookie 用 HMAC-SHA256 签名并支持改密码全设备踢下线，还有 5 分钟 5 次防爆破限流。

### 5. 🧠 全站超级大脑 & 体检教练 & 乐高技能 & 保险箱（阶段 4）
- **文件担当**：`search_engine.py`、`study_coach.py`、`skill_runner.py`、`routers/phase4.py`。
- **干了什么**：
  - **`Ctrl+K` 全站聪明搜索**：专门写了中文双字滑窗 + 英文单词切分器，一次搜穿 **笔记、错题本、闪卡、暂存箱、雷达、大事日程、日程表** 7 大模块。
  - **每周 AI 学业体检 & 考前急救箱**：每周日生成 ELI12 体检周报（3 句夸夸 + 2 个警报 + 下周最该干的 3 件事，没配 Key 也有本地规则兜底）；平时一忘卡或添错题，对应学科的知识地图就会**自动变红预警**；考前一键打包最危急的闪卡、未懂错题和红灯点。
  - **乐高 API 技能插槽**：不用写代码就能给 AI 装外挂工具，内置免 Key 实时天气（Open-Meteo）、维基百科词条和自定义 Webhook 模板，支持在线试运行。
  - **数据保险箱 2.0**：利用 SQLite 原生 `.backup()` 在 D 盘 `data/backups/` 生成一致性热快照（滚动最多留 5 份）；一键还原 ZIP 时先做 `PRAGMA integrity_check` 体检、自动拍一份 `pre_restore_` 防呆后悔快照、并严防路径穿越；还能一键导出 UTF-8 BOM 的闪卡 CSV（Excel/Anki 通用）。

### 6. 🎨 万能动态学习画布 2.0 & Word 制卷工厂（近期核心大件）
- **文件担当**：`studio_engine.py`（全站最大引擎，2,574 行）、`routers/studio.py`（32 个接口）、`exam_docx.py`、`llm_client.py`（Token 账本）。
- **干了什么**：
  - **10 种万能题目积木**：用 `choice`（单选）、`multi_choice`（多选）、`judge`（判断）、`blank`（填空）、`listening`（听力）、`reading`（阅读）、`cloze`（选词填空）、`code`（代码）、`essay`（写作/大题）、`flashcard`（翻卡）拼出任意科目的学习工具，不写死任何具体考试页面。
  - **多种建卷魔法 + 省 Token 懒加载**：支持自然语言一句话拆解、模板库、AI 蓝图规划、样卷结构分析、真题导入；100 道长试卷按每批 10 题按需生成，平时刷题 0 Token 消耗。
  - **真·模考交卷 & 手写拍照批改**：客观题 0 Token 秒批，主观题/手写答题纸拍照由 AI 按步骤给分；支持 710 分制或 100 分制折算、错题一键收进错题本，还能自由导出/导入整套试卷包。
  - **无电子版教材目录树 + 专业 Word 试卷打印**：报书名/传考纲/拍目录照片都能建树，圈定章节直接出卷；`exam_docx.py` 能导出排版整齐的 A4 考卷版、答案速查表版和合订版 `.docx` 到 D 盘 `data/exports/`；`llm_usage_logs` 实时记账，花了多少 Token 明明白白。

---

## 三、深度体检报告：还有哪些暗坑和改进方向？（共 10 条，按性价比排序）

站在高一级工程审视的角度翻完整个 `backend/app/` 代码，我帮你抓出了 **10 个实打实存在、非常值得升级的方向**（每一条都对应到了具体文件与代码现状）：

### 🔥 P0：稳定性与暗坑排雷（强烈建议优先修）

#### 1. 拆掉“数据库锁 + 边联网边占坑”的定时炸弹
- **现状隐患**：
  1. `database.py` 里的 `get_conn()` 目前没有开启 `PRAGMA journal_mode = WAL` 和 `PRAGMA busy_timeout = 5000`。
  2. 全后端共有 **15 个文件**（包括 `bot_brain.py`、`radar_engine.py`、`studio.py`、`inbox.py`、`notes.py` 等）存在 `with db_session() as conn:` 事务还没结束、里面就去 `await call_llm(...)` 等网络返回（一等就是 10~60 秒）的写法！
  3. 更险的是：`llm_client.py` 里的 `_record_usage()` 会在网络请求返回后**再开第二个 `db_session()`** 往 `llm_usage_logs` 写账单——如果外层刚好也在同一个事务里拿着写锁，就可能直接撞上 `database is locked`，而 `_record_usage()` 里的 `except Exception: pass` 会把账单静默丢掉！
- **ELI12 比喻**：就像一个人占着唯一一个记账本不放手（开着事务），跑去外面打电话聊 30 秒天（`await` 大模型）；这时候另一个记录员想记一笔 Token 账单，等半天发现本子被锁死了，只好默默撕掉小票。
- **怎么改**：
  - 在 `database.py` 初始化时开启 `PRAGMA journal_mode = WAL` 和 `PRAGMA busy_timeout = 5000`，让读写互不打架；
  - 养成“**先读完放手 → 再 `await` 调大模型/抓网页 → 拿到结果后再开短事务写库**”的习惯，事务里面绝不 `await` 网络请求。

#### 2. 补齐自动化测试（目前是 0 个测试文件）
- **现状隐患**：接近 1.7 万行代码、173 个接口、26 张表，目前 `backend/` 下**没有任何测试文件**。现在靠人肉点页面验收，以后只要一改 `studio_engine.py` 或 `database.py`，很容易改好东边漏掉西边。
- **怎么改**：加上 `pytest` + FastAPI `TestClient`，先给最核心、最怕算错的模块写几十条快跑测试（用假数据模拟 LLM 回复）：
  - `auth.py`（代理头防绕过、密码限流、Cookie 过期与轮换）；
  - `fsrs_lite.py` 与 `utils.py`（单双周、跨午夜勿扰）；
  - `studio_engine.py`（自然语言组卷拆解、客观题判分、710 分折算）；
  - `phase4.py`（ZIP 备份/损坏包拦截/防目录穿越还原）。

#### 3. 装上统一的“黑匣子”日志系统（告别静默吞错）
- **现状隐患**：全局扫描下来，所有模块里 `import logging` 的次数是 **0**，而 `except Exception` 出现了 **70 处**。很多后台任务（比如后台巡检、`start.ps1` 后台静默启动、Token 记账失败）一旦出错要么看不见，要么只打在标准输出里不好追溯。
- **怎么改**：新建一个轻量 `app/logger.py`，把重要事件和报错按天轮转写进 `D:\MovedWorkspace\ScholarPilot\data\app.log`（比如最多留 5MB × 3 份），把关键 `except Exception: pass` 换成 `logger.warning(..., exc_info=True)`，出问题一眼就能破案。

#### 4. 补全依赖清单 & 解绑本机硬编码路径
- **现状隐患**：
  - `tunnel.py` 用了 `psutil`，`hostc_tunnel.py` 和 `stream_bots.py` 用了 `websockets`，但 `backend/requirements.txt` 里漏写了这两个库（换一台电脑装环境会直接报错）。
  - `config.py` 第 28 行写死了 `SCRAPLING_PYTHON_PATH = Path(r"D:\AntigravityTools\scrapling-venv\Scripts\python.exe")`，换个盘或换台电脑就找不到透视引擎。
- **怎么改**：把 `psutil`、`websockets` 补进 `requirements.txt`；给 `SCRAPLING_PYTHON_PATH` 增加环境变量和设置页可配置入口。

---

### 🛡️ P1：安全与隐私再上一把锁

#### 5. 4 处安全细节收紧（外网开放时尤其重要）
- **CORS 门禁太松**：`main.py` 目前写了 `allow_origins=["*"]` 且 `allow_credentials=True`（任何第三方网页都能尝试带 Cookie 跨站请求你的本地接口）。建议改为只放行本机、局域网网段和当前开启的隧道域名。
- **敏感密钥明文裸奔**：`llm_profiles.api_key`、企业微信 `corp_secret`、飞书/钉钉 Secret 目前明文存在 SQLite 里，**导出备份 ZIP 时也会原封不动打进去**。建议给备份增加“脱敏导出（不带 API Key）”选项，或者用 Windows 本机密钥 / Fernet 给敏感字段加密落库。
- **防 SSRF（别被网页请求拐进自家内网）**：`skill_runner.py`（自定义 API 技能）、`radar_engine.py`（雷达）和暂存箱 URL 吞咽只校验了 `http://` / `https://`，万一传入 `http://127.0.0.1:8765/...` 或局域网地址，就会变成自己打自己。建议加一层内网 IP 黑名单拦截（`127.x`、`10.x`、`192.168.x`、`169.254.x`、`::1`）。
- **防爆破字典内存封顶**：`auth.py` 的 `LoginRateLimiter` 如果被外网脚本用几万个随机假 IP 扫，内存里的字典会一直涨。加一个最大条目数上限（如 2,000 条自动淘汰最老记录）就彻底稳了。

---

### ✨ P2：体验从“能用”升级到“丝般顺滑”

#### 6. 大模型呼叫升级：打字机流式输出 + 自动重试 + 备胎接力
- **现状痛点**：现在 `llm_client.py` 是一口气等 60 秒拿全量回复，遇到长资料消化、AI 聊天或出题时用户只能干等转圈；碰到限流 `429` 或瞬时抖动也会直接报错。
- **怎么改**：
  - 聊天和长文生成支持 **SSE 流式输出**（打字机效果），等待焦虑直接降为零；
  - 对 `429 / 502 / 503 / 超时` 增加 1~2 次短暂退避重试；
  - 主模型（如 Gemini）突然抽风或欠费时，允许配置“自动无缝切到第二备用模型（如 DeepSeek）”。

#### 7. 全站搜索升级：换上 SQLite 原生 FTS5“涡轮增压”引擎
- **现状痛点**：`search_engine.py` 目前每次搜 `Ctrl+K`，都要把最近 200 条笔记、200 条错题、300 张闪卡全拉进内存，甚至现场去硬盘打开最多 200 个 `.md` 文件逐一算分——笔记超过 200 篇不仅**搜不到老笔记**，人一多还会越搜越卡。
- **怎么改**：SQLite 自带 **FTS5 全文索引虚拟表**（同样零额外依赖！），配合内置双字切片分词，存几万篇笔记也能 **5 毫秒内搜遍全历史**，还能直接高亮命中片段！未来想更聪明，还可以再加个轻量本地语义匹配（比如“微积分极限”也能搜出“洛必达法则”）。

#### 8. 聊天分身升级“多步思考” + 调度器“断电补漏”
- **聊天多步接力（轻量 ReAct）**：现在 `bot_brain.py` 是一次性规划动作，查完笔记没法“再看一眼查到的正文接着给用户总结/出题”。加一个最多 2~3 步的小循环，分身就会聪明非常多。
- **错过时间窗自动补课**：`scheduler.py` 目前早晚报和周报只有 **20 分钟窗口**（比如早报设 `07:50`，如果电脑 `08:30` 才开机，今天早报就彻底没了）。可以加个“开机补发开关”：当天还没发过且已经过了点，唤醒后顺手补发一份（课前提醒除外，过期课程不补）。

---

### 🧩 P3：代码瘦身与长期生态（未来想开源/分享时再做）

#### 9. 给“巨无霸”文件拆拆包，以后更好改
- **现状**：`studio_engine.py` 已经长到 **2,574 行（141 KB）**，`routers/bot.py` 也有 **1,245 行（61 KB）**，以后再往画布里塞新功能，翻代码会很累。
- **怎么改**：在不改变对外接口的前提下，把 `studio_engine.py` 拆成 `app/studio/` 小文件夹（`atoms.py` 题型原子、`compiler.py` 建卷器、`grader.py` 批改器、`syllabus.py` 教材树、`presets.py` 模板库）；把 `routers/bot.py` 按渠道拆成网页聊天、企业微信、公众号测试号、长连接管理几个子文件。

#### 10. 版本化数据库升级 & 生态小甜点
- **正规版本号迁移**：现在 `database.py` 靠 `PRAGMA table_info` 零散打补丁。以后加个 `schema_version` 小表，每次升级按版本号走迁移脚本，老用户还原旧备份也绝对不会漏列。
- **锦上添花的小能力**：
  - 课表和 DDL 一键导出标准 `.ics` 日历文件，直接塞进手机系统日历/苹果日历；
  - 给 `start.ps1` 套一个极简 Windows 托盘图标（右键看状态、一键打开浏览器、一键停止，不用看黑框）；
  - 等准备公开分享给同学们用时，再按你已经写好的 [`docs/FUTURE_CLOUD_RELAY_PLAN.md`](FUTURE_CLOUD_RELAY_PLAN.md) 启动「方案 4：10 秒扫码连微信的极简云端无状态中继」。

---

## 四、升级落地清单与暂缓备忘 💡

- **已落地完成（✅ 全部实测通过）**：
  - ✅ **P0 稳定性基座**：`PRAGMA journal_mode = WAL` + `busy_timeout = 15000`、全后端异步请求与 SQLite 写锁解耦、`data/app.log` 自动轮转黑匣子日志（`logger.py`）、`requirements.txt` 补齐 `psutil` / `websockets`、`SCRAPLING_PYTHON_PATH` 支持设置/环境变量覆盖、16 项 `unittest` 自动化测试（`backend/tests/`）。
  - ✅ **P1 安全与隐私加固**：`security.py` 防 SSRF 内网拦截（雷达/投喂/乐高技能）、本地密钥 `data/.secret.key` 对 API Key 与平台密钥透明加密（向后兼容历史明文）、`/api/backup/export?sanitize=1` 与快照支持脱敏导出、收紧 `CORS` 可信来源正则、`LoginRateLimiter` IP 追踪上限封顶、`restore` 拦截损坏库返回规范 400。
  - ✅ **P2 体验跃迁**：`search_engine.py` 升级 SQLite 原生 `FTS5` 全历史秒搜（带 `/api/search/rebuild` 与增量同步）、`llm_client.py` 支持指数退避重试 + 主备模型自动接力 + SSE 流式输出、`bot_brain.py` 支持 2 步轻量 ReAct 先查后答与 `/api/bot/chat/stream` 流式接口、`scheduler.py` 支持错过早晚报/周报窗口后开机自动补发。
  - ✅ **P3 结构瘦身**：`studio_engine.py` 拆分为 `app/studio/` 5 个子模块（保留原门面兼容）、`routers/bot.py` 拆分为 `app/routers/bot_routes/`（保留全部路由）、引入 `schema_migrations` 版本号迁移表。
- **已写入长期记忆、暂缓开发（⏸️ 等后续需要时再开启）**：
  - ⏸️ 课表/DDL 导出 `.ics` 日历文件
  - ⏸️ `start.ps1` 极简 Windows 托盘图标
  - ⏸️ 方案 4：[`docs/FUTURE_CLOUD_RELAY_PLAN.md`](FUTURE_CLOUD_RELAY_PLAN.md)（10 秒扫码连微信的极简云端无状态中继）
