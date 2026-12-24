/**
 * ScholarPilot 统一前端 API 请求封装层
 * 自动处理 JSON 序列化、HTTP 错误提取与中文化提示。
 */

import type {
  AuthStatusResponse,
  BackupSnapshot,
  BotActionResult,
  BotConfig,
  BotMessage,
  Course,
  CustomApiSkill,
  DashboardData,
  DiffChange,
  DigestResult,
  EventCategory,
  EventItem,
  EventPriority,
  ExamRescuePack,
  ExamScore,
  ExamSubject,
  Flashcard,
  FocusStats,
  GlobalSearchResult,
  InboxItem,
  KnowledgeNode,
  LearningSpace,
  LLMRole,
  LLMProvider,
  NoteItem,
  NotificationOverview,
  PushChannel,
  PushChannelType,
  QuizQuestion,
  RadarDiscoverSuggestion,
  RadarFetchEngine,
  RadarItem,
  RadarMonitorType,
  RadarPreset,
  RadarScheduleType,
  RadarSource,
  RemoteStatusResponse,
  ScoresOverview,
  SettingsResponse,
  SkillParamField,
  SkillTestResult,
  SourceType,
  SpaceTask,
  StudioBlueprintTemplate,
  StudioExamReport,
  StudioFeatures,
  StudioPlannedBlueprint,
  StudioSection,
  StudioToolDetail,
  StudioToolSummary,
  StudioUsageStats,
  StudyPlanBlock,
  SyllabusChapter,
  TextbookSyllabus,
  WeekType,
  WeeklyMetrics,
  WeeklyReport,
  WrongQuestion,
} from "./types";

/** 通用 fetch 封装：解析响应并在状态码非 2xx 时抛出带 detail 的中文异常 */
export async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(options?.headers || {}),
    },
    ...options,
  });

  if (!resp.ok) {
    // 非登录接口返回 401 时，通知根组件立即切回口令解锁屏
    if (resp.status === 401 && !url.startsWith("/api/auth/") && typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("sp:auth-required"));
    }
    let msg = `请求失败（HTTP ${resp.status}）`;
    try {
      const errData = await resp.json();
      if (errData?.detail) {
        msg = typeof errData.detail === "string" ? errData.detail : JSON.stringify(errData.detail);
      }
    } catch {
      // 忽略非 JSON 错误体
    }
    throw new Error(msg);
  }

  return (await resp.json()) as T;
}

/** 文件上传专用 fetch 封装：不要手动设置 Content-Type，让浏览器自动带 multipart boundary */
export async function requestFormData<T>(url: string, formData: FormData): Promise<T> {
  const resp = await fetch(url, { method: "POST", credentials: "same-origin", body: formData });
  if (!resp.ok) {
    if (resp.status === 401 && typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("sp:auth-required"));
    }
    let msg = `上传失败（HTTP ${resp.status}）`;
    try {
      const errData = await resp.json();
      if (errData?.detail) {
        msg = typeof errData.detail === "string" ? errData.detail : JSON.stringify(errData.detail);
      }
    } catch {
      // 忽略非 JSON 错误体
    }
    throw new Error(msg);
  }
  return (await resp.json()) as T;
}

