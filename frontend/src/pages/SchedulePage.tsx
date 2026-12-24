import { useCallback, useEffect, useState, type ChangeEvent } from "react";
import {
  CalendarPlus,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Circle,
  Clock,
  ImagePlus,
  MapPin,
  Pencil,
  Plus,
  Sparkles,
  Trash2,
  User,
  X,
} from "lucide-react";
import { api } from "../api";
import type { Course, EventCategory, EventItem, EventPriority, TabKey, WeekType } from "../types";

interface Props {
  onDataChanged: () => void;
  onNavigate: (tab: TabKey) => void;
}

const WEEKDAYS = [
  { num: 1, label: "周一" },
  { num: 2, label: "周二" },
  { num: 3, label: "周三" },
  { num: 4, label: "周四" },
  { num: 5, label: "周五" },
  { num: 6, label: "周六" },
  { num: 7, label: "周日" },
];

const COLOR_OPTIONS = ["#4F46E5", "#0EA5E9", "#10B981", "#F59E0B", "#EC4899", "#8B5CF6"];

const EVENT_CATEGORY_META: Record<EventCategory, { label: string; badgeCls: string }> = {
  competition: { label: "竞赛", badgeCls: "bg-amber-100 text-amber-800" },
  exam: { label: "考试", badgeCls: "bg-rose-100 text-rose-700" },
  policy: { label: "政策手续", badgeCls: "bg-sky-100 text-sky-700" },
  homework: { label: "作业", badgeCls: "bg-indigo-100 text-indigo-700" },
  personal: { label: "个人日程", badgeCls: "bg-emerald-100 text-emerald-700" },
};

