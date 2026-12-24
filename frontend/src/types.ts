/**
 * ScholarPilot 前端全局 TypeScript 类型定义
 * 与后端 FastAPI 返回的 JSON 结构一一对应，保证编译期类型安全。
 */

export type TabKey =
  | "dashboard"
  | "inbox"
  | "schedule"
  | "events"
  | "radar"
  | "bot"
  | "notes"
  | "studio"
  | "spaces"
  | "flashcards"
  | "focus"
  | "scores"
  | "settings";

export type SourceType =
  | "manual"
  | "competition"
  | "policy"
  | "wechat"
  | "dingtalk"
  | "study"
  | "radar"
  | "bot"
  | "url";
export type EventCategory = "competition" | "exam" | "policy" | "homework" | "personal";
export type EventPriority = "high" | "medium" | "low";
export type LLMProvider = "deepseek" | "gemini" | "openai_compatible";
export type LLMRole = "fast" | "strong" | "both";
export type WeekType = "all" | "odd" | "even";

export interface Course {
  id: number;
  name: string;
  teacher: string;
  location: string;
  day_of_week: number; // 1=周一 ... 7=周日
  start_time: string;  // HH:MM
  end_time: string;    // HH:MM
  period_label: string;
  start_week: number;
  end_week: number;
  week_type: WeekType;
  color: string;
  note: string;
  created_at?: string;
  active_in_week?: boolean;
  time_status?: "upcoming" | "ongoing" | "finished";
}

export interface EventItem {
  id: number;
  title: string;
  category: EventCategory;
  event_date: string;
  // 后端拆解后的日期与时分字段，供日程表按天与按时间轴融合展示
  event_day?: string;
  event_time?: string;
  day_of_week?: number | null;
  priority: EventPriority;
  description: string;
  status: "todo" | "done";
  source_inbox_id?: number | null;
  days_left: number;
  urgency: "overdue" | "urgent" | "soon" | "normal" | "done";
  created_at: string;
  updated_at: string;
}

export interface ExtractedEventDraft {
  title: string;
  event_date: string;
  category: EventCategory;
  priority: EventPriority;
  description: string;
}

export interface InboxItem {
  id: number;
  title: string;
  raw_content: string;
  source_type: SourceType;
  ai_status: "pending" | "done" | "failed";
  ai_summary: string;
  ai_category: string;
  ai_key_points: string[];
  ai_extracted_events: ExtractedEventDraft[];
  tags: string[];
  promoted_to_note_path: string;
  is_archived: boolean;
  created_at: string;
  updated_at: string;
}

