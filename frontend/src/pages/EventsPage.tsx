import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Circle, Pencil, Plus, Trash2, X } from "lucide-react";
import { api } from "../api";
import type { EventCategory, EventItem, EventPriority, TabKey } from "../types";

interface Props {
  onDataChanged: () => void;
  onNavigate?: (tab: TabKey) => void;
}

const CATEGORIES: Array<{ value: string; label: string }> = [
  { value: "all", label: "全部分类" },
  { value: "competition", label: "竞赛" },
  { value: "exam", label: "考试" },
  { value: "policy", label: "政策手续" },
  { value: "homework", label: "作业" },
  { value: "personal", label: "个人" },
];

/** 获取本地时区 YYYY-MM-DD 日期字符串（避免凌晨 UTC+8 转 ISO 少一天） */
function getLocalDateString(d = new Date()): string {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

/** 将后端的 event_date（YYYY-MM-DD 或 YYYY-MM-DD HH:MM）拆成独立日期与时分 */
function splitEventDateTime(raw: string): { datePart: string; timePart: string } {
  const text = (raw || "").trim();
  const datePart = text.length >= 10 ? text.slice(0, 10) : getLocalDateString();
  const match = text.slice(10).match(/[ T](\d{1,2}):(\d{2})/);
  const timePart = match ? `${match[1].padStart(2, "0")}:${match[2]}` : "";
  return { datePart, timePart };
}

/** 合并日期与可选时分字符串，作为提交后端的 event_date */
function combineEventDateTime(datePart: string, timePart: string): string {
  const cleanDate = datePart.trim();
  const cleanTime = timePart.trim();
  if (!cleanDate) return "";
  return cleanTime ? `${cleanDate} ${cleanTime}` : cleanDate;
}

export function EventsPage({ onDataChanged, onNavigate }: Props) {
  const [events, setEvents] = useState<EventItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<"all" | "todo" | "done">("todo");
  const [catFilter, setCatFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // 新建 / 编辑重大事件弹窗（拆分为独立日期与可选时、分）
  const [showModal, setShowModal] = useState(false);
  const [editingEvent, setEditingEvent] = useState<EventItem | null>(null);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<EventCategory>("competition");
  const [eventDatePart, setEventDatePart] = useState(() => getLocalDateString());
  const [eventTimePart, setEventTimePart] = useState("");
  const [priority, setPriority] = useState<EventPriority>("high");
  const [description, setDescription] = useState("");

  const loadEvents = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listEvents(statusFilter, catFilter);
      setEvents(res.events);
    } finally {
      setLoading(false);
    }
  }, [statusFilter, catFilter]);

  useEffect(() => {
    loadEvents();
  }, [loadEvents]);

  /** 打开新建弹窗并重置为默认值 */
  const openCreateModal = () => {
    setEditingEvent(null);
    setTitle("");
    setCategory("competition");
    setEventDatePart(getLocalDateString());
    setEventTimePart("");
    setPriority("high");
    setDescription("");
    setShowModal(true);
  };

  /** 打开编辑弹窗，回填原日程的日期与时分 */
  const openEditModal = (ev: EventItem) => {
    const { datePart, timePart } = splitEventDateTime(ev.event_date);
    setEditingEvent(ev);
    setTitle(ev.title);
    setCategory(ev.category);
    setEventDatePart(datePart);
    setEventTimePart(timePart);
    setPriority(ev.priority);
    setDescription(ev.description || "");
    setShowModal(true);
  };

  const handleSave = async () => {
    const combinedDate = combineEventDateTime(eventDatePart, eventTimePart);
    if (!title.trim() || !combinedDate) return;
    setToast(null);
    try {
      if (editingEvent) {
        // 编辑已有日程，支持补充或修改具体时、分
        await api.updateEvent(editingEvent.id, {
          title: title.trim(),
          category,
          event_date: combinedDate,
          priority,
          description: description.trim(),
        });
        setToast({ type: "ok", text: "日程已更新，并已同步到日程表！" });
      } else {
        // 新建日程，后端落库后日程表按周次范围自动呈现
        await api.createEvent({
          title: title.trim(),
          category,
          event_date: combinedDate,
          priority,
          description: description.trim(),
        });
        setToast({ type: "ok", text: "日程已保存，并已自动加入日程表！" });
      }
      setShowModal(false);
      setEditingEvent(null);
      setTitle("");
      setDescription("");
      await loadEvents();
      onDataChanged();
    } catch (err) {
      setToast({ type: "err", text: err instanceof Error ? err.message : "保存日程失败" });
    }
  };

  const handleToggle = async (id: number) => {
    await api.toggleEvent(id);
    await loadEvents();
    onDataChanged();
  };

  const handleDelete = async (id: number) => {
    await api.deleteEvent(id);
    await loadEvents();
    onDataChanged();
  };

  return (
    <div className="space-y-5">
      {/* 1. 顶部筛选栏与新建按钮 */}
      <div className="rounded-2xl bg-white border border-slate-200/80 p-4 flex flex-wrap items-center justify-between gap-3 shadow-2xs">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex bg-slate-100 p-1 rounded-xl text-xs">
            {(
              [
                ["todo", "待办中"],
                ["done", "已完成"],
                ["all", "全部"],
              ] as const
            ).map(([val, label]) => (
              <button
                key={val}
                onClick={() => setStatusFilter(val)}
                className={`px-3 py-1.5 rounded-lg font-medium cursor-pointer ${
                  statusFilter === val ? "bg-white text-indigo-700 shadow-2xs" : "text-slate-600"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap gap-1.5">
            {CATEGORIES.map((c) => (
              <button
                key={c.value}
                onClick={() => setCatFilter(c.value)}
                className={`px-2.5 py-1.5 rounded-xl text-xs cursor-pointer ${
                  catFilter === c.value
                    ? "bg-indigo-600 text-white font-medium"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {c.label}
              </button>
            ))}
          </div>
        </div>

        <button
          onClick={openCreateModal}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 cursor-pointer"
        >
          <Plus className="w-4 h-4" /> 新增重大事件
        </button>
      </div>

      {toast && (
        <div
          className={`px-4 py-3 rounded-xl text-sm flex flex-wrap items-center justify-between gap-2 ${
            toast.type === "ok"
              ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
              : "bg-rose-50 text-rose-800 border border-rose-200"
          }`}
        >
          <span>{toast.text}</span>
          {toast.type === "ok" && onNavigate && (
            <button
              type="button"
              onClick={() => onNavigate("schedule")}
              className="text-xs font-semibold text-indigo-700 hover:underline cursor-pointer"
            >
              去日程表查看 →
            </button>
          )}
        </div>
      )}

      {/* 2. 日程列表 */}
      {loading ? (
        <div className="py-12 text-center text-slate-400 text-sm">正在加载日程...</div>
      ) : events.length === 0 ? (
        <div className="rounded-2xl bg-white border border-dashed border-slate-300 py-14 text-center text-slate-400 text-sm">
          当前筛选下没有日程事件，点右上角新建一个重要截止日期吧！
        </div>
      ) : (
        <div className="space-y-3">
          {events.map((ev) => {
            const catLabel = CATEGORIES.find((c) => c.value === ev.category)?.label || ev.category;
            const badgeStyle =
              ev.urgency === "done"
                ? "bg-slate-100 text-slate-500"
                : ev.urgency === "overdue"
                ? "bg-rose-100 text-rose-700"
                : ev.urgency === "urgent"
                ? "bg-amber-100 text-amber-800"
                : ev.urgency === "soon"
                ? "bg-sky-100 text-sky-700"
                : "bg-indigo-50 text-indigo-700";
            const badgeText =
              ev.status === "done"
                ? "已完成"
                : ev.days_left < 0
                ? `已逾期 ${Math.abs(ev.days_left)} 天`
                : ev.days_left === 0
                ? ev.event_time
                  ? `今天 ${ev.event_time}`
                  : "今天截止！"
                : `还剩 ${ev.days_left} 天`;

            return (
              <div
                key={ev.id}
                className={`rounded-2xl bg-white border border-slate-200/80 p-4 flex items-start justify-between gap-4 shadow-2xs transition ${
                  ev.status === "done" ? "opacity-60" : ""
                }`}
              >
                <div className="flex items-start gap-3 min-w-0">
                  <button
                    onClick={() => handleToggle(ev.id)}
                    className="mt-0.5 text-slate-400 hover:text-emerald-600 cursor-pointer shrink-0"
                  >
                    {ev.status === "done" ? (
                      <CheckCircle2 className="w-5 h-5 text-emerald-600" />
                    ) : (
                      <Circle className="w-5 h-5" />
                    )}
                  </button>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`font-semibold text-sm md:text-base ${
                          ev.status === "done" ? "line-through text-slate-500" : "text-slate-900"
                        }`}
                      >
                        {ev.title}
                      </span>
                      <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                        {catLabel}
                      </span>
                      {ev.priority === "high" && ev.status === "todo" && (
                        <span className="text-[11px] px-2 py-0.5 rounded-full bg-rose-50 text-rose-600 font-medium">
                          高优先
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-slate-500 mt-1">截止时间：{ev.event_date}</div>
                    {ev.description && (
                      <p className="text-xs text-slate-600 mt-1.5 leading-relaxed">{ev.description}</p>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <span className={`text-xs px-3 py-1 rounded-full font-semibold ${badgeStyle}`}>
                    {ev.urgency === "overdue" && <AlertTriangle className="w-3.5 h-3.5 inline mr-1" />}
                    {badgeText}
                  </span>
                  <button
                    onClick={() => openEditModal(ev)}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-indigo-600 hover:bg-indigo-50 cursor-pointer"
                    title="编辑日期、时分或内容"
                  >
                    <Pencil className="w-4 h-4" />
                  </button>
                  <button
                    onClick={() => handleDelete(ev.id)}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 cursor-pointer"
                    title="删除"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* 3. 新建 / 编辑重大事件弹窗 */}
      {showModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">
                {editingEvent ? "编辑日程 / 重大事件" : "新建日程 / 重大事件"}
              </h3>
              <button onClick={() => setShowModal(false)} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3 text-sm">
              <input
                type="text"
                placeholder="事件名称（如：蓝桥杯省赛、奖学金答辩）"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />
              <div className="grid grid-cols-2 gap-2.5">
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value as EventCategory)}
                  className="rounded-xl border border-slate-200 px-3 py-2 bg-white"
                >
                  <option value="competition">竞赛</option>
                  <option value="exam">考试</option>
                  <option value="policy">政策手续</option>
                  <option value="homework">作业</option>
                  <option value="personal">个人</option>
                </select>
                <select
                  value={priority}
                  onChange={(e) => setPriority(e.target.value as EventPriority)}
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
                    value={eventDatePart}
                    onChange={(e) => setEventDatePart(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
                <label className="block text-xs text-slate-500">
                  <span className="flex items-center justify-between">
                    <span>时间（时:分，选填）</span>
                    {eventTimePart && (
                      <button
                        type="button"
                        onClick={() => setEventTimePart("")}
                        className="text-[11px] text-indigo-600 hover:underline cursor-pointer"
                      >
                        清空
                      </button>
                    )}
                  </span>
                  <input
                    type="time"
                    value={eventTimePart}
                    onChange={(e) => setEventTimePart(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </label>
              </div>
              <textarea
                rows={3}
                placeholder="需要准备什么材料或注意事项（选填）"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2"
              />
              <p className="text-[11px] text-slate-400 leading-relaxed">
                保存后会自动同步显示到「日程表」对应周次与日期中；填写具体时、分可按时间排序并在开始前提醒。
              </p>
            </div>

            <div className="flex justify-end gap-2">
              <button
                onClick={() => setShowModal(false)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-sm cursor-pointer"
              >
                取消
              </button>
              <button
                onClick={handleSave}
                disabled={!title.trim() || !eventDatePart}
                className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
              >
                {editingEvent ? "保存修改" : "确认添加"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