/** 获取本地时区 YYYY-MM-DD 日期字符串 */
function getLocalDateString(d = new Date()): string {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

/** 拆解日程日期时间字符串为日期与可选时分 */
function splitEventDateTime(raw: string): { datePart: string; timePart: string } {
  const text = (raw || "").trim();
  const datePart = text.length >= 10 ? text.slice(0, 10) : getLocalDateString();
  const match = text.slice(10).match(/[ T](\d{1,2}):(\d{2})/);
  const timePart = match ? `${match[1].padStart(2, "0")}:${match[2]}` : "";
  return { datePart, timePart };
}

/** 合并日期与可选时分，生成提交给后端的 event_date */
function combineEventDateTime(datePart: string, timePart: string): string {
  const cleanDate = datePart.trim();
  const cleanTime = timePart.trim();
  if (!cleanDate) return "";
  return cleanTime ? `${cleanDate} ${cleanTime}` : cleanDate;
}

/** 将 YYYY-MM-DD 格式化为紧凑的 MM/DD 展示在星期栏下方 */
function formatShortDate(dateStr: string): string {
  if (!dateStr || dateStr.length < 10) return "";
  return `${dateStr.slice(5, 7)}/${dateStr.slice(8, 10)}`;
}

/** 根据学期起始周日期，推算目标日期所在的教学周（限制在 1~52 周之间） */
function calcWeekForDate(semesterStartDate: string, targetDateStr: string): number | null {
  if (!semesterStartDate || !targetDateStr) return null;
  const s = new Date(`${semesterStartDate.slice(0, 10)}T00:00:00`);
  const t = new Date(`${targetDateStr.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(s.getTime()) || Number.isNaN(t.getTime())) return null;
  // 先对齐到开学周周一，保持与后端一致的周次算法
  const weekday = s.getDay() === 0 ? 7 : s.getDay();
  s.setDate(s.getDate() - (weekday - 1));
  const diffDays = Math.floor((t.getTime() - s.getTime()) / 86400000);
  if (diffDays < 0) return 1;
  const week = Math.floor(diffDays / 7) + 1;
  return week >= 1 && week <= 52 ? week : null;
}

type DayTimelineItem =
  | { kind: "course"; sortTime: string; course: Course }
  | { kind: "event"; sortTime: string; event: EventItem };

export function SchedulePage({ onDataChanged, onNavigate }: Props) {
  const [courses, setCourses] = useState<Course[]>([]);
  const [weekEvents, setWeekEvents] = useState<EventItem[]>([]);
  const [weekDates, setWeekDates] = useState<string[]>([]);
  const [semesterStartDate, setSemesterStartDate] = useState("");
  const [currentWeek, setCurrentWeek] = useState(1);
  const [viewWeek, setViewWeek] = useState(1);
  const [mobileDay, setMobileDay] = useState(() => {
    const d = new Date().getDay();
    return d === 0 ? 7 : d;
  });
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // 手动添课弹窗状态
  const [showAddModal, setShowAddModal] = useState(false);
  const [formName, setFormName] = useState("");
  const [formTeacher, setFormTeacher] = useState("");
  const [formLocation, setFormLocation] = useState("");
  const [formDay, setFormDay] = useState(1);
  const [formStartTime, setFormStartTime] = useState("08:00");
  const [formEndTime, setFormEndTime] = useState("09:35");
  const [formPeriod, setFormPeriod] = useState("1-2节");
  const [formStartWeek, setFormStartWeek] = useState(1);
  const [formEndWeek, setFormEndWeek] = useState(16);
  const [formWeekType, setFormWeekType] = useState<WeekType>("all");
  const [formColor, setFormColor] = useState("#4F46E5");

  // 在日程表内直接新增 / 编辑日程事件弹窗状态（支持年-月-日 + 时:分）
  const [showEventModal, setShowEventModal] = useState(false);
  const [editingEvent, setEditingEvent] = useState<EventItem | null>(null);
  const [evTitle, setEvTitle] = useState("");
  const [evCategory, setEvCategory] = useState<EventCategory>("personal");
  const [evDatePart, setEvDatePart] = useState(() => getLocalDateString());
  const [evTimePart, setEvTimePart] = useState("");
  const [evPriority, setEvPriority] = useState<EventPriority>("medium");
  const [evDescription, setEvDescription] = useState("");

  // AI 识课表弹窗状态
  const [showAIModal, setShowAIModal] = useState(false);
  const [aiMode, setAiMode] = useState<"text" | "image">("text");
  const [aiText, setAiText] = useState("");
  const [aiParsing, setAiParsing] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);
  const [draftCourses, setDraftCourses] = useState<Array<Omit<Course, "id">>>([]);

  const loadSchedule = useCallback(async (targetWeek?: number) => {
    setLoading(true);
    try {
      const res = await api.listSchedule(targetWeek);
      setCourses(res.courses);
      setWeekEvents(res.events || []);
      setWeekDates(res.week_dates || []);
      setSemesterStartDate(res.semester_start_date || "");
      setCurrentWeek(res.current_week);
      setViewWeek(res.view_week);
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "加载日程表失败" });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSchedule();
  }, [loadSchedule]);

  // 提交单门新课程
  const handleAddCourse = async () => {
    if (!formName.trim()) return;
    setToast(null);
    try {
      await api.createCourse({
        name: formName.trim(),
        teacher: formTeacher.trim(),
        location: formLocation.trim(),
        day_of_week: formDay,
        start_time: formStartTime,
        end_time: formEndTime,
        period_label: formPeriod.trim(),
        start_week: formStartWeek,
        end_week: formEndWeek,
        week_type: formWeekType,
        color: formColor,
        note: "",
      });
      setShowAddModal(false);
      setFormName("");
      setFormTeacher("");
      setFormLocation("");
      setToast({ type: "ok", text: "课程已加入日程表！" });
      await loadSchedule(viewWeek);
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "添加课程失败" });
    }
  };

  const handleDeleteCourse = async (id: number) => {
    await api.deleteCourse(id);
    await loadSchedule(viewWeek);
    onDataChanged();
  };

  /** 打开新建日程弹窗，默认填入当天或指定列日期 */
  const openCreateEventModal = (defaultDate?: string) => {
    setEditingEvent(null);
    setEvTitle("");
    setEvCategory("personal");
    setEvDatePart(defaultDate || getLocalDateString());
    setEvTimePart("");
    setEvPriority("medium");
    setEvDescription("");
    setShowEventModal(true);
  };

  /** 打开编辑日程弹窗，回填原日程日期与时分 */
  const openEditEventModal = (ev: EventItem) => {
    const { datePart, timePart } = splitEventDateTime(ev.event_date);
    setEditingEvent(ev);
    setEvTitle(ev.title);
    setEvCategory(ev.category);
    setEvDatePart(datePart);
    setEvTimePart(timePart);
    setEvPriority(ev.priority);
    setEvDescription(ev.description || "");
    setShowEventModal(true);
  };

  /** 在日程表内直接保存新增或编辑后的日程 */
  const handleSaveEvent = async () => {
    const combinedDate = combineEventDateTime(evDatePart, evTimePart);
    if (!evTitle.trim() || !combinedDate) return;
    setToast(null);
    try {
      if (editingEvent) {
        await api.updateEvent(editingEvent.id, {
          title: evTitle.trim(),
          category: evCategory,
          event_date: combinedDate,
          priority: evPriority,
          description: evDescription.trim(),
        });
        setToast({ type: "ok", text: "日程已更新！" });
      } else {
        await api.createEvent({
          title: evTitle.trim(),
          category: evCategory,
          event_date: combinedDate,
          priority: evPriority,
          description: evDescription.trim(),
        });
        setToast({ type: "ok", text: "日程已加入日程表（同时同步到大事与截止日）！" });
      }
      setShowEventModal(false);
      setEditingEvent(null);
      // 自动切换到该日程所属的教学周，方便立刻看到刚加入的结果
      const targetWeek = calcWeekForDate(semesterStartDate, evDatePart) ?? viewWeek;
      await loadSchedule(targetWeek);
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "保存日程失败" });
    }
  };

  const handleToggleEvent = async (id: number) => {
    await api.toggleEvent(id);
    await loadSchedule(viewWeek);
    onDataChanged();
  };

  const handleDeleteEvent = async (id: number) => {
    await api.deleteEvent(id);
    await loadSchedule(viewWeek);
    onDataChanged();
  };

  // AI 文本识课表
  const handleAIParseText = async () => {
    if (!aiText.trim()) return;
    setAiParsing(true);
    setAiError(null);
    setToast(null);
    try {
      const res = await api.aiImportCoursesText(aiText.trim());
      setDraftCourses(res.courses);
      if (res.courses.length === 0) {
        setAiError("AI 未从文本中识别出课程，请检查文本内容是否完整。");
      }
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "AI 识别课表失败");
    } finally {
      setAiParsing(false);
    }
  };

  // AI 图片截图识课表（自动读取文件并转为 Base64 上传解析）
  const handleAIImageUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setAiParsing(true);
    setAiError(null);
    setToast(null);
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = () => reject(new Error("读取图片失败"));
        reader.readAsDataURL(file);
      });
      const res = await api.aiImportCoursesImage(dataUrl, file.type || "image/png");
      setDraftCourses(res.courses);
      if (res.courses.length === 0) {
        setAiError("未从截图中识别出课程，请换一张清晰的课表截图再试。");
      }
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "截图识别失败");
    } finally {
      setAiParsing(false);
      // 清空 file input 的值，方便用户重复选同一张图片重试
      e.target.value = "";
    }
  };

  // 确认批量导入 AI 识别出的候选课程
  const handleConfirmBatchImport = async () => {
    if (draftCourses.length === 0) return;
    try {
      const res = await api.batchCreateCourses(draftCourses);
      setShowAIModal(false);
      setDraftCourses([]);
      setAiText("");
      setToast({ type: "ok", text: `成功批量导入 ${res.count} 门课程！` });
      await loadSchedule(viewWeek);
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "批量导入失败" });
    }
  };

  // 合并当天的有效课程与当日日程事件，按时分升序排列（无具体时分的全天日程排在最前）
  const getDayTimeline = (dayNum: number): DayTimelineItem[] => {
    const dayCourses: DayTimelineItem[] = courses
      .filter((c) => c.day_of_week === dayNum && c.active_in_week !== false)
      .map((course) => ({ kind: "course", sortTime: course.start_time || "08:00", course }));

    const dayDate = weekDates[dayNum - 1] || "";
    const dayEvents: DayTimelineItem[] = weekEvents
      .filter((ev) => (dayDate ? ev.event_day === dayDate : ev.day_of_week === dayNum))
      .map((event) => ({ kind: "event", sortTime: event.event_time || "00:00", event }));

    return [...dayEvents, ...dayCourses].sort((a, b) => a.sortTime.localeCompare(b.sortTime));
  };

  const todayStr = getLocalDateString();

  return (
    <div className="space-y-5">
      {/* 1. 顶部周次切换与操作按钮栏 */}
      <div className="rounded-2xl bg-white border border-slate-200/80 p-4 flex flex-wrap items-center justify-between gap-3 shadow-2xs">
        <div className="flex items-center gap-2">
          <button
            onClick={() => loadSchedule(Math.max(1, viewWeek - 1))}
            className="p-2 rounded-xl border border-slate-200 hover:bg-slate-50 cursor-pointer"
            title="上一周"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <div className="px-2 text-sm font-semibold text-slate-900">
            第 {viewWeek} 周
            {viewWeek === currentWeek ? (
              <span className="ml-1.5 text-xs px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700">本周</span>
            ) : (
              <button
                onClick={() => loadSchedule(currentWeek)}
                className="ml-2 text-xs text-indigo-600 hover:underline cursor-pointer"
              >
                回到本周（第{currentWeek}周）
              </button>
            )}
          </div>
          <button
            onClick={() => loadSchedule(Math.min(52, viewWeek + 1))}
            className="p-2 rounded-xl border border-slate-200 hover:bg-slate-50 cursor-pointer"
            title="下一周"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
          <button
            onClick={() => onNavigate("settings")}
            className="hidden sm:inline text-xs text-slate-400 hover:text-indigo-600 ml-2 cursor-pointer"
          >
            开学日期不对？点此校准
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => openCreateEventModal()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 text-white hover:bg-emerald-700 text-xs sm:text-sm font-medium cursor-pointer"
          >
            <CalendarPlus className="w-4 h-4" /> 新增日程
          </button>
          <button
            onClick={() => {
              setDraftCourses([]);
              setAiError(null);
              setShowAIModal(true);
            }}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs sm:text-sm font-medium cursor-pointer"
          >
            <Sparkles className="w-4 h-4" /> AI 识课表
          </button>
          <button
            onClick={() => setShowAddModal(true)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs sm:text-sm font-medium cursor-pointer"
          >
            <Plus className="w-4 h-4" /> 手动添课
          </button>
        </div>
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

      {loading ? (
        <div className="py-12 text-center text-slate-400 text-sm">正在加载日程表...</div>
      ) : (
        <>
          {/* 2. 手机端：按天切换的清爽列表视图（课程 + 日程混合时间轴） */}
          <div className="md:hidden space-y-3">
            <div className="grid grid-cols-7 gap-1 bg-white p-1.5 rounded-xl border border-slate-200">
              {WEEKDAYS.map((d) => {
                const dDate = weekDates[d.num - 1] || "";
                const isToday = dDate === todayStr;
                return (
                  <button
                    key={d.num}
                    onClick={() => setMobileDay(d.num)}
                    className={`py-1.5 rounded-lg text-xs font-medium cursor-pointer flex flex-col items-center ${
                      mobileDay === d.num
                        ? "bg-indigo-600 text-white"
                        : isToday
                        ? "bg-indigo-50 text-indigo-700"
                        : "text-slate-600"
                    }`}
                  >
                    <span>{d.label.replace("周", "")}</span>
                    {dDate && (
                      <span className={`text-[10px] ${mobileDay === d.num ? "text-indigo-100" : "text-slate-400"}`}>
                        {formatShortDate(dDate)}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            <div className="space-y-2.5">
              {getDayTimeline(mobileDay).length === 0 ? (
                <div className="rounded-2xl bg-white border border-dashed border-slate-300 py-10 text-center text-slate-400 text-sm">
                  {WEEKDAYS.find((w) => w.num === mobileDay)?.label}在第 {viewWeek} 周暂无日程或课程
                </div>
              ) : (
                getDayTimeline(mobileDay).map((item) =>
                  item.kind === "course" ? (
                    <CourseCard key={`c-${item.course.id}`} course={item.course} onDelete={handleDeleteCourse} />
                  ) : (
                    <EventScheduleCard
                      key={`e-${item.event.id}`}
                      event={item.event}
                      onToggle={handleToggleEvent}
                      onEdit={openEditEventModal}
                      onDelete={handleDeleteEvent}
                    />
                  )
                )
              )}
            </div>
          </div>

          {/* 3. 桌面端：7 列周视图（融合课程与日程事件） */}
          <div className="hidden md:grid md:grid-cols-7 gap-3">
            {WEEKDAYS.map((day) => {
              const dayItems = getDayTimeline(day.num);
              const dayDate = weekDates[day.num - 1] || "";
              const isToday = dayDate === todayStr;
              return (
                <div
                  key={day.num}
                  className={`rounded-2xl bg-white p-3 flex flex-col min-h-[260px] ${
                    isToday ? "border-2 border-indigo-400 shadow-xs" : "border border-slate-200/80"
                  }`}
                >
                  <div className="text-center pb-2.5 mb-2.5 border-b border-slate-100">
                    <div className="flex items-center justify-center gap-1 font-semibold text-sm text-slate-800">
                      <span>{day.label}</span>
                      {isToday && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-indigo-600 text-white font-medium">
                          今
                        </span>
                      )}
                    </div>
                    {dayDate && <div className="text-[11px] text-slate-400 mt-0.5">{formatShortDate(dayDate)}</div>}
                  </div>
                  <div className="space-y-2.5 flex-1">
                    {dayItems.length === 0 ? (
                      <div className="text-center text-xs text-slate-300 pt-10">无安排</div>
                    ) : (
                      dayItems.map((item) =>
                        item.kind === "course" ? (
                          <CourseCard
                            key={`c-${item.course.id}`}
                            course={item.course}
                            onDelete={handleDeleteCourse}
                            compact
                          />
                        ) : (
                          <EventScheduleCard
                            key={`e-${item.event.id}`}
                            event={item.event}
                            onToggle={handleToggleEvent}
                            onEdit={openEditEventModal}
                            onDelete={handleDeleteEvent}
                            compact
                          />
                        )
                      )
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}

      {/* 4. 手动添课弹窗 */}
      {showAddModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">添加一门课程</h3>
              <button onClick={() => setShowAddModal(false)} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3 text-sm">
              <input
                type="text"
                placeholder="课程名称（必填，如：数据结构）"
                value={formName}
                onChange={(e) => setFormName(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />
              <div className="grid grid-cols-2 gap-2.5">
                <input
                  type="text"
                  placeholder="教师（选填）"
                  value={formTeacher}
                  onChange={(e) => setFormTeacher(e.target.value)}
                  className="rounded-xl border border-slate-200 px-3 py-2"
                />
                <input
                  type="text"
                  placeholder="教室（如 教A-302）"
                  value={formLocation}
                  onChange={(e) => setFormLocation(e.target.value)}
                  className="rounded-xl border border-slate-200 px-3 py-2"
                />
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <select
                  value={formDay}
                  onChange={(e) => setFormDay(Number(e.target.value))}
                  className="rounded-xl border border-slate-200 px-3 py-2 bg-white"
                >
                  {WEEKDAYS.map((w) => (
                    <option key={w.num} value={w.num}>
                      {w.label}
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  placeholder="节次（如 1-2节）"
                  value={formPeriod}
                  onChange={(e) => setFormPeriod(e.target.value)}
                  className="rounded-xl border border-slate-200 px-3 py-2"
                />
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <label className="text-xs text-slate-500">
                  上课时间
                  <input
                    type="time"
                    value={formStartTime}
                    onChange={(e) => setFormStartTime(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
                <label className="text-xs text-slate-500">
                  下课时间
                  <input
                    type="time"
                    value={formEndTime}
                    onChange={(e) => setFormEndTime(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
              </div>

              <div className="grid grid-cols-3 gap-2">
                <label className="text-xs text-slate-500">
                  起始周
                  <input
                    type="number"
                    min={1}
                    max={30}
                    value={formStartWeek}
                    onChange={(e) => setFormStartWeek(Number(e.target.value))}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-2.5 py-2 text-sm text-slate-800"
                  />
                </label>
                <label className="text-xs text-slate-500">
                  结束周
                  <input
                    type="number"
                    min={1}
                    max={30}
                    value={formEndWeek}
                    onChange={(e) => setFormEndWeek(Number(e.target.value))}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-2.5 py-2 text-sm text-slate-800"
                  />
                </label>
                <label className="text-xs text-slate-500">
                  单双周
                  <select
                    value={formWeekType}
                    onChange={(e) => setFormWeekType(e.target.value as WeekType)}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-2 py-2 text-sm text-slate-800 bg-white"
                  >
                    <option value="all">全周</option>
                    <option value="odd">单周</option>
                    <option value="even">双周</option>
                  </select>
                </label>
              </div>

              <div className="flex items-center gap-2 pt-1">
                <span className="text-xs text-slate-500">颜色：</span>
                {COLOR_OPTIONS.map((col) => (
                  <button
                    key={col}
                    onClick={() => setFormColor(col)}
                    className={`w-6 h-6 rounded-full cursor-pointer ${
                      formColor === col ? "ring-2 ring-offset-2 ring-slate-400" : ""
                    }`}
                    style={{ backgroundColor: col }}
                  />
                ))}
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                onClick={() => setShowAddModal(false)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-sm cursor-pointer"
              >
                取消
              </button>
              <button
                onClick={handleAddCourse}
                disabled={!formName.trim()}
                className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
              >
                保存课程
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 5. AI 识课表弹窗 */}
      {showAIModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-2xl w-full p-5 space-y-4 shadow-xl max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900 flex items-center gap-2">
                <Sparkles className="w-5 h-5 text-indigo-600" /> AI 帮我导课表
              </h3>
              <button onClick={() => setShowAIModal(false)} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="flex gap-2">
              <button
                onClick={() => setAiMode("text")}
                className={`px-3 py-1.5 rounded-xl text-xs font-medium cursor-pointer ${
                  aiMode === "text" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                }`}
              >
                粘贴教务文字（DeepSeek/Gemini 均可用）
              </button>
              <button
                onClick={() => {
                  setAiMode("image");
                  setAiError(null);
                }}
                className={`px-3 py-1.5 rounded-xl text-xs font-medium cursor-pointer ${
                  aiMode === "image" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                }`}
              >
                上传课表截图（支持 DeepSeek-V4.1-Flash / Gemini）
              </button>
            </div>

            {aiError && (
              <div className="rounded-xl bg-rose-50 border border-rose-200 px-3.5 py-2.5 text-xs text-rose-700">
                {aiError}
              </div>
            )}

            {aiMode === "text" ? (
              <div className="space-y-3">
                <textarea
                  rows={5}
                  value={aiText}
                  onChange={(e) => setAiText(e.target.value)}
                  placeholder="直接从学校教务系统全选复制你的课表文字粘贴到这里，例如：&#10;周一 1-2节 高等数学 张老师 教A302 1-16周&#10;周三 3-4节 大学英语 李老师 外语楼201 1-16周..."
                  className="w-full rounded-xl border border-slate-200 p-3 text-sm"
                />
                <button
                  onClick={handleAIParseText}
                  disabled={aiParsing || !aiText.trim()}
                  className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
                >
                  {aiParsing ? "AI 正在解析..." : "开始识别"}
                </button>
              </div>
            ) : (
              <label className="block rounded-2xl border-2 border-dashed border-slate-300 p-8 text-center cursor-pointer hover:border-indigo-400 transition">
                <ImagePlus className="w-8 h-8 text-indigo-500 mx-auto mb-2" />
                <div className="text-sm font-medium text-slate-700">
                  {aiParsing ? "正在上传并让多模态 AI 识图..." : "点击选择一张教务课表截图"}
                </div>
                <div className="text-xs text-slate-400 mt-1">支持 PNG / JPG，兼容 DeepSeek-V4.1-Flash (deepseek-flash) 与 Google Gemini</div>
                <input type="file" accept="image/*" onChange={handleAIImageUpload} className="hidden" />
              </label>
            )}

            {/* 解析出的候选课程预览 */}
            {draftCourses.length > 0 && (
              <div className="space-y-2.5 pt-2 border-t border-slate-100">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-700">
                    识别出 {draftCourses.length} 门课程（核对无误后点击导入）：
                  </span>
                </div>
                <div className="space-y-2 max-h-56 overflow-y-auto">
                  {draftCourses.map((c, i) => (
                    <div
                      key={i}
                      className="rounded-xl bg-slate-50 border border-slate-200 px-3 py-2 text-xs flex items-center justify-between gap-2"
                    >
                      <div>
                        <span className="font-semibold text-slate-900">{c.name}</span>
                        <span className="text-slate-500 ml-2">
                          {WEEKDAYS.find((w) => w.num === c.day_of_week)?.label} {c.start_time}-{c.end_time} ·{" "}
                          {c.location || "教室未填"} · {c.start_week}-{c.end_week}周
                        </span>
                      </div>
                      <button
                        onClick={() => setDraftCourses((prev) => prev.filter((_, idx) => idx !== i))}
                        className="text-rose-500 hover:underline shrink-0 cursor-pointer"
                      >
                        移除
                      </button>
                    </div>
                  ))}
                </div>
                <div className="flex justify-end">
                  <button
                    onClick={handleConfirmBatchImport}
                    className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-sm font-medium hover:bg-emerald-700 cursor-pointer"
                  >
                    确认全部导入日程表
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* 6. 新增 / 编辑日程弹窗（支持年月日 + 时分设置） */}
      {showEventModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">
                {editingEvent ? "编辑日程" : "新增日程到日程表"}
              </h3>
              <button
                onClick={() => setShowEventModal(false)}
                className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3 text-sm">
              <input
                type="text"
                placeholder="日程名称（如：第三次上机测验、元旦晚会二审）"
                value={evTitle}
                onChange={(e) => setEvTitle(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />
              <div className="grid grid-cols-2 gap-2.5">
                <select
                  value={evCategory}
                  onChange={(e) => setEvCategory(e.target.value as EventCategory)}
                  className="rounded-xl border border-slate-200 px-3 py-2 bg-white"
                >
                  <option value="competition">竞赛</option>
                  <option value="exam">考试</option>
                  <option value="policy">政策手续</option>
                  <option value="homework">作业</option>
                  <option value="personal">个人日程</option>
                </select>
                <select
                  value={evPriority}
                  onChange={(e) => setEvPriority(e.target.value as EventPriority)}
                  className="rounded-xl border border-slate-200 px-3 py-2 bg-white"
                >
                  <option value="high">高优先级</option>
                  <option value="medium">普通</option>
                  <option value="low">低优先级</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-2.5">
                <label className="block text-xs text-slate-500">
                  日期（年-月-日）
                  <input
                    type="date"
                    value={evDatePart}
                    onChange={(e) => setEvDatePart(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
                <label className="block text-xs text-slate-500">
                  <span className="flex items-center justify-between">
                    <span>时间（时:分，选填）</span>
                    {evTimePart && (
                      <button
                        type="button"
                        onClick={() => setEvTimePart("")}
                        className="text-[11px] text-indigo-600 hover:underline cursor-pointer"
                      >
                        清空
                      </button>
                    )}
                  </span>
                  <input
                    type="time"
                    value={evTimePart}
                    onChange={(e) => setEvTimePart(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
              </div>
              <textarea
                rows={3}
                placeholder="补充地点、携带材料或注意事项（选填）"
                value={evDescription}
                onChange={(e) => setEvDescription(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />
            </div>

            <div className="flex justify-end gap-2">
              <button
                onClick={() => setShowEventModal(false)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-sm cursor-pointer"
              >
                取消
              </button>
              <button
                onClick={handleSaveEvent}
                disabled={!evTitle.trim() || !evDatePart}
                className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-sm font-medium hover:bg-emerald-700 disabled:opacity-50 cursor-pointer"
              >
                {editingEvent ? "保存修改" : "保存日程"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/** 单个日程事件卡片子组件（与课程卡片区分样式，支持勾选完成、编辑时分和删除） */
function EventScheduleCard({
  event,
  onToggle,
  onEdit,
  onDelete,
  compact = false,
}: {
  event: EventItem;
  onToggle: (id: number) => void;
  onEdit: (ev: EventItem) => void;
  onDelete: (id: number) => void;
  compact?: boolean;
}) {
  const isDone = event.status === "done";
  const catMeta = EVENT_CATEGORY_META[event.category] || {
    label: event.category,
    badgeCls: "bg-slate-100 text-slate-600",
  };
  return (
    <div
      className={`rounded-xl p-2.5 border transition group relative ${
        isDone
          ? "border-slate-200 bg-slate-50/70 opacity-60"
          : "border-amber-200/80 bg-amber-50/45 hover:bg-amber-50/80"
      }`}
    >
      <div className="flex items-start gap-1.5">
        <button
          type="button"
          onClick={() => onToggle(event.id)}
          className="mt-0.5 text-slate-400 hover:text-emerald-600 cursor-pointer shrink-0"
          title={isDone ? "标为待办" : "标为已完成"}
        >
          {isDone ? <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> : <Circle className="w-3.5 h-3.5" />}
        </button>
        <div className="min-w-0 flex-1 pr-9">
          <div
            className={`font-semibold break-words ${
              isDone ? "line-through text-slate-500" : "text-slate-900"
            } ${compact ? "text-xs leading-snug" : "text-sm"}`}
          >
            {event.title}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-1 text-[10px]">
            <span className="inline-flex items-center gap-0.5 font-medium text-amber-800">
              <Clock className="w-2.5 h-2.5" />
              {event.event_time ? event.event_time : "全天日程"}
            </span>
            <span className={`px-1.5 py-0.5 rounded-full font-medium ${catMeta.badgeCls}`}>{catMeta.label}</span>
            {event.priority === "high" && !isDone && (
              <span className="px-1.5 py-0.5 rounded-full bg-rose-50 text-rose-600 font-medium">高优</span>
            )}
          </div>
          {event.description && (
            <div className="text-[11px] text-slate-500 mt-1 line-clamp-2">{event.description}</div>
          )}
        </div>
      </div>

      <div className="opacity-100 md:opacity-0 md:group-hover:opacity-100 absolute top-1.5 right-1.5 flex items-center gap-0.5 transition">
        <button
          type="button"
          onClick={() => onEdit(event)}
          className="p-1 rounded-md text-slate-400 hover:text-indigo-600 hover:bg-indigo-50 cursor-pointer"
          title="编辑日期或时分"
        >
          <Pencil className="w-3 h-3" />
        </button>
        <button
          type="button"
          onClick={() => onDelete(event.id)}
          className="p-1 rounded-md text-slate-400 hover:text-rose-600 hover:bg-rose-50 cursor-pointer"
          title="删除日程"
        >
          <Trash2 className="w-3 h-3" />
        </button>
      </div>
    </div>
  );
}

/** 单个课程卡片子组件（供桌面周视图与手机日视图复用） */
function CourseCard({
  course,
  onDelete,
  compact = false,
}: {
  course: Course;
  onDelete: (id: number) => void;
  compact?: boolean;
}) {
  return (
    <div
      className="rounded-xl p-2.5 border border-slate-200/70 bg-slate-50/70 hover:bg-white transition group relative"
      style={{ borderLeftWidth: "4px", borderLeftColor: course.color || "#4F46E5" }}
    >
      <button
        onClick={() => onDelete(course.id)}
        className="opacity-0 group-hover:opacity-100 absolute top-2 right-2 p-1 rounded-md text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition cursor-pointer"
        title="删除此课程"
      >
        <Trash2 className="w-3.5 h-3.5" />
      </button>
      <div className={`font-semibold text-slate-900 pr-5 ${compact ? "text-xs leading-snug" : "text-sm"}`}>
        {course.name}
      </div>
      <div className="text-[11px] text-slate-500 mt-1 space-y-0.5">
        <div>
          {course.start_time}-{course.end_time} {course.period_label ? `(${course.period_label})` : ""}
        </div>
        {course.location && (
          <div className="flex items-center gap-1 truncate">
            <MapPin className="w-3 h-3 shrink-0" />
            <span className="truncate">{course.location}</span>
          </div>
        )}
        {course.teacher && (
          <div className="flex items-center gap-1 truncate">
            <User className="w-3 h-3 shrink-0" />
            <span className="truncate">{course.teacher}</span>
          </div>
        )}
        <div className="text-[10px] text-slate-400">
          {course.start_week}-{course.end_week}周
          {course.week_type === "odd" ? " · 单周" : course.week_type === "even" ? " · 双周" : ""}
        </div>
      </div>
    </div>
  );
}
