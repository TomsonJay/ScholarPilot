import { useEffect, useState } from "react";
import { X } from "lucide-react";
import type { StudioAtomType, StudioFeatures, StudioSection, StudioToolDetail } from "../types";

// 10 种通用交互原子下拉选项
const ATOM_OPTIONS: Array<{ value: StudioAtomType; label: string }> = [
  { value: "choice", label: "单选" },
  { value: "multi_choice", label: "多选" },
  { value: "judge", label: "判断" },
  { value: "blank", label: "填空" },
  { value: "listening", label: "听力" },
  { value: "reading", label: "阅读" },
  { value: "cloze", label: "选词填空" },
  { value: "code", label: "代码" },
  { value: "essay", label: "写作/大题" },
  { value: "flashcard", label: "翻卡" },
];

/**
 * 1. 「📋 题量」组卷配方弹窗：自由增删大题、调整 10 种题型、数量与分值
 */
export function RecipeEditorModal({
  open,
  sections,
  busy,
  confirmLabel = "应用配方",
  onClose,
  onApply,
}: {
  open: boolean;
  sections: StudioSection[];
  busy: boolean;
  confirmLabel?: string;
  onClose: () => void;
  onApply: (payload: { sections?: StudioSection[]; quick_text?: string }) => Promise<void>;
}) {
  const [draft, setDraft] = useState<StudioSection[]>([]);
  const [quickText, setQuickText] = useState("");
  const [errMsg, setErrMsg] = useState("");

  useEffect(() => {
    if (open) {
      setDraft(sections.map((s) => ({ ...s })));
      setQuickText("");
      setErrMsg("");
    }
  }, [open, sections]);

  if (!open) return null;

  const totalQ = draft.reduce((acc, s) => acc + (Number(s.count) || 0), 0);
  const totalPts = draft.reduce((acc, s) => acc + (Number(s.count) || 0) * (Number(s.pointsEach) || 0), 0);

  const handleConfirm = async () => {
    setErrMsg("");
    if (quickText.trim()) {
      await onApply({ quick_text: quickText.trim() });
      return;
    }
    for (const s of draft) {
      if (!s.name.trim()) {
        setErrMsg("大题名称不能为空");
        return;
      }
      if (!Number.isInteger(s.count) || s.count < 1 || s.count > 100) {
        setErrMsg("每类题量须为 1–100 的整数");
        return;
      }
      if (!Number.isInteger(s.pointsEach) || s.pointsEach < 1 || s.pointsEach > 50) {
        setErrMsg("单题分值须为 1–50 的整数");
        return;
      }
    }
    if (totalQ < 1 || totalQ > 200) {
      setErrMsg("整卷总题量须在 1–200 题之间");
      return;
    }
    await onApply({ sections: draft });
  };

  return (
    <div onClick={onClose} className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-xl bg-white rounded-2xl p-5 shadow-2xl border border-slate-200 space-y-3.5 max-h-[86vh] overflow-y-auto"
      >
        <div className="flex items-center justify-between">
          <h3 className="font-bold text-slate-900 text-sm">自定义题量与题型</h3>
          <button type="button" onClick={onClose} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="grid grid-cols-12 gap-2 text-[11px] font-semibold text-slate-400 px-1">
          <span className="col-span-5">大题名称</span>
          <span className="col-span-3">题型</span>
          <span className="col-span-2">题量</span>
          <span className="col-span-2">分值</span>
        </div>

        <div className="space-y-2">
          {draft.map((sec, idx) => (
            <div key={sec.id + idx} className="grid grid-cols-12 gap-2 items-center">
              <input
                type="text"
                value={sec.name}
                onChange={(e) =>
                  setDraft((prev) => prev.map((x, i) => (i === idx ? { ...x, name: e.target.value } : x)))
                }
                className="col-span-5 rounded-xl border border-slate-200 px-2.5 py-1.5 text-xs"
              />
              <select
                value={sec.atomType}
                onChange={(e) =>
                  setDraft((prev) =>
                    prev.map((x, i) => (i === idx ? { ...x, atomType: e.target.value as StudioAtomType } : x))
                  )
                }
                className="col-span-3 rounded-xl border border-slate-200 px-2 py-1.5 text-xs bg-white"
              >
                {ATOM_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
              <input
                type="number"
                min={1}
                max={100}
                value={sec.count}
                onChange={(e) =>
                  setDraft((prev) => prev.map((x, i) => (i === idx ? { ...x, count: Number(e.target.value) } : x)))
                }
                className="col-span-2 rounded-xl border border-slate-200 px-2 py-1.5 text-xs"
              />
              <div className="col-span-2 flex items-center gap-1">
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={sec.pointsEach}
                  onChange={(e) =>
                    setDraft((prev) =>
                      prev.map((x, i) => (i === idx ? { ...x, pointsEach: Number(e.target.value) } : x))
                    )
                  }
                  className="w-full rounded-xl border border-slate-200 px-2 py-1.5 text-xs"
                />
                <button
                  type="button"
                  onClick={() => {
                    if (draft.length <= 1) return;
                    setDraft((prev) => prev.filter((_, i) => i !== idx));
                  }}
                  className="p-1 text-slate-400 hover:text-rose-600 cursor-pointer shrink-0"
                  title="删除"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>

        <div className="flex items-center justify-between pt-1">
          <button
            type="button"
            onClick={() =>
              setDraft((prev) => [
                ...prev,
                {
                  id: `sec_${Date.now()}`,
                  name: `第 ${prev.length + 1} 大题`,
                  atomType: "choice",
                  count: 5,
                  pointsEach: 5,
                },
              ])
            }
            className="px-3 py-1.5 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold cursor-pointer"
          >
            ＋ 加大题
          </button>
          <span className="text-xs font-bold text-slate-700">
            共 {totalQ} 题 · 满分 {totalPts} 分
          </span>
        </div>

        {errMsg && <div className="text-xs font-semibold text-rose-600">{errMsg}</div>}

        <div className="pt-2 border-t border-slate-100 flex gap-2">
          <input
            type="text"
            value={quickText}
            onChange={(e) => setQuickText(e.target.value)}
            placeholder="一句话配题：如 60道单选，40道判断，45分钟"
            className="flex-1 rounded-xl border border-slate-200 px-3 py-1.5 text-xs"
          />
          <button
            type="button"
            disabled={busy}
            onClick={handleConfirm}
            className="px-4 py-1.5 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            {busy ? "生成中..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

/**
 * 2. 共用考试时长选择面板（计时条下方与调整抽屉复用）
 */
export function DurationPickerPanel({
  currentMinutes,
  onSelectMinutes,
}: {
  currentMinutes: number;
  onSelectMinutes: (mins: number) => void;
}) {
  const [customInput, setCustomInput] = useState(String(currentMinutes || 10));
  const [err, setErr] = useState("");

  useEffect(() => {
    setCustomInput(String(currentMinutes || 10));
    setErr("");
  }, [currentMinutes]);

  const handleConfirm = () => {
    const trimmed = customInput.trim();
    if (!/^\d+$/.test(trimmed)) {
      setErr("请输入 1–300 的整数");
      return;
    }
    const val = parseInt(trimmed, 10);
    if (val < 1 || val > 300) {
      setErr("请输入 1–300 的整数");
      return;
    }
    setErr("");
    onSelectMinutes(val);
  };

  return (
    <div className="space-y-2 pt-2 border-t border-dashed border-slate-200">
      <div className="flex flex-wrap gap-1.5">
        {[15, 45, 60, 90, 125].map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => onSelectMinutes(m)}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold border cursor-pointer ${
              currentMinutes === m
                ? "bg-indigo-600 text-white border-indigo-600"
                : "bg-white text-slate-600 border-slate-200 hover:border-indigo-400"
            }`}
          >
            {m} 分钟
          </button>
        ))}
      </div>
      <div className="flex items-center gap-2">
        <input
          type="number"
          min={1}
          max={300}
          value={customInput}
          onChange={(e) => setCustomInput(e.target.value)}
          className="w-28 rounded-xl border border-slate-200 px-2.5 py-1.5 text-xs bg-white"
        />
        <button
          type="button"
          onClick={handleConfirm}
          className="px-3.5 py-1.5 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer"
        >
          确定
        </button>
      </div>
      {err && <div className="text-xs font-semibold text-rose-600">{err}</div>}
    </div>
  );
}

/**
 * 3. 「⚙ 调整」右侧抽屉：考场模式 + 及格线/710分制 + 积木开关 + 自定义时长 + 一句话微调
 */
export function StudioAdjustDrawer({
  open,
  features,
  onClose,
  onToggleFeature,
  onSetMinutes,
  onMutate,
}: {
  open: boolean;
  features: StudioFeatures;
  onClose: () => void;
  onToggleFeature: (key: keyof StudioFeatures, nextVal: unknown) => Promise<void>;
  onSetMinutes: (mins: number) => Promise<void>;
  onMutate: (instruction: string) => Promise<void>;
}) {
  const [cmd, setCmd] = useState("");
  const [passDraft, setPassDraft] = useState(String(features.passScore || 60));

  useEffect(() => {
    setPassDraft(String(features.passScore || 60));
  }, [features.passScore]);

  if (!open) return null;

  const timerOn = (features.timerSeconds || 0) > 0;
  const currentMins = timerOn ? Math.max(1, Math.round(features.timerSeconds / 60)) : 45;
  const examMode = features.examMode === "exam" ? "exam" : "practice";
  const scoreScale = Number(features.scoreScale || 0);

  return (
    <div onClick={onClose} className="fixed inset-0 z-50 bg-slate-900/35 flex justify-end">
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-80 max-w-full h-full bg-white shadow-2xl p-5 flex flex-col gap-3.5 overflow-y-auto"
      >
        <div className="flex items-center justify-between">
          <h3 className="font-bold text-slate-900 text-sm">考场规则与界面积木</h3>
          <button type="button" onClick={onClose} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* 考试模式切换 */}
        <div className="p-2.5 rounded-xl border border-slate-200 space-y-2 text-xs">
          <div className="font-bold text-slate-700">作答模式</div>
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              onClick={() => onToggleFeature("examMode", "exam")}
              className={`py-1.5 rounded-lg font-bold cursor-pointer border ${
                examMode === "exam"
                  ? "bg-indigo-600 text-white border-indigo-600"
                  : "bg-slate-50 text-slate-600 border-slate-200"
              }`}
            >
              模拟考（交卷出分）
            </button>
            <button
              type="button"
              onClick={() => onToggleFeature("examMode", "practice")}
              className={`py-1.5 rounded-lg font-bold cursor-pointer border ${
                examMode === "practice"
                  ? "bg-indigo-600 text-white border-indigo-600"
                  : "bg-slate-50 text-slate-600 border-slate-200"
              }`}
            >
              刷题（即做即判）
            </button>
          </div>
        </div>

        {/* 及格线与分制折算 */}
        <div className="p-2.5 rounded-xl border border-slate-200 space-y-2 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-bold text-slate-700">及格线 / 满分制</span>
            <div className="inline-flex gap-1">
              {[
                { label: "卷面分", val: 0 },
                { label: "710分制", val: 710 },
              ].map((s) => (
                <button
                  key={s.val}
                  type="button"
                  onClick={() => onToggleFeature("scoreScale", s.val)}
                  className={`px-2 py-0.5 rounded-md text-[11px] font-bold cursor-pointer ${
                    scoreScale === s.val ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                  }`}
                >
                  {s.label}
                </button>
              ))}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-slate-500">及格分：</span>
            <input
              type="number"
              min={0}
              max={1000}
              value={passDraft}
              onChange={(e) => setPassDraft(e.target.value)}
              className="w-20 rounded-lg border border-slate-200 px-2 py-1 text-xs"
            />
            <button
              type="button"
              onClick={() => onToggleFeature("passScore", Math.max(0, Math.min(1000, Number(passDraft) || 0)))}
              className="px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 font-semibold cursor-pointer"
            >
              保存
            </button>
          </div>
        </div>

        {/* 倒计时与考场辅助开关 */}
        <div className="space-y-2 text-xs">
          <div className="p-2.5 rounded-xl border border-slate-200 space-y-2">
            <div className="flex items-center justify-between font-semibold text-slate-700">
              <span>倒计时</span>
              <input
                type="checkbox"
                checked={timerOn}
                onChange={() => onToggleFeature("timerSeconds", timerOn ? 0 : 2700)}
                className="w-4 h-4 accent-indigo-600 cursor-pointer"
              />
            </div>
            {timerOn && <DurationPickerPanel currentMinutes={currentMins} onSelectMinutes={onSetMinutes} />}
          </div>

          {[
            { key: "autoNext" as const, label: "客观题选完自动跳下一题", val: features.autoNext },
            { key: "strictListening" as const, label: "严格听力（限播 & 交卷前锁原文）", val: features.strictListening },
            { key: "tts" as const, label: "朗读", val: features.tts },
            { key: "hint" as const, label: "允许查看提示", val: features.hint },
            { key: "photoUpload" as const, label: "手写拍照交卷", val: features.photoUpload },
          ].map((item) => (
            <label
              key={item.key}
              className="flex items-center justify-between p-2.5 rounded-xl border border-slate-200 font-semibold text-slate-700 cursor-pointer"
            >
              <span>{item.label}</span>
              <input
                type="checkbox"
                checked={Boolean(item.val)}
                onChange={() => onToggleFeature(item.key, !item.val)}
                className="w-4 h-4 accent-indigo-600 cursor-pointer"
              />
            </label>
          ))}
        </div>

        <div className="mt-auto space-y-2 pt-3 border-t border-slate-100">
          <input
            type="text"
            value={cmd}
            onChange={(e) => setCmd(e.target.value)}
            placeholder="一句话调整，如：模拟考 45 分钟 90分及格"
            className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
          />
          <button
            type="button"
            onClick={async () => {
              if (!cmd.trim()) return;
              const text = cmd.trim();
              setCmd("");
              await onMutate(text);
            }}
            className="w-full py-2 rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 text-xs font-semibold cursor-pointer"
          >
            应用
          </button>
        </div>
      </div>
    </div>
  );
}

/**
 * 4. 「{ }」蓝图 JSON 弹窗
 */
export function BlueprintJsonModal({
  open,
  tool,
  onClose,
}: {
  open: boolean;
  tool: StudioToolDetail | null;
  onClose: () => void;
}) {
  if (!open || !tool) return null;
  const compact = {
    id: tool.tool_key,
    title: tool.title,
    features: tool.features,
    sections: tool.sections,
    total_slots: tool.items.length,
    loaded_items: tool.items.filter((i) => i.loaded).length,
    exam_submitted: Boolean(tool.exam_state?.submitted),
  };
  const jsonStr = JSON.stringify(compact, null, 2);
  const sizeKb = (new Blob([jsonStr]).size / 1024).toFixed(2);

  return (
    <div onClick={onClose} className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg bg-white rounded-2xl p-5 shadow-2xl border border-slate-200 space-y-2.5"
      >
        <div className="flex items-center justify-between">
          <h3 className="font-bold text-slate-900 text-sm">当前蓝图配方</h3>
          <button type="button" onClick={onClose} className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="text-xs text-slate-500">这份配方决定了整个界面 · {sizeKb} KB</div>
        <pre className="bg-slate-900 text-slate-100 rounded-xl p-3.5 text-xs overflow-auto max-h-96 font-mono leading-relaxed">
          {jsonStr}
        </pre>
      </div>
    </div>
  );
}
