import { useEffect, useState } from "react";
import { ArrowLeft, CheckCircle2, ChevronLeft, ChevronRight, List, X } from "lucide-react";
import { api } from "../api";
import { study, kinds, selected, type Attempt } from "../study";

export function StudyReader({
  initial,
  back,
  changed,
}: {
  initial: Attempt;
  back: () => void;
  changed: () => void;
}) {
  const [a, setAttempt] = useState(initial);
  const [pos, setPos] = useState(() =>
    initial.report
      ? 0
      : Math.max(
          0,
          initial.items.findIndex((it) => !selected(it).length),
        ),
  );
  const [busy, setBusy] = useState(false),
    [failed, setFailed] = useState(false),
    [error, setError] = useState("");
  const [drawer, setDrawer] = useState(false),
    [confirm, setConfirm] = useState(false);
  const [draft, setDraft] = useState<number[]>();
  const [feedback, setFeedback] = useState("");
  const it = a.items[pos],
    c = it.content,
    options = it.atom_type === "judge" ? ["正确", "错误"] : c.options || [];
  const checked = draft || selected(it),
    path = "/attempts/" + a.id;
  const answered = a.items.filter((i) => selected(i).length).length;
  const multi = it.atom_type === "multi_choice";
  const dirty = draft !== undefined;
  useEffect(() => {
    if (!dirty && !busy) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, busy]);
  async function save(ids: number[]) {
    if (busy || a.report) return;
    setDraft(ids);
    setBusy(true);
    setError("");
    try {
      const response = await study<Attempt>(
        path,
        {
          version: a.version,
          operation: [a.id, a.version, it.id, ...ids].join("-"),
          item_id: it.id,
          selected: ids,
        },
        "PUT",
      );
      setAttempt(response);
      setFailed(false);
      setDraft(undefined);
    } catch (e) {
      setFailed(true);
      setError(
        "未保存。" +
          ((e as Error).message === "Failed to fetch" ? "请检查本机服务或网络。" : (e as Error).message),
      );
    } finally {
      setBusy(false);
    }
  }
  async function submit() {
    if (busy || dirty) return;
    setBusy(true);
    setError("");
    try {
      setAttempt(await study<Attempt>(path + "/submit?version=" + a.version, {}));
      changed();
      setConfirm(false);
    } catch (e) {
      setError("尚未确认交卷，请重试。" + (e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function go(i: number) {
    if (busy || dirty) return;
    setDrawer(false);
    setConfirm(false);
    setPos(i);
    window.scrollTo(0, 0);
  }
  function pick(i: number) {
    if (a.report || busy || failed) return;
    if (multi) {
      const next = checked.includes(i) ? checked.filter((n) => n !== i) : [...checked, i];
      setDraft(next.length ? next : undefined);
    } else void save([i]);
  }
  const status = it.user_state.gradeStatus;
  return (
    <div className="sp sp-reader" data-unsaved-study={dirty || busy ? "true" : undefined}>
      <div className="sp-between">
        <button
          className="sp-link"
          disabled={busy}
          onClick={() => {
            if (!dirty || window.confirm("本题尚未保存，确定放弃本次修改？")) back();
          }}
        >
          <ArrowLeft size={17} />
          返回备卷
        </button>
        <button className="sp-link sp-numbers" disabled={dirty} onClick={() => setDrawer(true)}>
          <List size={17} />
          题号
        </button>
      </div>
      {a.report && (
        <div className="sp-panel sp-form">
          <div className="sp-between">
            <h2>
              答对 {a.report.correct_count} / {a.items.length} 题
            </h2>
            <strong>
              {a.report.raw_score} / {a.report.full_score} 分
            </strong>
          </div>
          <div className="sp-actions">
            {a.report.wrong_count > 0 && (
              <button
                className="sp-primary"
                onClick={async () => {
                  try {
                    const r = await api.batchStudioWrongsToBook(a.tool_id, a.id);
                    setFeedback("新增 " + r.added_count + " 道错题，跳过 " + r.skipped_count + " 道重复题。");
                  } catch (e) {
                    setError((e as Error).message);
                  }
                }}
              >
                收录错题
              </button>
            )}
            <a href={api.getStudioDocxDownloadUrl(a.tool_id, "answers")}>下载答案</a>
            <a href={api.getStudioPackDownloadUrl(a.tool_id)}>试卷包</a>
          </div>
          {feedback && <p>{feedback}</p>}
        </div>
      )}
      <div className="sp-layout">
        <article className="sp-panel sp-form">
          <div className="sp-between">
            <span className="sp-meta">{a.title}</span>
            <strong>
              {pos + 1} / {a.items.length}
            </strong>
          </div>
          <progress max={a.items.length} value={answered} />
          <small>
            {kinds[it.atom_type]}题 · {a.kind === "exam" ? "交卷后显示答案" : "作答后显示答案"} ·{" "}
            {a.report
              ? "已交卷"
              : busy
                ? "正在保存"
                : dirty
                  ? "未保存"
                  : selected(it).length
                    ? "已保存到本机"
                    : "尚未作答"}
          </small>
          <h2 className="sp-stem">{c.prompt}</h2>
          {c.figure && <img className="max-w-full max-h-80 object-contain" src={c.figure} alt="原题配图" />}
          <div className="sp-options">
            {options.map((o, i) => (
              <button
                type="button"
                key={i}
                aria-pressed={checked.includes(i)}
                disabled={!!a.report || busy || failed}
                onClick={() => pick(i)}
              >
                <span>{String.fromCharCode(65 + i)}</span>
                {o}
                {checked.includes(i) && <CheckCircle2 size={19} />}
              </button>
            ))}
          </div>
          {multi && !a.report && dirty && !failed && (
            <button disabled={busy || !checked.length} className="sp-primary" onClick={() => save(checked)}>
              确认多选
            </button>
          )}
          {multi && dirty && !failed && !busy && (
            <button className="sp-link" onClick={() => setDraft(undefined)}>
              取消修改
            </button>
          )}
          {error && (
            <div role="alert">
              {error}{" "}
              {failed && (
                <button className="sp-link" onClick={() => save(checked)}>
                  重试保存
                </button>
              )}
            </div>
          )}
          {!dirty && (status || a.report) && (
            <div className={"sp-feedback " + (status === "correct" ? "ok" : "")}>
              {status === "correct" ? "回答正确" : status === "wrong" ? "回答有误" : "未作答"}　参考答案{" "}
              {c.answer}
            </div>
          )}
          <details className="sp-source" key={it.id}>
            <summary>题目出处{c.answer ? "与答案依据" : ""}</summary>
            {c.sources?.map((s, i) => (
              <p key={i}>
                {s.name} · 第 {s.number} 题　{s.page ? "第 " + s.page + " 页" : "第 " + s.line + " 行"}　
                {s.keys?.join(" / ")}
              </p>
            ))}
            {c.answer && (
              <small>
                {c.confirmed_at ? "本人确认于 " + c.confirmed_at : "按原卷标注核对"} · 题目版本 {c.revision}
              </small>
            )}
          </details>
          <div className="sp-between">
            <button
              className="sp-secondary"
              disabled={pos === 0 || busy || dirty}
              onClick={() => go(pos - 1)}
            >
              <ChevronLeft size={17} />
              上一题
            </button>
            {pos < a.items.length - 1 ? (
              <button className="sp-primary" disabled={busy || dirty} onClick={() => go(pos + 1)}>
                下一题
                <ChevronRight size={17} />
              </button>
            ) : a.report ? (
              <button className="sp-primary" onClick={back}>
                完成回顾
              </button>
            ) : (
              <button className="sp-primary" disabled={busy || dirty} onClick={() => setConfirm(true)}>
                检查交卷
              </button>
            )}
          </div>
          {!a.report && (
            <button className="sp-link" disabled={busy || dirty} onClick={() => setConfirm(!confirm)}>
              {confirm ? "继续作答" : "提前交卷"}
            </button>
          )}
          {confirm && !a.report && (
            <div className="sp-between">
              <span>还有 {a.items.length - answered} 题未答</span>
              <button disabled={busy || dirty} onClick={submit} className="sp-primary">
                确认交卷
              </button>
            </div>
          )}
        </article>
        {drawer && <button className="sp-shade" aria-label="收起题号" onClick={() => setDrawer(false)} />}
        <aside className={"sp-panel sp-aside " + (drawer ? "open" : "")}>
          <div className="sp-between">
            <h3>答题卡</h3>
            <button className="sp-numbers" onClick={() => setDrawer(false)} aria-label="关闭题号">
              <X />
            </button>
          </div>
          <p>
            已答 {answered} 题，共 {a.items.length} 题
          </p>
          <div className="sp-index">
            {a.items.map((q, i) => (
              <button
                key={q.id}
                aria-current={i === pos}
                disabled={dirty || busy}
                onClick={() => go(i)}
                className={
                  q.user_state.gradeStatus === "wrong" ? "wrong" : selected(q).length ? "answered" : ""
                }
              >
                {i + 1}
                {q.user_state.gradeStatus === "wrong" ? "×" : ""}
              </button>
            ))}
          </div>
          <a className="sp-link" href={api.getStudioDocxDownloadUrl(a.tool_id)}>
            下载空白试卷
          </a>
        </aside>
      </div>
    </div>
  );
}