export interface LLMProfile {
  id: number;
  name: string;
  provider: LLMProvider;
  base_url: string;
  masked_key: string;
  has_key: boolean;
  model_name: string;
  role: LLMRole;
  supports_vision: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProviderPreset {
  provider: LLMProvider;
  name: string;
  base_url: string;
  models: string[];
  default_model: string;
  supports_vision: boolean;
  description: string;
  key_help_url: string;
}

export interface AppSettings {
  semester_start_date: string;
  reminder_minutes_before: number;
  app_title: string;
}

export interface SettingsResponse {
  app_settings: AppSettings;
  llm_profiles: LLMProfile[];
  provider_presets: Record<string, ProviderPreset>;
  lan_urls: string[];
  storage_info: {
    data_dir: string;
    notes_dir: string;
  };
}

export interface DashboardData {
  today_date: string;
  weekday_num: number;
  weekday_cn: string;
  current_week: number;
  semester_start_date: string;
  reminder_minutes_before: number;
  app_title: string;
  today_courses: Course[];
  // 今日日程事件列表，与今日课程共同构成首页“今日日程”
  today_events?: EventItem[];
  upcoming_events: EventItem[];
  recent_inbox: InboxItem[];
  stats: {
    today_courses_count: number;
    today_events_count?: number;
    total_courses_count: number;
    todo_events_count: number;
    urgent_events_count: number;
    active_inbox_count: number;
    notes_count: number;
    due_cards_count?: number;
    streak_days?: number;
    spaces_count?: number;
    scores_count?: number;
    radar_sources_count?: number;
    unread_radar_count?: number;
    push_channels_count?: number;
  };
  llm_ready: boolean;
  active_models: Array<{
    name: string;
    provider: string;
    model_name: string;
    supports_vision: boolean;
  }>;
}

// ===== 阶段 2 新增类型定义 =====

export interface NoteItem {
  id: number;
  title: string;
  file_path: string;
  domain_mode: string;
  tags: string[];
  summary: string;
  subject: string;
  space_id?: number | null;
  content?: string;
  raw_markdown?: string;
  created_at: string;
  updated_at: string;
}

export interface QuizQuestion {
  question: string;
  options: string[];
  answer: string;
  explanation: string;
}

export interface DigestResult {
  ok: boolean;
  note: {
    id: number;
    title: string;
    subject: string;
    summary: string;
    file_path: string;
    tags: string[];
    content: string;
  };
  flashcards: Array<{ id: number; front: string; back: string; tip: string }>;
  quiz: QuizQuestion[];
  extracted_events: ExtractedEventDraft[];
}

export interface DiffChange {
  title: string;
  importance: "high" | "medium" | "low";
  old_detail: string;
  new_detail: string;
}

export interface SpaceTask {
  id: number;
  space_id: number;
  title: string;
  tag: string;
  is_done: boolean;
  created_at: string;
}

export interface LearningSpace {
  id: number;
  name: string;
  mode_type: "competition" | "exam" | "coding" | "general";
  target_date: string;
  current_stage: number;
  stages: string[];
  description: string;
  tasks: SpaceTask[];
  days_left: number | null;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeNode {
  id: number;
  space_id?: number | null;
  subject: string;
  name: string;
  mastery: number;
  level: "strong" | "medium" | "weak";
  linked_note_ids: number[];
  related_node_ids: number[];
  updated_at: string;
}

export interface Flashcard {
  id: number;
  note_id?: number | null;
  // 关联的来源错题 ID（用于防止同一错题重复转成闪卡）
  wrong_question_id?: number | null;
  subject: string;
  front: string;
  back: string;
  tip: string;
  stability: number;
  difficulty: number;
  reps: number;
  lapses: number;
  due_date: string;
  last_reviewed_at: string;
  created_at: string;
}

export interface WrongQuestion {
  id: number;
  subject: string;
  question: string;
  options: string[];
  correct_answer: string;
  user_answer: string;
  explanation: string;
  status: "todo" | "done";
  // 标记该错题当前在闪卡库中是否已存在对应闪卡
  has_flashcard?: boolean;
  created_at: string;
}

export interface StudyPlanBlock {
  time_range: string;
  title: string;
  subject: string;
  tag: string;
  minutes: number;
}

export interface FocusStats {
  heatmap: Array<{
    date: string;
    level: number;
    focus_minutes: number;
    cards_reviewed: number;
    quizzes_done: number;
  }>;
  week_focus_minutes: number;
  streak_days: number;
  strong_nodes_count: number;
  subject_distribution: Array<{ subject: string; minutes: number; percent: number }>;
  recent_sessions: Array<{
    id: number;
    task_title: string;
    subject: string;
    duration_minutes: number;
    session_date: string;
  }>;
}

export interface ExamSubject {
  id: number;
  name: string;
  color: string;
  created_at: string;
}

export interface ExamScore {
  id: number;
  subject_name: string;
  exam_name: string;
  raw_score: number;
  full_score: number;
  percent_score: number;
  exam_date: string;
  note: string;
  created_at: string;
}

export interface ScoresOverview {
  subjects: ExamSubject[];
  scores: ExamScore[];
  score_goal: number;
  stats: {
    count: number;
    avg_score: number | null;
    max_score: number | null;
    latest_delta: number | null;
  };
}

// ===== 外网随行与个人访问密码锁类型 =====

export interface AuthStatusResponse {
  auth_enabled: boolean;
  auth_required: boolean;
  authenticated: boolean;
  is_local: boolean;
  app_title: string;
}

export interface TunnelRuntimeStatus {
  status: "stopped" | "starting" | "running" | "error";
  mode: "quick" | "named";
  // 实际承载连接的通道提供方：hostc（内置秒连）或 cloudflared
  provider?: string;
  public_url: string;
  last_error: string;
  started_at: string;
  cloudflared_available: boolean;
  cloudflared_path: string;
  recent_logs: string[];
}

export interface RemoteStatusResponse {
  auth_enabled: boolean;
  has_password: boolean;
  is_local: boolean;
  tunnel_mode: "quick" | "named";
  has_tunnel_token: boolean;
  masked_tunnel_token: string;
  custom_url: string;
  auto_start: boolean;
  tunnel: TunnelRuntimeStatus;
  qr_svg: string;
  lan_urls: string[];
}

// ===== 阶段 3：情报雷达 + 解零机器人 + 全渠道主动推送类型定义 =====

export type RadarMonitorType = "list" | "page" | "rss" | "stock";
export type RadarFetchEngine = "auto" | "fast" | "browser";
export type RadarScheduleType = "interval" | "daily_times";

export interface RadarPreset {
  key: string;
  name: string;
  url: string;
  monitor_type: RadarMonitorType;
  fetch_engine: RadarFetchEngine;
  interval_minutes: number;
  keywords_include: string;
  keywords_exclude: string;
  stock_alert_pct?: number;
  description: string;
}

export interface RadarSource {
  id: number;
  name: string;
  url: string;
  monitor_type: RadarMonitorType;
  fetch_engine: RadarFetchEngine;
  css_selector: string;
  keywords_include: string;
  keywords_exclude: string;
  schedule_type: RadarScheduleType;
  interval_minutes: number;
  daily_times: string[];
  stock_alert_pct: number;
  auto_to_inbox: boolean;
  auto_push: boolean;
  use_ai_filter: boolean;
  is_enabled: boolean;
  last_checked_at: string;
  next_check_at: string;
  last_status: "idle" | "ok" | "error";
  last_error: string;
  last_item_count: number;
  consecutive_failures: number;
  unread_count?: number;
  created_at: string;
  updated_at: string;
}

export interface RadarItem {
  id: number;
  source_id: number;
  source_name: string;
  source_type: RadarMonitorType;
  item_key: string;
  title: string;
  item_url: string;
  summary: string;
  ai_relevance: number;
  raw_snippet: string;
  published_at: string;
  pushed: boolean;
  inbox_item_id?: number | null;
  is_read: boolean;
  created_at: string;
}

export interface RadarDiscoverSuggestion {
  name: string;
  url: string;
  monitor_type: RadarMonitorType;
  fetch_engine: RadarFetchEngine;
  interval_minutes: number;
  stock_alert_pct?: number;
  keywords_include: string;
  reason: string;
}

export interface BotActionResult {
  type: string;
  status: "ok" | "error";
  summary: string;
  target_tab: TabKey;
  record_id?: number | null;
}

export interface BotMessage {
  id: number;
  session_id: string;
  channel: string;
  role: "user" | "assistant";
  content: string;
  actions: BotActionResult[];
  created_at: string;
}

export interface StreamRuntimeStatus {
  platform: "feishu" | "dingtalk";
  status: "stopped" | "connecting" | "running" | "error";
  last_error: string;
  connected_at: string;
  last_message_at: string;
}

export interface BotConfig {
  bot_name: string;
  bot_avatar: string;
  bot_persona: string;
  bot_webhook_token: string;
  ingest_webhook_token: string;
  pushplus: {
    configured: boolean;
    channel_id: number | null;
    masked_token: string;
    is_enabled: boolean;
    last_test_ok: boolean;
    confirmed_at?: string;
  };
  email_push: {
    configured: boolean;
    channel_id: number | null;
    email: string;
    masked_auth_code: string;
    smtp_host: string;
    is_enabled: boolean;
    last_test_ok: boolean;
    confirmed_at?: string;
  };
  ntfy_push: {
    configured: boolean;
    channel_id: number | null;
    topic: string;
    server_url: string;
    is_enabled: boolean;
    last_test_ok: boolean;
    confirmed_at?: string;
  };
  feishu: {
    app_id: string;
    has_app_secret: boolean;
    masked_app_secret: string;
    enabled: boolean;
    last_chat_id: string;
    ready: boolean;
    runtime: StreamRuntimeStatus;
  };
  dingtalk: {
    client_id: string;
    has_client_secret: boolean;
    masked_client_secret: string;
    enabled: boolean;
    last_staff_id: string;
    ready: boolean;
    runtime: StreamRuntimeStatus;
  };
  wecom: {
    corp_id: string;
    agent_id: string;
    has_corp_secret: boolean;
    masked_corp_secret: string;
    token: string;
    has_aes_key: boolean;
    masked_aes_key: string;
    api_base: string;
    default_touser: string;
    ready: boolean;
  };
  wechat_mp: {
    token: string;
    app_id: string;
    has_app_secret: boolean;
    masked_app_secret: string;
    template_id: string;
    last_openid: string;
    async_ready: boolean;
  };
  endpoints: {
    base_url: string;
    lan_urls: string[];
    bot_chat_lan_url: string;
    bot_chat_public_url: string;
    tunnel_active: boolean;
    wecom_callback_url: string;
    wechat_mp_callback_url: string;
    bot_webhook_url: string;
    ingest_webhook_url: string;
  };
}

export type PushChannelType =
  | "email_smtp"
  | "wecom_app"
  | "wechat_mp_app"
  | "feishu_app"
  | "dingtalk_app"
  | "wecom_webhook"
  | "dingtalk"
  | "feishu"
  | "pushplus"
  | "serverchan"
  | "ntfy"
  | "bark"
  | "custom_webhook"
  | "windows_toast";

export interface PushChannel {
  id: number;
  name: string;
  channel_type: PushChannelType;
  config: Record<string, string>;
  scenes: string[];
  is_enabled: boolean;
  last_tested_at: string;
  last_test_ok: boolean;
    confirmed_at?: string;
  last_error: string;
  created_at: string;
  updated_at: string;
}

export interface NotificationLog {
  id: number;
  dedup_key: string;
  scene: string;
  channel_id?: number | null;
  channel_name: string;
  title: string;
  content: string;
  status: "sent" | "failed" | "skipped_dnd";
  error_msg: string;
  created_at: string;
}

export interface NotificationOverview {
  channels: PushChannel[];
  logs: NotificationLog[];
  rules: {
    dnd_enabled: boolean;
    dnd_start: string;
    dnd_end: string;
    course_push_enabled: boolean;
    ddl_alert_days: string;
    digest_morning_enabled: boolean;
    digest_morning_time: string;
    digest_evening_enabled: boolean;
    digest_evening_time: string;
  };
  scheduler: {
    running: boolean;
    tick_count: number;
    last_tick_at: string;
    last_error: string;
    active_radar_count: number;
    next_radar_check_at: string;
  };
}

// ===== 阶段 4：超级大脑、体检教练、乐高 API 技能与数据保险箱 2.0 =====

export interface GlobalSearchResult {
  module: string;
  module_label: string;
  target_tab: TabKey;
  record_id: number;
  title: string;
  snippet: string;
  meta: string;
  score: number;
}

export interface WeeklyMetrics {
  period: string;
  focus_minutes: number;
  cards_reviewed: number;
  quizzes_done: number;
  active_days: number;
  due_cards_count: number;
  total_cards_count: number;
  todo_wrongs_count: number;
  done_wrongs_count: number;
  weak_nodes: Array<{ subject: string; name: string; mastery: number }>;
  recent_scores: Array<{ subject_name: string; exam_name: string; percent_score: number; exam_date: string }>;
  upcoming_ddls: Array<{ title: string; days_left: number; event_date: string }>;
}

export interface WeeklyReport {
  id: number;
  week_label: string;
  headline: string;
  metrics: WeeklyMetrics;
  praises: string[];
  alerts: string[];
  next_week_top3: string[];
  markdown_report: string;
  pushed: boolean;
  created_at: string;
}

export interface ExamRescuePack {
  subject: string;
  rescue_cards: Flashcard[];
  todo_wrongs: WrongQuestion[];
  weak_nodes: KnowledgeNode[];
  upcoming_exams: EventItem[];
}

export interface SkillParamField {
  name: string;
  label: string;
  default: string;
  required: boolean;
}

export interface CustomApiSkill {
  id: number;
  skill_key: string;
  name: string;
  description: string;
  method: "GET" | "POST";
  url_template: string;
  headers: Record<string, string>;
  body_template: string;
  params_schema: SkillParamField[];
  response_hint: string;
  is_enabled: boolean;
  is_preset: boolean;
  last_called_at: string;
  last_status: string;
  last_error: string;
  created_at: string;
  updated_at: string;
}

export interface SkillTestResult {
  ok: boolean;
  status_code: number;
  latency_ms: number;
  summary: string;
  raw_preview: string;
  error: string;
}

export interface BackupSnapshot {
  filename: string;
  size_kb: number;
  created_at: string;
  kind: string;
}

// ===== 万能动态学习画布 2.0 & 无电子版教材目录树 =====

// 10 种通用交互原子类型
export type StudioAtomType =
  | "choice"
  | "multi_choice"
  | "judge"
  | "blank"
  | "listening"
  | "reading"
  | "cloze"
  | "code"
  | "essay"
  | "flashcard";

export interface StudioSection {
  id: string;
  name: string;
  atomType: StudioAtomType;
  count: number;
  pointsEach: number;
}

export interface StudioFeatures {
  timerSeconds: number;
  tts: boolean;
  hint: boolean;
  photoUpload: boolean;
  sympyVerified: boolean;
  // 2.0 考场规则字段（可选兼容旧工具）
  examMode?: "practice" | "exam";
  passScore?: number;
  autoNext?: boolean;
  strictListening?: boolean;
  scoreScale?: number;
}

export interface StudioExamSectionStat {
  section_id: string;
  name: string;
  atom_type: StudioAtomType;
  total_count: number;
  answered_count: number;
  correct_count: number;
  earned_points: number;
  full_points: number;
}

export interface StudioExamReport {
  pending_count?: number;
  scored_count?: number;
  submitted: boolean;
  submitted_at: string;
  elapsed_seconds: number;
  raw_score: number;
  full_score: number;
  scaled_score: number;
  scale_max: number;
  pass_score: number;
  passed: boolean;
  total_count: number;
  answered_count: number;
  correct_count: number;
  wrong_count: number;
  wrong_item_ids: number[];
  section_stats: StudioExamSectionStat[];
}

export interface StudioBlueprintTemplate {
  key: string;
  nav_label: string;
  title: string;
  badge: string;
  description: string;
  features: StudioFeatures;
  sections: StudioSection[];
}

export interface StudioWebSource {
  title: string;
  url: string;
  snippet: string;
}

export interface StudioPlannedBlueprint {
  title: string;
  nav_label: string;
  style_summary: string;
  features: StudioFeatures;
  sections: StudioSection[];
  web_sources?: StudioWebSource[];
  used_web_search?: boolean;
}

export interface StudioItem {
  id: number;
  tool_id: number;
  global_index: number;
  section_id: string;
  section_name: string;
  atom_type: StudioAtomType;
  points: number;
  loaded: boolean;
  content: Record<string, unknown>;
  user_state: Record<string, unknown>;
}

export interface StudioToolSummary {
  id: number;
  tool_key: string;
  nav_label: string;
  title: string;
  subtitle: string;
  features: StudioFeatures;
  sections: StudioSection[];
  syllabus_context?: string;
  exam_state?: StudioExamReport | null;
  is_preset: boolean;
  created_at: string;
  updated_at: string;
}

export interface StudioToolDetail extends StudioToolSummary {
  items: StudioItem[];
}

export interface SyllabusSection {
  title: string;
  status: "must" | "know" | "skip";
  chars: number;
}

export interface SyllabusChapter {
  name: string;
  sections: SyllabusSection[];
}

export interface TextbookSyllabus {
  id: number;
  book_title: string;
  chapters: SyllabusChapter[];
  style_notes: string;
  created_at: string;
  updated_at: string;
}

export interface StudioUsageStats {
  today_tokens: number;
  total_tokens: number;
  estimated_cost_yuan: number;
}