export const api = {
  // ===== 1. 今日驾驶舱 =====
  getDashboard: () => request<DashboardData>("/api/dashboard"),

  // ===== 2. 信息收集箱 =====
  listInbox: (archived: "0" | "1" | "all" = "0", q = "") =>
    request<{ items: InboxItem[] }>(
      `/api/inbox?archived=${encodeURIComponent(archived)}&q=${encodeURIComponent(q)}`
    ),

  createInbox: (payload: {
    title: string;
    raw_content: string;
    source_type: SourceType;
    auto_analyze: boolean;
  }) =>
    request<{ item: InboxItem; notice: string }>("/api/inbox", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  analyzeInbox: (id: number) =>
    request<{ ok: boolean; item: InboxItem }>(`/api/inbox/${id}/analyze`, {
      method: "POST",
    }),

  updateInbox: (id: number, payload: Partial<{ title: string; raw_content: string; source_type: SourceType; is_archived: boolean }>) =>
    request<InboxItem>(`/api/inbox/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteInbox: (id: number) =>
    request<{ ok: boolean }>(`/api/inbox/${id}`, { method: "DELETE" }),

  promoteInboxEvent: (
    id: number,
    payload: {
      title: string;
      event_date: string;
      category: EventCategory;
      priority: EventPriority;
      description: string;
    }
  ) =>
    request<{ ok: boolean; event: EventItem }>(`/api/inbox/${id}/promote-event`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  promoteInboxNote: (id: number, domain_mode: "general" | "exam" | "competition" | "coding" = "general") =>
    request<{ ok: boolean; file_path: string; item: InboxItem }>(`/api/inbox/${id}/promote-note`, {
      method: "POST",
      body: JSON.stringify({ domain_mode }),
    }),

  // ===== 3. 日程表管理（课程 + 同期日程） =====
  listSchedule: (week?: number) =>
    request<{
      current_week: number;
      view_week: number;
      semester_start_date: string;
      reminder_minutes_before: number;
      week_dates: string[];
      courses: Course[];
      events: EventItem[];
    }>(week ? `/api/schedule?week=${week}` : "/api/schedule"),

  createCourse: (payload: Omit<Course, "id" | "created_at" | "active_in_week" | "time_status">) =>
    request<Course>("/api/schedule", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  batchCreateCourses: (
    courses: Array<{
      name: string;
      teacher: string;
      location: string;
      day_of_week: number;
      start_time: string;
      end_time: string;
      period_label: string;
      start_week: number;
      end_week: number;
      week_type: WeekType;
      color: string;
      note: string;
    }>
  ) =>
    request<{ ok: boolean; count: number; courses: Course[] }>("/api/schedule/batch", {
      method: "POST",
      body: JSON.stringify({ courses }),
    }),

  updateCourse: (id: number, payload: Partial<Course>) =>
    request<Course>(`/api/schedule/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteCourse: (id: number) =>
    request<{ ok: boolean }>(`/api/schedule/${id}`, { method: "DELETE" }),

  aiImportCoursesText: (text: string) =>
    request<{ ok: boolean; courses: Array<Omit<Course, "id">> }>("/api/schedule/import/text", {
      method: "POST",
      body: JSON.stringify({ text }),
    }),

  aiImportCoursesImage: (image_base64: string, image_mime: string) =>
    request<{ ok: boolean; courses: Array<Omit<Course, "id">> }>("/api/schedule/import/image", {
      method: "POST",
      body: JSON.stringify({ image_base64, image_mime }),
    }),

  // ===== 4. 日程与重大事件 =====
  listEvents: (status: "all" | "todo" | "done" = "all", category = "all") =>
    request<{ events: EventItem[] }>(
      `/api/events?status=${encodeURIComponent(status)}&category=${encodeURIComponent(category)}`
    ),

  createEvent: (payload: {
    title: string;
    category: EventCategory;
    event_date: string;
    priority: EventPriority;
    description: string;
  }) =>
    request<EventItem>("/api/events", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateEvent: (id: number, payload: Partial<EventItem>) =>
    request<EventItem>(`/api/events/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  toggleEvent: (id: number) =>
    request<EventItem>(`/api/events/${id}/toggle`, { method: "PATCH" }),

  deleteEvent: (id: number) =>
    request<{ ok: boolean }>(`/api/events/${id}`, { method: "DELETE" }),

  // ===== 5. 模型与系统设置 =====
  getSettings: () => request<SettingsResponse>("/api/settings"),

  updateAppSettings: (payload: {
    semester_start_date?: string;
    reminder_minutes_before?: number;
    app_title?: string;
  }) =>
    request<{ ok: boolean }>("/api/settings/app", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  createLLMProfile: (payload: {
    name: string;
    provider: LLMProvider;
    base_url: string;
    api_key: string;
    model_name: string;
    role: LLMRole;
    supports_vision: boolean;
    is_active: boolean;
  }) =>
    request("/api/settings/llm", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateLLMProfile: (
    id: number,
    payload: Partial<{
      name: string;
      provider: LLMProvider;
      base_url: string;
      api_key: string;
      model_name: string;
      role: LLMRole;
      supports_vision: boolean;
      is_active: boolean;
    }>
  ) =>
    request(`/api/settings/llm/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteLLMProfile: (id: number) =>
    request<{ ok: boolean }>(`/api/settings/llm/${id}`, { method: "DELETE" }),

  testLLMProfile: (id: number) =>
    request<{ ok: boolean; latency_ms: number; reply: string; error: string | null }>(
      `/api/settings/llm/${id}/test`,
      { method: "POST", body: JSON.stringify({}) }
    ),

  seedDemoData: () =>
    request<{ ok: boolean; message: string }>("/api/settings/demo/seed", { method: "POST" }),

  clearDemoData: () =>
    request<{ ok: boolean }>("/api/settings/demo/clear", { method: "POST" }),

  // ===== 6. 阶段 2：知识笔记 & 方案 A 资料消化炉 =====
  listNotes: (subject = "", q = "") =>
    request<{ notes: NoteItem[]; subjects: string[] }>(
      `/api/notes?subject=${encodeURIComponent(subject)}&q=${encodeURIComponent(q)}`
    ),

  getNoteDetail: (id: number) => request<NoteItem>(`/api/notes/${id}`),

  createNote: (payload: {
    title: string;
    subject: string;
    tags: string[];
    summary: string;
    content: string;
  }) =>
    request<NoteItem>("/api/notes", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateNote: (
    id: number,
    payload: Partial<{ title: string; subject: string; tags: string[]; summary: string; content: string }>
  ) =>
    request<NoteItem>(`/api/notes/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteNote: (id: number) => request<{ ok: boolean }>(`/api/notes/${id}`, { method: "DELETE" }),

  askNotes: (question: string, subject = "") =>
    request<{ answer: string; cited_titles: string[] }>("/api/notes/ask", {
      method: "POST",
      body: JSON.stringify({ question, subject }),
    }),

  generateCardsFromNote: (id: number) =>
    request<{ ok: boolean; count: number }>(`/api/notes/${id}/generate-cards`, { method: "POST" }),

  generateQuizFromNote: (id: number) =>
    request<{ ok: boolean; subject: string; quiz: QuizQuestion[] }>(`/api/notes/${id}/generate-quiz`, {
      method: "POST",
    }),

  digestMaterial: (file: File, subject = "") => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("subject", subject);
    return requestFormData<DigestResult>("/api/notes/digest", fd);
  },

  diffTexts: (payload: { old_name: string; old_text: string; new_name: string; new_text: string }) =>
    request<{ ok: boolean; summary: string; changes: DiffChange[] }>("/api/notes/diff-text", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  diffFiles: (oldFile: File, newFile: File) => {
    const fd = new FormData();
    fd.append("old_file", oldFile);
    fd.append("new_file", newFile);
    return requestFormData<{ ok: boolean; summary: string; changes: DiffChange[] }>("/api/notes/diff-files", fd);
  },

  // ===== 7. 阶段 2：备考与备赛空间 & 方案 B 红绿地图/费曼教练 =====
  listSpaces: () => request<{ spaces: LearningSpace[] }>("/api/spaces"),

  createSpace: (payload: {
    name: string;
    mode_type: "competition" | "exam" | "coding" | "general";
    target_date: string;
    description: string;
  }) =>
    request<LearningSpace>("/api/spaces", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateSpace: (
    id: number,
    payload: Partial<{ name: string; target_date: string; current_stage: number; description: string }>
  ) =>
    request<LearningSpace>(`/api/spaces/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteSpace: (id: number) => request<{ ok: boolean }>(`/api/spaces/${id}`, { method: "DELETE" }),

  addSpaceTask: (spaceId: number, title: string, tag = "") =>
    request<SpaceTask>(`/api/spaces/${spaceId}/tasks`, {
      method: "POST",
      body: JSON.stringify({ title, tag }),
    }),

  toggleSpaceTask: (taskId: number) =>
    request<SpaceTask>(`/api/spaces/tasks/${taskId}/toggle`, { method: "PATCH" }),

  deleteSpaceTask: (taskId: number) =>
    request<{ ok: boolean }>(`/api/spaces/tasks/${taskId}`, { method: "DELETE" }),

  runDefense: (
    spaceId: number,
    payload: { last_question?: string; user_message?: string; ask_hint?: boolean }
  ) =>
    request<{ ok: boolean; feedback: string; hint: string; next_question: string }>(
      `/api/spaces/${spaceId}/defense`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  listKnowledgeNodes: (subject = "") =>
    request<{ nodes: KnowledgeNode[] }>(
      `/api/spaces/nodes/all?subject=${encodeURIComponent(subject)}`
    ),

  createKnowledgeNode: (payload: {
    space_id?: number | null;
    subject: string;
    name: string;
    mastery: number;
    related_node_ids?: number[];
  }) =>
    request<KnowledgeNode>("/api/spaces/nodes", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateKnowledgeNode: (
    id: number,
    payload: Partial<{ name: string; subject: string; mastery: number; related_node_ids: number[] }>
  ) =>
    request<KnowledgeNode>(`/api/spaces/nodes/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteKnowledgeNode: (id: number) =>
    request<{ ok: boolean }>(`/api/spaces/nodes/${id}`, { method: "DELETE" }),

  runFeynman: (payload: {
    topic: string;
    subject: string;
    user_explanation?: string;
    save_gap_card?: boolean;
  }) =>
    request<{
      ok: boolean;
      prompt_question?: string;
      score_total?: number;
      score_accuracy?: number;
      score_logic?: number;
      score_example?: number;
      feedback?: string;
      gap_flashcard?: { front: string; back: string; tip: string } | null;
      gap_card_saved?: boolean;
    }>("/api/spaces/feynman", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // ===== 8. 阶段 2：记忆闪卡 & 错题复盘本 =====
  listFlashcards: (dueOnly = false, subject = "") =>
    request<{
      flashcards: Flashcard[];
      due_count: number;
      total_count: number;
      today_reviewed: number;
      streak_days: number;
      subjects: string[];
    }>(`/api/flashcards?due_only=${dueOnly ? "true" : "false"}&subject=${encodeURIComponent(subject)}`),

  createFlashcard: (payload: { subject: string; front: string; back: string; tip: string }) =>
    request<Flashcard>("/api/flashcards", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteFlashcard: (id: number) => request<{ ok: boolean }>(`/api/flashcards/${id}`, { method: "DELETE" }),

  reviewFlashcard: (id: number, rating: 1 | 2 | 3 | 4) =>
    request<{ ok: boolean; interval_days: number; card: Flashcard }>(`/api/flashcards/${id}/review`, {
      method: "POST",
      body: JSON.stringify({ rating }),
    }),

  listWrongQuestions: (status: "all" | "todo" | "done" = "all") =>
    request<{ wrong_questions: WrongQuestion[] }>(`/api/flashcards/wrong-questions/list?status=${status}`),

  addWrongQuestion: (payload: {
    subject: string;
    question: string;
    options: string[];
    correct_answer: string;
    user_answer: string;
    explanation: string;
  }) =>
    request<WrongQuestion>("/api/flashcards/wrong-questions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  toggleWrongQuestion: (id: number) =>
    request<WrongQuestion>(`/api/flashcards/wrong-questions/${id}/resolve`, { method: "PATCH" }),

  // 将错题转为记忆闪卡（若已存在对应闪卡则返回 already_exists=true 与提醒文案）
  wrongQuestionToCard: (id: number) =>
    request<{ ok: boolean; already_exists: boolean; message: string; card: Flashcard }>(
      `/api/flashcards/wrong-questions/${id}/to-card`,
      { method: "POST" }
    ),

  deleteWrongQuestion: (id: number) =>
    request<{ ok: boolean }>(`/api/flashcards/wrong-questions/${id}`, { method: "DELETE" }),

  // ===== 9. 阶段 2：方案 C 智能排期 & 专注冲刺舱 =====
  createStudyPlan: (mode: "chill" | "rush") =>
    request<{ ok: boolean; basis: string; blocks: StudyPlanBlock[]; source: string }>("/api/focus/plan", {
      method: "POST",
      body: JSON.stringify({ mode }),
    }),

  logFocusSession: (payload: { task_title: string; subject: string; duration_minutes: number }) =>
    request<{ ok: boolean }>("/api/focus/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getFocusStats: () => request<FocusStats>("/api/focus/stats"),

  // ===== 10. 阶段 2：方案 D 自定义科目 & 考试成绩折线图 =====
  getScoresOverview: (subject = "all") =>
    request<ScoresOverview>(`/api/scores?subject=${encodeURIComponent(subject)}`),

  createExamSubject: (name: string) =>
    request<{ ok: boolean; existed: boolean; subject: ExamSubject }>("/api/scores/subjects", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),

  deleteExamSubject: (id: number) =>
    request<{ ok: boolean }>(`/api/scores/subjects/${id}`, { method: "DELETE" }),

  createExamScore: (payload: {
    subject_name: string;
    exam_name: string;
    raw_score: number;
    full_score: number;
    exam_date: string;
    note?: string;
  }) =>
    request<ExamScore>("/api/scores", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  batchCreateExamScores: (
    scores: Array<{
      subject_name: string;
      exam_name: string;
      raw_score: number;
      full_score: number;
      exam_date: string;
    }>
  ) =>
    request<{ ok: boolean; count: number }>("/api/scores/batch", {
      method: "POST",
      body: JSON.stringify({ scores }),
    }),

  deleteExamScore: (id: number) => request<{ ok: boolean }>(`/api/scores/${id}`, { method: "DELETE" }),

  updateScoreGoal: (score_goal: number) =>
    request<{ ok: boolean; score_goal: number }>("/api/scores/goal", {
      method: "PUT",
      body: JSON.stringify({ score_goal }),
    }),

  aiImportScoresText: (text: string) =>
    request<{
      ok: boolean;
      scores: Array<{
        subject_name: string;
        exam_name: string;
        raw_score: number;
        full_score: number;
        exam_date: string;
      }>;
    }>("/api/scores/import/text", {
      method: "POST",
      body: JSON.stringify({ text }),
    }),

  aiImportScoresImage: (image_base64: string, image_mime: string) =>
    request<{
      ok: boolean;
      scores: Array<{
        subject_name: string;
        exam_name: string;
        raw_score: number;
        full_score: number;
        exam_date: string;
      }>;
    }>("/api/scores/import/image", {
      method: "POST",
      body: JSON.stringify({ image_base64, image_mime }),
    }),

  // ===== 11. 外网随行与个人访问密码锁 =====
  getAuthStatus: () => request<AuthStatusResponse>("/api/auth/status"),

  login: (password: string) =>
    request<{ ok: boolean }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    }),

  logout: () => request<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),

  getRemoteStatus: () => request<RemoteStatusResponse>("/api/remote/status"),

  updateRemoteAuth: (payload: { enabled: boolean; password?: string; current_password?: string }) =>
    request<RemoteStatusResponse>("/api/remote/auth", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  updateRemoteConfig: (payload: {
    tunnel_mode?: "quick" | "named";
    tunnel_token?: string;
    custom_url?: string;
    auto_start?: boolean;
    clear_token?: boolean;
  }) =>
    request<RemoteStatusResponse>("/api/remote/config", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  startRemoteTunnel: (payload?: {
    tunnel_mode?: "quick" | "named";
    tunnel_token?: string;
    custom_url?: string;
  }) =>
    request<RemoteStatusResponse>("/api/remote/start", {
      method: "POST",
      body: JSON.stringify(payload || {}),
    }),

  stopRemoteTunnel: () => request<RemoteStatusResponse>("/api/remote/stop", { method: "POST" }),

  getRemoteQr: (url: string) =>
    request<{ ok: boolean; url: string; qr_svg: string }>(
      `/api/remote/qr?url=${encodeURIComponent(url)}`
    ),

  // ===== 12. 阶段 3：收集箱网址一键吞咽 =====
  clipInboxUrl: (payload: {
    url: string;
    fetch_engine: RadarFetchEngine;
    auto_analyze: boolean;
    source_type?: SourceType;
  }) =>
    request<{ item: InboxItem; notice: string; engine_used: string }>("/api/inbox/clip-url", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // ===== 13. 阶段 3：情报雷达 =====
  getRadarPresets: () =>
    request<{ presets: RadarPreset[]; scrapling_available: boolean }>("/api/radar/presets"),

  listRadarSources: () => request<{ sources: RadarSource[] }>("/api/radar/sources"),

  createRadarSource: (payload: {
    name: string;
    url: string;
    monitor_type: RadarMonitorType;
    fetch_engine: RadarFetchEngine;
    css_selector?: string;
    keywords_include?: string;
    keywords_exclude?: string;
    schedule_type: RadarScheduleType;
    interval_minutes: number;
    daily_times?: string[];
    stock_alert_pct?: number;
    auto_to_inbox?: boolean;
    auto_push?: boolean;
    use_ai_filter?: boolean;
    is_enabled?: boolean;
    check_now?: boolean;
  }) =>
    request<{ source: RadarSource; check_result: Record<string, unknown> | null }>("/api/radar/sources", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateRadarSource: (
    id: number,
    payload: Partial<{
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
    }>
  ) =>
    request<{ source: RadarSource }>(`/api/radar/sources/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteRadarSource: (id: number) =>
    request<{ ok: boolean }>(`/api/radar/sources/${id}`, { method: "DELETE" }),

  checkRadarSourceNow: (id: number) =>
    request<{ result: { ok: boolean; new_count: number; total_fetched?: number; error?: string }; source: RadarSource }>(
      `/api/radar/sources/${id}/check`,
      { method: "POST" }
    ),

  previewRadar: (payload: {
    url: string;
    monitor_type: RadarMonitorType;
    fetch_engine: RadarFetchEngine;
    css_selector?: string;
  }) =>
    request<{
      engine_used: string;
      count: number;
      items: Array<{ title: string; item_url: string; published_at: string; raw_snippet: string }>;
    }>("/api/radar/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  discoverRadar: (query: string) =>
    request<{
      query: string;
      suggestions: RadarDiscoverSuggestion[];
      raw_web_hits: Array<{ title: string; url: string; snippet: string }>;
    }>("/api/radar/discover", {
      method: "POST",
      body: JSON.stringify({ query }),
    }),

  listRadarItems: (sourceId?: number, readState: "all" | "unread" | "read" = "all") => {
    const params = new URLSearchParams();
    if (sourceId) params.set("source_id", String(sourceId));
    params.set("read_state", readState);
    return request<{ items: RadarItem[] }>(`/api/radar/items?${params.toString()}`);
  },

  markRadarItemRead: (id: number) =>
    request<{ ok: boolean }>(`/api/radar/items/${id}/read`, { method: "POST" }),

  markRadarItemUnread: (id: number) =>
    request<{ ok: boolean }>(`/api/radar/items/${id}/unread`, { method: "POST" }),

  deleteRadarItem: (id: number) =>
    request<{ ok: boolean }>(`/api/radar/items/${id}`, { method: "DELETE" }),

  clearReadRadarItems: (sourceId?: number) =>
    request<{ ok: boolean; deleted: number }>(
      sourceId ? `/api/radar/items/read?source_id=${sourceId}` : "/api/radar/items/read",
      { method: "DELETE" }
    ),

  markAllRadarRead: (sourceId?: number) =>
    request<{ ok: boolean }>(
      sourceId ? `/api/radar/items/read-all?source_id=${sourceId}` : "/api/radar/items/read-all",
      { method: "POST" }
    ),

  promoteRadarItemToInbox: (id: number) =>
    request<{ ok: boolean; inbox_item_id: number; already_exists: boolean }>(
      `/api/radar/items/${id}/to-inbox`,
      { method: "POST" }
    ),

  // ===== 14. 阶段 3：解零 AI 助手 & 微信推送中心 =====
  getBotConfig: () => request<BotConfig>("/api/bot/config"),

  updateBotConfig: (payload: Record<string, unknown>) =>
    request<BotConfig>("/api/bot/config", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  setupPushplusWizard: (payload: { token: string; bot_name?: string; test_now?: boolean }) =>
    request<{ ok: boolean; channel: PushChannel; test_ok: boolean | null; error: string | null }>(
      "/api/bot/wizard/pushplus",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  setupEmailWizard: (payload: {
    email: string;
    auth_code?: string;
    smtp_host?: string;
    bot_name?: string;
    test_now?: boolean;
  }) =>
    request<{ ok: boolean; channel: PushChannel; test_ok: boolean | null; error: string | null }>(
      "/api/bot/wizard/email",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  setupNtfyWizard: (payload: { topic: string; server_url?: string; test_now?: boolean }) =>
    request<{ ok: boolean; channel: PushChannel; test_ok: boolean | null; error: string | null }>(
      "/api/bot/wizard/ntfy",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  getStreamBotStatus: () =>
    request<{
      feishu: BotConfig["feishu"]["runtime"];
      dingtalk: BotConfig["dingtalk"]["runtime"];
    }>("/api/bot/stream/status"),

  startStreamBot: (platform: "feishu" | "dingtalk") =>
    request<{ ok: boolean; runtime: BotConfig["feishu"]["runtime"] }>(
      `/api/bot/stream/${platform}/start`,
      { method: "POST" }
    ),

  stopStreamBot: (platform: "feishu" | "dingtalk") =>
    request<{ ok: boolean; runtime: BotConfig["feishu"]["runtime"] }>(
      `/api/bot/stream/${platform}/stop`,
      { method: "POST" }
    ),

  testWechatMpWizard: (prefer_template = false) =>
    request<{ ok: boolean; openid: string }>("/api/bot/wizard/wechat-mp/test", {
      method: "POST",
      body: JSON.stringify({ prefer_template }),
    }),

  uploadBotAvatar: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return requestFormData<{ ok: boolean; bot_avatar: string }>("/api/bot/avatar", fd);
  },

  deleteBotAvatar: () => request<{ ok: boolean; bot_avatar: string }>("/api/bot/avatar", { method: "DELETE" }),

  listBotMessages: (sessionId = "web_default") =>
    request<{ messages: BotMessage[] }>(`/api/bot/messages?session_id=${encodeURIComponent(sessionId)}`),

  chatWithBot: (
    message: string,
    session_id = "web_default",
    image_base64?: string,
    image_mime?: string
  ) =>
    request<{
      ok: boolean;
      message_id: number;
      bot_name: string;
      reply: string;
      actions: BotActionResult[];
      created_at: string;
    }>("/api/bot/chat", {
      method: "POST",
      body: JSON.stringify({ message, session_id, image_base64, image_mime }),
    }),

  clearBotMessages: (sessionId = "web_default") =>
    request<{ ok: boolean }>(`/api/bot/messages?session_id=${encodeURIComponent(sessionId)}`, {
      method: "DELETE",
    }),

  getNotificationsOverview: () => request<NotificationOverview>("/api/notifications/overview"),

  createPushChannel: (payload: {
    name: string;
    channel_type: PushChannelType;
    config: Record<string, string>;
    scenes: string[];
    is_enabled: boolean;
  }) =>
    request<{ channel: PushChannel }>("/api/notifications/channels", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updatePushChannel: (
    id: number,
    payload: Partial<{ name: string; config: Record<string, string>; scenes: string[]; is_enabled: boolean }>
  ) =>
    request<{ channel: PushChannel }>(`/api/notifications/channels/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deletePushChannel: (id: number) =>
    request<{ ok: boolean }>(`/api/notifications/channels/${id}`, { method: "DELETE" }),

  testPushChannel: (id: number) =>
    request<{ ok: boolean; error: string | null }>(`/api/notifications/channels/${id}/test`, {
      method: "POST",
    }),

  updateNotificationRules: (payload: Record<string, unknown>) =>
    request<{ ok: boolean }>("/api/notifications/rules", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  previewDailyDigest: (mode: "morning" | "evening") =>
    request<{ title: string; content: string }>("/api/notifications/digest/preview", {
      method: "POST",
      body: JSON.stringify({ mode }),
    }),

  sendDailyDigestNow: (mode: "morning" | "evening") =>
    request<{ title: string; content: string; sent_count: number; failed_count: number }>(
      "/api/notifications/digest/send",
      {
        method: "POST",
        body: JSON.stringify({ mode }),
      }
    ),

  // ===== 11. 阶段 4：全站搜索、学业体检周报、考前急救、乐高 API 技能与数据保险箱 2.0 =====
  globalSearch: (q: string, scope = "all", limit = 24) =>
    request<{ query: string; results: GlobalSearchResult[] }>(
      `/api/search?q=${encodeURIComponent(q)}&scope=${encodeURIComponent(scope)}&limit=${limit}`
    ),

  listWeeklyReports: () =>
    request<{ reports: WeeklyReport[]; current_metrics: WeeklyMetrics }>("/api/coach/weekly-reports"),

  generateWeeklyReport: (push_now = false) =>
    request<{ ok: boolean; report: WeeklyReport; push_result: Record<string, unknown> | null }>(
      "/api/coach/weekly-reports/generate",
      {
        method: "POST",
        body: JSON.stringify({ push_now }),
      }
    ),

  getExamRescue: (subject = "") =>
    request<ExamRescuePack>(`/api/coach/exam-rescue?subject=${encodeURIComponent(subject)}`),

  listSkills: () => request<{ skills: CustomApiSkill[] }>("/api/skills"),

  createSkill: (payload: {
    skill_key?: string;
    name: string;
    description: string;
    method: "GET" | "POST";
    url_template: string;
    headers?: Record<string, string>;
    body_template?: string;
    params_schema: SkillParamField[];
    response_hint?: string;
    is_enabled?: boolean;
  }) =>
    request<CustomApiSkill>("/api/skills", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateSkill: (
    id: number,
    payload: Partial<{
      name: string;
      description: string;
      method: "GET" | "POST";
      url_template: string;
      headers: Record<string, string>;
      body_template: string;
      params_schema: SkillParamField[];
      response_hint: string;
      is_enabled: boolean;
    }>
  ) =>
    request<CustomApiSkill>(`/api/skills/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteSkill: (id: number) =>
    request<{ ok: boolean }>(`/api/skills/${id}`, { method: "DELETE" }),

  testSkill: (id: number, params: Record<string, string>) =>
    request<SkillTestResult>(`/api/skills/${id}/test`, {
      method: "POST",
      body: JSON.stringify({ params }),
    }),

  listBackupSnapshots: () =>
    request<{ snapshots: BackupSnapshot[]; backups_dir: string }>("/api/backup/snapshots"),

  createBackupSnapshot: () =>
    request<{ ok: boolean; snapshot: BackupSnapshot }>("/api/backup/snapshot", {
      method: "POST",
    }),

  restoreBackupZip: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return requestFormData<{ ok: boolean; message: string; safety_snapshot: BackupSnapshot }>(
      "/api/backup/restore",
      fd
    );
  },

  // ===== 12. 万能动态学习画布 2.0 & 无电子版教材目录树 =====
  getStudioUsage: () => request<StudioUsageStats>("/api/studio/usage"),

  listStudioTemplates: () =>
    request<{ templates: StudioBlueprintTemplate[] }>("/api/studio/templates"),

  listStudioTools: () =>
    request<{ tools: StudioToolSummary[]; atom_types: Record<string, { label: string }> }>("/api/studio/tools"),

  getStudioTool: (toolId: number) => request<StudioToolDetail>(`/api/studio/tools/${toolId}`),

  compileStudioTool: (prompt: string) =>
    request<StudioToolDetail>("/api/studio/tools/compile", {
      method: "POST",
      body: JSON.stringify({ prompt }),
    }),

  planStudioBlueprint: (payload: {
    exam_name: string;
    allow_web_search: boolean;
    extra_requirements?: string;
  }) =>
    request<{ ok: boolean; blueprint: StudioPlannedBlueprint }>("/api/studio/tools/plan-blueprint", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  createStudioToolFromBlueprint: (blueprint: StudioPlannedBlueprint) =>
    request<StudioToolDetail>("/api/studio/tools/from-blueprint", {
      method: "POST",
      body: JSON.stringify(blueprint),
    }),

  analyzeSamplePaper: (payload: { title: string; raw_text: string; file?: File | null }) => {
    const fd = new FormData();
    fd.append("title", payload.title);
    fd.append("raw_text", payload.raw_text);
    if (payload.file) fd.append("file", payload.file);
    return requestFormData<{ ok: boolean; blueprint: StudioPlannedBlueprint }>("/api/studio/tools/analyze-sample", fd);
  },

  importStudioExamPack: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return requestFormData<StudioToolDetail>("/api/studio/tools/import-pack", fd);
  },

  getStudioDocxDownloadUrl: (
    toolId: number,
    variant: "paper" | "answers" | "combined" = "paper",
    fillAll = false
  ) => `/api/studio/tools/${toolId}/export-docx?variant=${variant}&fill_all=${fillAll ? "true" : "false"}`,

  getStudioPackDownloadUrl: (toolId: number) => `/api/studio/tools/${toolId}/export-pack`,

  createStudioToolFromTemplate: (payload: {
    template_key: string;
    custom_title?: string;
    sections?: StudioSection[];
    timer_minutes?: number;
    exam_mode?: "practice" | "exam";
  }) =>
    request<StudioToolDetail>("/api/studio/tools/from-template", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  createStudioToolFromImport: (payload: {
    title: string;
    raw_text: string;
    exam_mode: "practice" | "exam";
    timer_minutes: number;
    allow_vision?: boolean;
    file?: File | null;
  }) => {
    // 使用 FormData 同时支持纯文本粘贴和真题文件上传
    const fd = new FormData();
    fd.append("title", payload.title);
    fd.append("allow_vision", String(!!payload.allow_vision));
    fd.append("raw_text", payload.raw_text);
    fd.append("exam_mode", payload.exam_mode);
    fd.append("timer_minutes", String(payload.timer_minutes));
    if (payload.file) fd.append("file", payload.file);
    return requestFormData<StudioToolDetail>("/api/studio/tools/from-import", fd);
  },

  deleteStudioTool: (toolId: number) =>
    request<{ ok: boolean }>(`/api/studio/tools/${toolId}`, { method: "DELETE" }),

  updateStudioRecipe: (toolId: number, payload: { sections?: StudioSection[]; quick_text?: string }) =>
    request<StudioToolDetail>(`/api/studio/tools/${toolId}/recipe`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  updateStudioFeatures: (toolId: number, payload: Partial<StudioFeatures>) =>
    request<StudioToolSummary>(`/api/studio/tools/${toolId}/features`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  mutateStudioFeatures: (toolId: number, instruction: string) =>
    request<StudioToolSummary>(`/api/studio/tools/${toolId}/mutate`, {
      method: "POST",
      body: JSON.stringify({ instruction }),
    }),

  loadStudioBatch: (toolId: number, start_index: number) =>
    request<{ ok: boolean; loaded_count: number; tool: StudioToolDetail }>(
      `/api/studio/tools/${toolId}/load-batch`,
      {
        method: "POST",
        body: JSON.stringify({ start_index }),
      }
    ),

  submitStudioExam: (toolId: number, elapsed_seconds: number, grade_subjective = true) =>
    request<{ ok: boolean; report: StudioExamReport; tool: StudioToolDetail }>(
      `/api/studio/tools/${toolId}/submit-exam`,
      {
        method: "POST",
        body: JSON.stringify({ elapsed_seconds, grade_subjective }),
      }
    ),

  resetStudioTool: (toolId: number) =>
    request<{ ok: boolean; tool: StudioToolDetail }>(`/api/studio/tools/${toolId}/reset`, {
      method: "POST",
    }),

  batchStudioWrongsToBook: (toolId: number, attemptId?:number) =>
    request<{ ok: boolean; added_count: number; skipped_count: number }>(
      `/api/studio/tools/${toolId}/wrongs-to-book` + (attemptId ? "?attempt_id="+attemptId : ""),
      { method: "POST" }
    ),

  saveStudioItemState: (
    itemId: number,
    user_state: Record<string, unknown>,
    record_activity_kind: "" | "quiz" | "flashcard" = ""
  ) =>
    request<{ ok: boolean }>(`/api/studio/items/${itemId}/state`, {
      method: "POST",
      body: JSON.stringify({ user_state, record_activity_kind }),
    }),

  gradeStudioItemPhoto: (itemId: number, image_base64: string, image_mime = "image/png") =>
    request<{ ok: boolean; result: { score_text: string; feedback: string }; user_state: Record<string, unknown> }>(
      `/api/studio/items/${itemId}/grade-photo`,
      {
        method: "POST",
        body: JSON.stringify({ image_base64, image_mime }),
      }
    ),

  gradeStudioItemText: (itemId: number, answer_text: string) =>
    request<{
      ok: boolean;
      result: {
        score: number;
        max_score: number;
        score_text: string;
        dimensions: string[];
        feedback: string;
        improved_sample: string;
      };
      user_state: Record<string, unknown>;
    }>(`/api/studio/items/${itemId}/grade-text`, {
      method: "POST",
      body: JSON.stringify({ answer_text }),
    }),

  studioItemToWrongBook: (itemId: number) =>
    request<{ ok: boolean; message: string }>(`/api/studio/items/${itemId}/to-wrong`, {
      method: "POST",
    }),

  listSyllabi: () => request<{ syllabi: TextbookSyllabus[] }>("/api/studio/syllabi"),

  createSyllabusFromBook: (book_title: string) =>
    request<{ ok: boolean; syllabus: TextbookSyllabus }>("/api/studio/syllabi/from-book", {
      method: "POST",
      body: JSON.stringify({ book_title }),
    }),

  createSyllabusFromFile: (book_title: string, file: File) => {
    const fd = new FormData();
    fd.append("book_title", book_title);
    fd.append("file", file);
    return requestFormData<{ ok: boolean; syllabus: TextbookSyllabus }>("/api/studio/syllabi/from-file", fd);
  },

  deleteSyllabus: (syllabusId: number) =>
    request<{ ok: boolean }>(`/api/studio/syllabi/${syllabusId}`, { method: "DELETE" }),

  scanSyllabusPhoto: (
    syllabusId: number,
    scan_kind: "catalog" | "teacher_key" | "homework",
    image_base64: string,
    image_mime = "image/png"
  ) =>
    request<{ ok: boolean; syllabus: TextbookSyllabus }>(`/api/studio/syllabi/${syllabusId}/scan-photo`, {
      method: "POST",
      body: JSON.stringify({ scan_kind, image_base64, image_mime }),
    }),

  updateSyllabus: (syllabusId: number, payload: { book_title?: string; chapters: SyllabusChapter[] }) =>
    request<{ ok: boolean; syllabus: TextbookSyllabus }>(`/api/studio/syllabi/${syllabusId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  generateExamFromSyllabus: (
    syllabusId: number,
    payload: {
      timer_minutes?: number;
      include_know?: boolean;
      exam_mode?: "practice" | "exam";
      pass_score?: number;
      sections?: StudioSection[];
    } = {}
  ) =>
    request<{ ok: boolean; tool: StudioToolDetail }>(`/api/studio/syllabi/${syllabusId}/generate-exam`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
