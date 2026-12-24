import { useEffect, useState } from "react";
import { FileText, Plus, X } from "lucide-react";
import {
  kinds,
  study,
  upload,
  type Bank,
  type Goal,
  type Overview,
  type Preview,
  type Question,
  type Spec,
} from "../study";

export function GoalForm({
  view,
  goal,
  done,
  cancel,
}: {
  view: Overview;
  goal?: Goal;
  done: (id: number) => void;
  cancel: () => void;
}) {
  const [space, setSpace] = useState(goal?.space_id || 0);
  const [book, setBook] = useState(goal?.syllabus_id || 0);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const chapters = view.books.find((b) => b.id === book)?.chapters || [];
  return (
    <form
      className="sp-panel sp-form"
      onSubmit={async (e) => {
        e.preventDefault();
        if (busy) return;
        setBusy(true);
        const f = new FormData(e.currentTarget);
        try {
          const r = await study<{ id: number }>("/goals", {
            id: goal?.id,
            space_id: space || null,
            name: f.get("name") || "",
            target_date: f.get("date") || "",
            chapter: f.get("chapter"),
            enabled: f.has("enabled"),
            syllabus_id: book > 0 ? book : null,
            book_title: f.get("book_title") || "",
            chapter_list: f.get("chapters") || "",
            node_id: Number(f.get("node")) || null,
            spec: Object.fromEntries(Object.keys(kinds).map((k) => [k, Number(f.get(k))])),
          });
          done(r.id);
        } catch (e) {
          setErr((e as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <div className="sp-between">
        <h2>{goal ? "调整备卷范围" : "添加备考目标"}</h2>
        <button type="button" onClick={cancel} aria-label="关闭">
          <X />
        </button>
      </div>
      <label>
        备考空间
        <select value={space} disabled={!!goal} onChange={(e) => setSpace(Number(e.target.value))}>
          <option value={0}>新建空间</option>
          {view.spaces.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} · #{s.id}
            </option>
          ))}
        </select>
      </label>
      {!space && (
        <div className="sp-grid">
          <label>
            课程名称
            <input name="name" placeholder="例如 计算机网络" required />
          </label>
          <label>
            考试日期（可选）
            <input type="date" name="date" />
          </label>
        </div>
      )}
      <div className="sp-grid">
        <label>
          教材版本
          <select value={book} onChange={(e) => setBook(Number(e.target.value))}>
            <option value={0}>自行指定章节</option>
            <option value={-1}>本地录入教材目录</option>
            {view.books.map((b) => (
              <option key={b.id} value={b.id}>
                {b.book_title} · #{b.id}
              </option>
            ))}
          </select>
        </label>
        <label>
          章节
          <input
            name="chapter"
            list="study-chapter"
            defaultValue={goal?.chapter}
            placeholder="例如 运输层"
            required
            maxLength={80}
          />
          <datalist id="study-chapter">
            {chapters.map((c, i) => (
              <option value={c} key={i} />
            ))}
          </datalist>
        </label>
      </div>
      {book === -1 && (
        <>
          <label>
            书名与版本
            <input name="book_title" required maxLength={100} placeholder="例如 计算机网络 · 第 8 版" />
          </label>
          <label>
            目录，每行一个章节
            <textarea name="chapters" required maxLength={12000} placeholder={"网络层\n运输层\n应用层"} />
          </label>
        </>
      )}
      {!!space && (
        <label>
          关联知识点
          <select name="node" key={space} defaultValue={goal?.node_id || 0}>
            <option value={0}>暂不关联</option>
            {view.nodes
              .filter((n) => n.space_id === space)
              .map((n) => (
                <option key={n.id} value={n.id}>
                  {n.name}
                </option>
              ))}
          </select>
        </label>
      )}
      {!!goal?.total && <p>修改章节或教材会将当前范围的全部题目重新归类，已开考的试卷保持原版本。</p>}
      <p>按你指定的章节收题。目录仅用于划定范围，尚未核对教材正文。</p>
      <label className="sp-check">
        <input type="checkbox" name="enabled" defaultChecked={!!goal?.enabled} /> 开启本地自动备卷，每次最多
        10 道章节练习
      </label>
      <div>
        模拟卷题型分配 <small>全部填 0 可关闭模拟卷</small>
      </div>
      <div className="sp-spec">
        {(Object.keys(kinds) as (keyof Spec)[]).map((k) => (
          <label key={k}>
            {kinds[k]}
            <input
              type="number"
              name={k}
              min="0"
              max="100"
              defaultValue={goal?.spec[k] ?? (k === "choice" ? 16 : 2)}
            />
          </label>
        ))}
      </div>
      {err && <div role="alert">{err}</div>}
      <button className="sp-primary" disabled={busy}>
        保存目标
      </button>
    </form>
  );
}

function ReviewRow({ it, refresh }: { it: Question; refresh?: () => void }) {
  const c = it.content;
  const pending = it.conflict || c.answer_status !== "verified";
  const [err, setErr] = useState("");
  return (
    <details className="sp-q">
      <summary>
        <b>{c.source_number}.</b> {c.prompt || "缺少题干"}{" "}
        <span className={pending ? "sp-warning" : "sp-label"}>
          {it.conflict ? "跨卷答案冲突" : pending ? c.review_reason : "已核对"}
          {it.duplicate ? " · 重复" : ""}
        </span>
      </summary>
      {c.figure && <img src={c.figure} alt="原题配图" className="max-h-56" />}
      {c.options?.map((o, i) => (
        <p key={i}>
          {String.fromCharCode(65 + i)}. {o}
        </p>
      ))}
      <p>
        {c.source_page ? "第 " + c.source_page + " 页 · " : ""}第 {c.source_line} 行　原答案{" "}
        {c.source_answers?.join(" / ") || "未标出"}
      </p>
      {c.sources?.map((s, i) => (
        <p key={i}>
          {s.name} · 第 {s.number} 题 {s.page ? "· 第 " + s.page + " 页" : ""}　{s.keys?.join(" / ")}{" "}
          {i > 0 && s.options?.join(" / ")}
        </p>
      ))}
      {!pending && (
        <p>
          当前答案 <b>{c.answer}</b>　{c.confirmed_at ? "本人确认 " + c.confirmed_at : "按原卷核对"}
        </p>
      )}
      {refresh &&
        (c.structural_error ? (
          <p>请补齐原始图文和选项后重新导入。</p>
        ) : (
          <form
            className="sp-review"
            onSubmit={async (e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              try {
                let figure = "";
                const picture = f.get("figure");
                if (picture instanceof File && picture.size) {
                  if (picture.size > 600000) throw Error("图片请控制在 600 KB 以内");
                  figure = await new Promise<string>((resolve, reject) => {
                    const reader = new FileReader();
                    reader.onload = () => resolve(String(reader.result));
                    reader.onerror = () => reject(Error("图片读取失败"));
                    reader.readAsDataURL(picture);
                  });
                }
                await study(
                  "/questions/" + c.bank_id,
                  { figure, answer: f.get("answer"), difficulty: f.get("level"), revision: c.revision },
                  "PUT",
                );
                refresh();
              } catch (e) {
                setErr((e as Error).message);
              }
            }}
          >
            {c.needs_figure && (
              <label>
                补充原题配图（PNG 或 JPEG，600 KB 以内）
                <input type="file" name="figure" accept="image/png,image/jpeg" required />
              </label>
            )}
            <input
              name="answer"
              aria-label="正确答案"
              placeholder={it.atomType === "judge" ? "正确或错误" : "字母，如 B 或 AC"}
              required
            />
            <select name="level" aria-label="难度">
              <option>基础</option>
              <option>提高</option>
              <option>综合</option>
            </select>
            <button className="sp-primary">确认答案</button>
            {err && <p role="alert">{err}</p>}
          </form>
        ))}
    </details>
  );
}

export function Materials({
  goal,
  mode,
  refresh,
  done,
}: {
  goal: Goal;
  mode: "import" | "review";
  refresh: () => void;
  done: (msg: string) => void;
}) {
  const [text, setText] = useState(""),
    [keys, setKeys] = useState(""),
    [file, setFile] = useState<File>();
  const [preview, setPreview] = useState<Preview>();
  const [bank, setBank] = useState<Bank>();
  const [all, setAll] = useState(mode === "import");
  const [busy, setBusy] = useState(false),
    [err, setError] = useState("");
  const load = () =>
    study<Bank>("/goals/" + goal.id + "/questions")
      .then(setBank)
      .catch((e) => setError(e.message));
  useEffect(() => {
    if (mode === "review") void load();
  }, [goal.id, mode]);
  async function parse(confirm = false) {
    const body = new FormData();
    if (file) body.set("file", file);
    body.set("text", text);
    body.set("keys", keys);
    setError("");
    setBusy(true);
    try {
      if (confirm && preview) {
        body.set("confirm", preview.token);
        const r = await upload<{ added: number; duplicates: number }>(goal.id, body);
        done(
          "新增 " +
            r.added +
            " 题，重复 " +
            r.duplicates +
            " 题。" +
            (goal.enabled ? "已按目标检查备卷任务。" : "可在调整目标中开启自动备卷。"),
        );
      } else setPreview(await upload<Preview>(goal.id, body));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const items = preview?.items || bank?.items || [];
  const spec = { choice: 0, multi_choice: 0, judge: 0 };
  for (const it of items) if (Object.prototype.hasOwnProperty.call(spec, it.atomType)) spec[it.atomType]++;
  const sampleTotal = spec.choice + spec.multi_choice + spec.judge;
  async function applySample() {
    setBusy(true);
    try {
      await study("/goals", {
        id: goal.id,
        space_id: goal.space_id,
        chapter: goal.chapter,
        enabled: !!goal.enabled,
        node_id: goal.node_id,
        syllabus_id: goal.syllabus_id,
        spec,
      });
      done("已采用样卷题型数量，题库未新增题目。");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const pending = (it: Question) => it.content.answer_status !== "verified" || !!it.conflict;
  const filtered = items
    .filter((it) => all || pending(it))
    .sort((a, b) => Number(pending(b)) - Number(pending(a)));
  return (
    <div className="sp-panel sp-form">
      <div className="sp-between">
        <h2>
          {mode === "import" ? "导入试卷" : "题库核对"} · {goal.chapter}
        </h2>
        <button onClick={() => done("")} aria-label="关闭">
          <X />
        </button>
      </div>
      {mode === "import" && !preview && (
        <>
          {file && (
            <p>
              本次文件为 {file.name}{" "}
              <button className="sp-link" onClick={() => setFile(undefined)}>
                移除
              </button>
            </p>
          )}
          <p>只在本机整理。每题以题号起行，选项和答案分行。图示和未读页需要人工复核。</p>
          <label>
            上传文本型 PDF、DOCX、TXT 或试卷包
            <input
              type="file"
              accept=".txt,.md,.pdf,.docx,.json"
              onChange={(e) => setFile(e.target.files?.[0])}
            />
          </label>
          <label>
            或粘贴原文
            <textarea
              rows={5}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={"1. UDP 首部有多少字节？\nA. 4\nB. 8\n答案：B"}
            />
          </label>
          <label>
            配套答案（可选）
            <textarea
              rows={2}
              value={keys}
              onChange={(e) => setKeys(e.target.value)}
              placeholder="1. B　2. AC　3. 正确"
            />
          </label>
          <button className="sp-primary" disabled={busy || (!file && !text.trim())} onClick={() => parse()}>
            <FileText size={18} />
            预览导入
          </button>
        </>
      )}
      {preview && (
        <>
          <p>
            已识别 {items.length} 题，完整性待确认。
            {preview.pages
              ? "共 " + preview.pages + " 页，读取 " + (preview.pages - preview.skipped.length) + " 页。"
              : ""}
          </p>
          <strong>
            已核对 {preview.verified}　待核对 {preview.pending}　重复 {preview.duplicates}
          </strong>
          {sampleTotal > 0 && sampleTotal <= 100 && (
            <details>
              <summary>只参考样卷题型</summary>
              <p>
                识别出单选 {spec.choice}、多选 {spec.multi_choice}、判断 {spec.judge}
                。请核对题型后再替换模拟卷的题量设置。不会导入原题。
              </p>
              <button className="sp-secondary" onClick={applySample} disabled={busy}>
                仅采用题型数量
              </button>
            </details>
          )}
          {preview.candidates.length > 0 && (
            <details>
              <summary>匹配的知识点与笔记（仅供参考）</summary>
              {preview.candidates.map((v, i) => (
                <p key={i}>
                  第 {v.number} 题 · {v.name}　{v.notes.join(" / ")}
                </p>
              ))}
            </details>
          )}
          {preview.issues.map((t, i) => (
            <div key={i} role="alert">
              {t}
            </div>
          ))}
          <div className="sp-actions">
            <button className="sp-primary" disabled={busy || !items.length} onClick={() => parse(true)}>
              <Plus size={18} />
              确认导入{preview.skipped.length ? "已识别部分" : ""}
            </button>
            <button onClick={() => setPreview(undefined)}>返回修改</button>
          </div>
        </>
      )}
      {bank && (
        <details>
          <summary>导入记录 · {bank.sources.length} 份</summary>
          {bank.sources.map((s) => (
            <p key={s.id}>
              {s.filename}　{s.created_at}　{JSON.parse(s.report).issues.join(" ")}
            </p>
          ))}
        </details>
      )}
      {(preview || bank) && (
        <>
          <label className="sp-check">
            <input type="checkbox" checked={!all} onChange={() => setAll(!all)} />
            只看待核对（{items.filter(pending).length}）
          </label>
          {filtered.length === 0 && <p>{items.length ? "当前没有待核题。" : "暂无题目。"}</p>}
          <div>
            {filtered.map((it, i) => (
              <ReviewRow
                key={(it.content.bank_id || i) + "-" + it.content.revision}
                it={it}
                refresh={
                  bank
                    ? () => {
                        void load();
                        refresh();
                      }
                    : undefined
                }
              />
            ))}
          </div>
        </>
      )}
      {err && <p role="alert">{err}</p>}
    </div>
  );
}
