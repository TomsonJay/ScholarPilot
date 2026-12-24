import { useCallback, useEffect, useState } from "react";
import { Loader2, Play, Plus, Plug, Trash2, X } from "lucide-react";
import { api } from "../api";
import type { CustomApiSkill, SkillTestResult } from "../types";

interface Props {
  onToast: (type: "ok" | "err", text: string) => void;
}

/**
 * 阶段 4：乐高 API 技能插槽面板
 * 让用户零代码给 AI 助手安装外部 HTTP 工具（如实时天气、维基百科、自定义 Webhook），支持一键在线试运行。
 */
export function LegoSkillsPanel({ onToast }: Props) {
  const [skills, setSkills] = useState<CustomApiSkill[]>([]);
  const [loading, setLoading] = useState(true);

  // 每个技能对应的在线测试参数值与返回结果
  const [paramValues, setParamValues] = useState<Record<number, Record<string, string>>>({});
  const [testingId, setTestingId] = useState<number | null>(null);
  const [testResults, setTestResults] = useState<Record<number, SkillTestResult>>({});

  // 新建自定义技能弹窗表单
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [method, setMethod] = useState<"GET" | "POST">("GET");
  const [urlTemplate, setUrlTemplate] = useState("");
  const [bodyTemplate, setBodyTemplate] = useState("");
  const [paramName, setParamName] = useState("q");
  const [paramLabel, setParamLabel] = useState("查询参数");
  const [paramDefault, setParamDefault] = useState("");
  const [creating, setCreating] = useState(false);

  const loadSkills = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listSkills();
      setSkills(res.skills);
      // 初始化每个技能测试输入框的默认值
      setParamValues((prev) => {
        const next = { ...prev };
        for (const sk of res.skills) {
          if (!next[sk.id]) {
            const initMap: Record<string, string> = {};
            for (const f of sk.params_schema) {
              initMap[f.name] = f.default || "";
            }
            next[sk.id] = initMap;
          }
        }
        return next;
      });
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "加载乐高技能失败");
    } finally {
      setLoading(false);
    }
  }, [onToast]);

  useEffect(() => {
    loadSkills();
  }, [loadSkills]);

  const handleTest = async (sk: CustomApiSkill) => {
    setTestingId(sk.id);
    try {
      const res = await api.testSkill(sk.id, paramValues[sk.id] || {});
      setTestResults((prev) => ({ ...prev, [sk.id]: res }));
      await loadSkills();
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "试运行失败");
    } finally {
      setTestingId(null);
    }
  };

  const handleCreate = async () => {
    if (!name.trim() || !urlTemplate.trim()) return;
    setCreating(true);
    try {
      const schema = paramName.trim()
        ? [{ name: paramName.trim(), label: paramLabel.trim() || paramName.trim(), default: paramDefault.trim(), required: true }]
        : [];
      await api.createSkill({
        name: name.trim(),
        description: description.trim() || "自定义 HTTP API 技能",
        method,
        url_template: urlTemplate.trim(),
        body_template: method === "POST" ? bodyTemplate : "",
        params_schema: schema,
        is_enabled: true,
      });
      onToast("ok", `已装上新技能「${name.trim()}」，AI 助手聊天时已经认识它啦！`);
      setShowCreate(false);
      setName("");
      setDescription("");
      setUrlTemplate("");
      setBodyTemplate("");
      await loadSkills();
    } catch (err) {
      onToast("err", err instanceof Error ? err.message : "创建技能失败");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* 顶部说明与新建按钮 */}
      <section className="rounded-2xl bg-white border border-slate-200/80 p-5 shadow-2xs flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="space-y-1">
          <h3 className="font-bold text-slate-900 text-sm flex items-center gap-2">
            <Plug className="w-4 h-4 text-indigo-600" /> 乐高 API 技能插槽（零代码给 AI 装装备）
          </h3>
          <p className="text-xs text-slate-500">
            开启的技能会自动挂载到 AI 助手大脑里。比如启用天气技能后，聊天问“明天早八杭州要不要带伞”，AI 就会自己调接口回来答你！
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowCreate(true)}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer shrink-0"
        >
          <Plus className="w-3.5 h-3.5" /> 新建自定义技能
        </button>
      </section>

      {loading ? (
        <div className="py-12 text-center text-xs text-slate-400">正在加载技能积木...</div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {skills.map((sk) => {
            const testRes = testResults[sk.id];
            const curParams = paramValues[sk.id] || {};
            return (
              <div key={sk.id} className="rounded-2xl bg-white border border-slate-200/80 p-4 shadow-2xs space-y-3 flex flex-col">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-bold text-sm text-slate-900">{sk.name}</span>
                      <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-mono">
                        {sk.method} · {sk.skill_key}
                      </span>
                      {sk.is_preset && (
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 font-semibold">
                          内置免 Key
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-500 mt-1">{sk.description}</p>
                  </div>

                  <label className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer shrink-0">
                    <input
                      type="checkbox"
                      checked={sk.is_enabled}
                      onChange={async () => {
                        await api.updateSkill(sk.id, { is_enabled: !sk.is_enabled });
                        await loadSkills();
                      }}
                    />
                    启用
                  </label>
                </div>

                <div className="rounded-xl bg-slate-50 border border-slate-100 px-3 py-2 text-[11px] font-mono text-slate-500 break-all">
                  {sk.url_template}
                </div>

                {/* 参数输入与一键试运行 */}
                <div className="flex flex-wrap items-center gap-2">
                  {sk.params_schema.map((field) => (
                    <input
                      key={field.name}
                      type="text"
                      value={curParams[field.name] ?? ""}
                      onChange={(e) =>
                        setParamValues((prev) => ({
                          ...prev,
                          [sk.id]: { ...(prev[sk.id] || {}), [field.name]: e.target.value },
                        }))
                      }
                      placeholder={`${field.label || field.name}（如 ${field.default}）`}
                      className="flex-1 min-w-[140px] rounded-xl border border-slate-200 px-3 py-1.5 text-xs"
                    />
                  ))}
                  <button
                    type="button"
                    onClick={() => handleTest(sk)}
                    disabled={testingId === sk.id}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-emerald-50 text-emerald-700 hover:bg-emerald-100 text-xs font-semibold cursor-pointer disabled:opacity-50"
                  >
                    {testingId === sk.id ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                    一键试运行
                  </button>
                  {!sk.is_preset && (
                    <button
                      type="button"
                      onClick={async () => {
                        await api.deleteSkill(sk.id);
                        await loadSkills();
                      }}
                      className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 cursor-pointer"
                      title="删除技能"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>

                {/* 试运行结果回显 */}
                {testRes && (
                  <div
                    className={`rounded-xl p-3 text-xs space-y-1 border ${
                      testRes.ok
                        ? "bg-emerald-50/70 border-emerald-200 text-emerald-900"
                        : "bg-rose-50 border-rose-200 text-rose-800"
                    }`}
                  >
                    <div className="font-semibold flex items-center justify-between">
                      <span>{testRes.ok ? "✅ 试运行成功" : "❌ 调用失败"}</span>
                      <span className="text-[11px] font-mono opacity-75">
                        HTTP {testRes.status_code} · {testRes.latency_ms}ms
                      </span>
                    </div>
                    <div className="whitespace-pre-wrap leading-relaxed">
                      {testRes.ok ? testRes.summary : testRes.error}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* 新建自定义技能弹窗 */}
      {showCreate && (
        <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-lg w-full p-5 space-y-3.5 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900 text-sm">🔌 安装自定义乐高 API 技能</h3>
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="space-y-2.5 text-xs">
              <div>
                <label className="font-medium text-slate-700">技能叫什么</label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="例如：GitHub 仓库星标查询"
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">什么时候让 AI 掏出它（用人话描述）</label>
                <input
                  type="text"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="例如：查询开源项目的简介和 Star 数"
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2"
                />
              </div>
              <div className="grid grid-cols-4 gap-2">
                <div>
                  <label className="font-medium text-slate-700">请求方式</label>
                  <select
                    value={method}
                    onChange={(e) => setMethod(e.target.value as "GET" | "POST")}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-2.5 py-2 bg-white"
                  >
                    <option value="GET">GET</option>
                    <option value="POST">POST</option>
                  </select>
                </div>
                <div className="col-span-3">
                  <label className="font-medium text-slate-700">接口网址模板（用 &#123;参数名&#125; 占位）</label>
                  <input
                    type="text"
                    value={urlTemplate}
                    onChange={(e) => setUrlTemplate(e.target.value)}
                    placeholder="https://api.github.com/repos/{repo}"
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 font-mono"
                  />
                </div>
              </div>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="font-medium text-slate-700">参数名</label>
                  <input
                    type="text"
                    value={paramName}
                    onChange={(e) => setParamName(e.target.value)}
                    placeholder="repo"
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 font-mono"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-700">中文标签</label>
                  <input
                    type="text"
                    value={paramLabel}
                    onChange={(e) => setParamLabel(e.target.value)}
                    placeholder="仓库名"
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-700">默认示例值</label>
                  <input
                    type="text"
                    value={paramDefault}
                    onChange={(e) => setParamDefault(e.target.value)}
                    placeholder="tiangolo/fastapi"
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2"
                  />
                </div>
              </div>
              {method === "POST" && (
                <div>
                  <label className="font-medium text-slate-700">POST 请求体模板（JSON）</label>
                  <textarea
                    rows={3}
                    value={bodyTemplate}
                    onChange={(e) => setBodyTemplate(e.target.value)}
                    placeholder='{"query": "{q}"}'
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 font-mono"
                  />
                </div>
              )}
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-xs cursor-pointer"
              >
                取消
              </button>
              <button
                type="button"
                onClick={handleCreate}
                disabled={creating || !name.trim() || !urlTemplate.trim()}
                className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
              >
                {creating ? "安装中..." : "保存并安装技能"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
