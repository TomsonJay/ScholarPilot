import { useEffect, useState } from "react";
import { ArrowRight, BookOpen, CheckCheck, FilePlus2, Plus, Settings2 } from "lucide-react";
import { action, study, upload, type Attempt, type Overview, type Preview } from "../study";
import { Cat } from "../components/StudyHome";
import { GoalForm, Materials } from "../components/StudyMaterials";
import { StudyReader } from "../components/StudyReader";
import { StudioPage } from "./StudioPage";

const states: Record<string, string> = {
  queued: "排队中",
  running: "正在准备",
  done: "已完成",
  review: "待核对",
  failed: "失败",
  cancelled: "已取消",
};
type Mode = "list" | "new" | "edit" | "import" | "review" | "classic";

export function StudyPage({ tid, onDataChanged }: { tid?: number; onDataChanged: () => void }) {
  const [view, setView] = useState<Overview>(),
    [gid, setGid] = useState(0);
  const [attempt, setAttempt] = useState<Attempt>();
  const [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [mode, setMode] = useState<Mode>("list"),
    [busy, setBusy] = useState(false);
  const goal = view?.goals.find((g) => g.id === gid) || view?.goals[0];
  const jobs = view?.jobs.filter((j) => j.goal_id === goal?.id) || [];
  const papers = view?.papers.filter((p) => p.goal_id === goal?.id) || [];
  const history = view?.attempts.filter((h) => h.goal_id === goal?.id) || [];
  const running = !!view?.jobs.some((j) => ["queued", "running"].includes(j.state));
  async function refresh() {
    try {
      setView(await study<Overview>());
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function open(id: number, how: "open" | "history" | "redo" = "open") {
    setBusy(true);
    setError("");
    try {
      const a =
        how === "history"
          ? await study<Attempt>("/attempts/" + id)
          : await study<Attempt>("/papers/" + id + "/open?redo=" + (how === "redo"), {});
      setAttempt(a);
      window.scrollTo(0, 0);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void refresh();
    if (tid) void open(tid);
  }, [tid]);
  useEffect(() => {
    if (!running || attempt) return;
    const t = window.setInterval(refresh, 1300);
    return () => clearInterval(t);
  }, [running, attempt]);
  const change = (m: Mode) => {
    setMode(m);
    setNotice("");
    setError("");
  };
  async function demo() {
    setBusy(true);
    try {
      const resp = await fetch("/transport-demo.txt");
      if (!resp.ok) throw Error("未找到内置样卷");
      const text = await resp.text();
      const existing = view?.goals.find((g) => g.name === "计算机网络（自制样卷）" && g.chapter === "运输层");
      const { id } =
        existing ||
        (await study<{ id: number }>("/goals", {
          name: "计算机网络（自制样卷）",
          chapter: "运输层",
          spec: { choice: 16, multi_choice: 2, judge: 2 },
          enabled: true,
        }));
      const f = new FormData();
      f.set("file", new File([text], "运输层自制样卷.txt"));
      const p = await upload<Preview>(id, f);
      if (p.verified !== 36 || p.pending !== 4 || p.items.length !== 40)
        throw Error("样卷校验失败，未写入题目");
      f.set("confirm", p.token);
      const imported = await upload<{ existing?: boolean }>(id, f);
      setGid(id);
      setNotice(
        imported.existing ? "样卷已在题库中，没有新增题目。" : "自制样卷已导入。36 题已核对，4 题待核对。",
      );
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (attempt)
    return (
      <StudyReader
        initial={attempt}
        changed={onDataChanged}
        back={() => {
          setAttempt(undefined);
          setNotice("");
          void refresh();
        }}
      />
    );
  return (
    <>
      <div className="sp">
        <div className="sp-welcome">
          <h1>学习画布</h1>
          <div className="sp-actions">
            <button
              className={mode !== "classic" ? "sp-secondary" : "sp-link"}
              onClick={() => change("list")}
            >
              本地备卷
            </button>
            <button
              className={mode === "classic" ? "sp-secondary" : "sp-link"}
              onClick={() => change("classic")}
            >
              原画布 · 即兴出题
            </button>
          </div>
        </div>
        {error && (
          <div role="alert">
            {error} <button onClick={refresh}>刷新</button>
          </div>
        )}
        {notice && <div className="sp-feedback ok">{notice}</div>}
        {view && (mode === "new" || mode === "edit") && (
          <GoalForm
            view={view}
            goal={mode === "edit" ? goal : undefined}
            cancel={() => change("list")}
            done={(id) => {
              setGid(id);
              change("list");
              void refresh();
            }}
          />
        )}
        {view && mode === "list" && !goal && (
          <section className="sp-hero">
            <div>
              <div className="sp-label">
                <BookOpen size={18} />
                本地题库
              </div>
              <h2>从一份试卷开始</h2>
              <p>创建备考目标，导入原卷，核对后自动备题。全程无需模型密钥。</p>
              <div className="sp-actions">
                <button className="sp-primary" onClick={() => change("new")}>
                  <Plus size={18} />
                  添加备考目标
                </button>
                <button className="sp-link" disabled={busy} onClick={demo}>
                  导入 40 题样卷并备卷 <ArrowRight size={17} />
                </button>
              </div>
            </div>
            <Cat />
          </section>
        )}
        {goal && mode === "list" && (
          <>
            <div className="sp-actions">
              <select
                aria-label="当前备考目标"
                value={goal.id}
                onChange={(e) => {
                  setGid(Number(e.target.value));
                  setNotice("");
                }}
              >
                {view?.goals.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name} · {g.chapter}　#{g.id}
                  </option>
                ))}
              </select>
              <button className="sp-link" onClick={() => change("edit")}>
                <Settings2 size={17} />
                调整目标
              </button>
              <button className="sp-link" onClick={() => change("new")}>
                <Plus size={17} />
                新目标
              </button>
            </div>
            <section className="sp-panel sp-form">
              <div className="sp-between">
                <h2>{goal.chapter}</h2>
                <small>
                  {goal.target_date || "未设考试日"} · 自动备卷{goal.enabled ? "已开启" : "已关闭"}
                </small>
              </div>
              <div className="sp-actions">
                <button className="sp-secondary" onClick={() => change("import")}>
                  <FilePlus2 size={17} />
                  导入试卷
                </button>
                <button className="sp-link" onClick={() => change("review")}>
                  <CheckCheck size={17} />
                  查看题库 · {goal.pending} 题待核对
                </button>
                <small>
                  已核对 {goal.total - goal.pending} / {goal.total} 题
                </small>
              </div>
            </section>
            <div className="sp-grid">
              {papers.map((p) => (
                <section className="sp-panel sp-card" key={p.tool_id}>
                  <div className="sp-label">{p.state === "active" ? "继续作答" : "已备好"}</div>
                  <h2>{p.title}</h2>
                  <p>
                    共 {p.total} 题　·　已答 {p.answered} 题
                  </p>
                  <button className="sp-primary" disabled={busy} onClick={() => open(p.tool_id)}>
                    {action(p)}
                    <ArrowRight size={17} />
                  </button>
                </section>
              ))}
            </div>
            {!goal.enabled && <p>自动备卷未开启。可以在“调整目标”中启用。</p>}
            <section className="sp-panel">
              <h3>备卷任务</h3>
              {!jobs.length && <p>暂无任务。备卷只使用已核对的本地题目。</p>}
              {jobs.map((j) => (
                <div className="sp-row" key={j.id}>
                  <span>
                    {j.kind === "exam" ? "模拟卷" : "章节练习"}　{states[j.state]}{" "}
                    {j.progress > 0 && j.progress < 100 ? j.progress + "%" : ""}
                    <small>{j.message}</small>
                  </span>
                  {j.state !== "done" && (
                    <button
                      className="sp-link"
                      onClick={async () => {
                        try {
                          await study(
                            "/jobs/" + j.id + (/queued|running/.test(j.state) ? "/cancel" : "/retry"),
                            {},
                          );
                          await refresh();
                        } catch (e) {
                          setError((e as Error).message);
                        }
                      }}
                    >
                      {/queued|running/.test(j.state) ? "取消" : "重试"}
                    </button>
                  )}
                </div>
              ))}
            </section>
            {!!history.length && (
              <section className="sp-panel">
                <h3>历次作答</h3>
                {history.map((h) => (
                  <div key={h.id} className="sp-row">
                    <span>
                      {h.title}　{h.score} / {h.total} 分<small>{h.updated_at}</small>
                    </span>
                    <div className="sp-actions">
                      <button className="sp-link" onClick={() => open(h.id, "history")}>
                        回顾
                      </button>
                      <button className="sp-link" onClick={() => open(h.tool_id, "redo")}>
                        重做原卷
                      </button>
                    </div>
                  </div>
                ))}
              </section>
            )}
            <button className="sp-link" disabled={busy} onClick={demo}>
              导入 40 题样卷并备卷
            </button>
          </>
        )}
        {goal && (mode === "import" || mode === "review") && (
          <Materials
            key={goal.id + "-" + mode}
            mode={mode}
            goal={goal}
            refresh={refresh}
            done={(msg) => {
              change("list");
              setNotice(msg);
              void refresh();
            }}
          />
        )}
      </div>
      {mode === "classic" && <StudioPage onDataChanged={onDataChanged} />}
    </>
  );
}
