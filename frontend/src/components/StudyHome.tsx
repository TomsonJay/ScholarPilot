import { useEffect, useState } from "react";
import { ArrowRight, CalendarDays, Clock3, BookOpen, ChevronRight } from "lucide-react";
import { action, study, type Overview } from "../study";
import type { DashboardData, TabKey } from "../types";

export function Cat() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 96 82"
      className="sp-cat"
      fill="none"
      stroke="#245688"
      strokeWidth="3"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path
        d="M14 53C3 35 18 32 17 14Q17 5 35 21Q47 18 60 21Q75 4 77 14L79 34Q90 51 72 62H24Z"
        fill="white"
      />
      <path d="M35 22Q40 34 49 23M50 22Q56 31 59 21" fill="#acd7ff" stroke="#acd7ff" />
      <path d="M29 40v3m36-3v3M41 45q3 6 6 0q3 6 6 0M19 45l-11-3m11 7L8 51m68-6 11-3m-11 7 11 2" />
      <path d="M12 56q18-3 35 6q17-9 35-6l-3 17q-16-2-32 4q-16-6-32-4z" fill="#b6dcff" />
      <path d="M47 62v14M22 57q6-10 12 0q-5 7-12 0m38 0q6-10 12 0q-5 7-12 0" fill="white" />
    </svg>
  );
}

export function StudyHome({
  d,
  greeting,
  open,
  navigate,
}: {
  d: DashboardData;
  greeting: string;
  open: (tid?: number) => void;
  navigate: (tab: TabKey) => void;
}) {
  const [view, setView] = useState<Overview>();
  const [error, setError] = useState(false);
  useEffect(() => {
    let alive = true;
    const load = () =>
      study<Overview>()
        .then((r) => {
          if (alive) {
            setView(r);
            setError(false);
          }
        })
        .catch(() => {
          if (alive) setError(true);
        });
    void load();
    const timer = setInterval(load, 15000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);
  const p = view?.papers[0];
  const g = view?.goals.find((o) => o.id === p?.goal_id) || view?.goals[0];
  const course = d.today_courses
    .filter((c) => c.time_status !== "finished")
    .sort((a, b) => a.start_time.localeCompare(b.start_time))[0];
  const ev = [...d.upcoming_events, ...(d.today_events || [])]
    .filter((e) => e.status === "todo")
    .sort((a, b) => a.event_date.localeCompare(b.event_date))[0];
  const tasks = [
    ...(course
      ? [
          {
            time: d.today_date + " " + course.start_time,
            meta: course.start_time + "  " + course.location,
            label: course.time_status === "ongoing" ? "正在上课" : "下一节课",
            title: course.name,
            tab: "schedule" as const,
            icon: CalendarDays,
          },
        ]
      : []),
    ...(ev
      ? [
          {
            time: ev.event_date,
            meta: ev.event_date.slice(5, 16),
            label: ev.days_left < 0 ? "已过期" : "最近截止",
            title: ev.title,
            tab: "events" as const,
            icon: Clock3,
          },
        ]
      : []),
  ].sort((a, b) => a.time.localeCompare(b.time));
  return (
    <div className="sp">
      <div className="sp-welcome">
        <div>
          <div className="sp-meta">
            {d.today_date}　{d.weekday_cn}　·　第 {d.current_week} 周
          </div>
          <h1>{greeting}，今天从这里开始</h1>
        </div>
        <button
          className="sp-link"
          onClick={() => document.querySelector<HTMLTextAreaElement>("main textarea")?.focus()}
        >
          随手记 <ArrowRight size={16} />
        </button>
      </div>
      {tasks.length > 0 && (
        <div className="sp-time">
          {tasks.map((t) => (
            <button key={t.tab} onClick={() => navigate(t.tab)}>
              <t.icon size={22} />
              <span>
                <small>
                  {t.label}　{t.meta}
                </small>
                <strong>{t.title}</strong>
              </span>
              <ChevronRight size={18} />
            </button>
          ))}
        </div>
      )}
      <section className="sp-hero">
        <div>
          <div className="sp-label">
            <BookOpen size={18} />
            {p?.state === "active" ? "继续作答" : p ? "已备好" : "今日学习"}
          </div>
          <h2>{error ? "暂时读不到备卷进度" : p?.title || g?.name || "准备第一份章节练习"}</h2>
          <p>
            {error
              ? "请检查本机服务连接。"
              : p
                ? g?.name + "　·　已答 " + p.answered + " / " + p.total + " 题"
                : g
                  ? g.chapter + "　·　" + g.total + " 题，" + g.pending + " 题待核对"
                  : "导入自己的试卷，或用自制的运输层样卷走一遍流程。"}
          </p>
          <button className="sp-primary" onClick={() => open(error ? undefined : p?.tool_id)}>
            {action(error ? undefined : p)} <ArrowRight size={18} />
          </button>
        </div>
        <Cat />
      </section>
    </div>
  );
}
