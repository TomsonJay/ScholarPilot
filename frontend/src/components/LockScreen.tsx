import { useState, type FormEvent } from "react";
import { Eye, EyeOff, GraduationCap, Lock, ShieldCheck } from "lucide-react";
import { api } from "../api";

interface Props {
  appTitle: string;
  onUnlocked: () => void;
}

/**
 * 外网 / 异机访问锁屏页：
 * 当开启个人访问密码锁且从非本机直连（如手机 5G 外网隧道或局域网其他设备）访问时显示，
 * 解锁成功后写入 30 天有效期的 HttpOnly 会话 Cookie。
 */
export function LockScreen({ appTitle, onUnlocked }: Props) {
  const [password, setPassword] = useState("");
  const [showPwd, setShowPwd] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  // 提交口令进行解锁
  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!password.trim() || submitting) return;
    setSubmitting(true);
    setError("");
    try {
      await api.login(password.trim());
      setPassword("");
      onUnlocked();
    } catch (err) {
      setError(err instanceof Error ? err.message : "解锁失败，请检查口令");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-indigo-50/40 to-sky-50 flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-3xl bg-white border border-slate-200/80 shadow-xl p-6 sm:p-8 space-y-6">
        <div className="flex flex-col items-center text-center space-y-2.5">
          <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-indigo-600 to-sky-500 flex items-center justify-center text-white shadow-md">
            <GraduationCap className="w-7 h-7" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-slate-900">{appTitle || "ScholarPilot 学业副驾驶"}</h1>
            <p className="text-xs text-slate-500 mt-1 flex items-center justify-center gap-1">
              <Lock className="w-3.5 h-3.5 text-indigo-600" />
              个人工作台已启用密码保护，请输入口令进入
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="relative">
            <input
              type={showPwd ? "text" : "password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="输入你在电脑端设置的访问口令"
              autoFocus
              className="w-full rounded-2xl border border-slate-200 bg-slate-50/70 px-4 py-3 pr-11 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:bg-white"
            />
            <button
              type="button"
              onClick={() => setShowPwd((v) => !v)}
              className="absolute right-3 top-1/2 -translate-y-1/2 p-1.5 text-slate-400 hover:text-slate-600 cursor-pointer"
              title={showPwd ? "隐藏口令" : "显示口令"}
            >
              {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>

          {error && (
            <div className="rounded-xl bg-rose-50 border border-rose-200 px-3.5 py-2.5 text-xs text-rose-700 font-medium">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting || !password.trim()}
            className="w-full py-3 rounded-2xl bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold shadow-sm disabled:opacity-50 cursor-pointer transition"
          >
            {submitting ? "正在验证..." : "解锁工作台"}
          </button>
        </form>

        <div className="rounded-2xl bg-slate-50 border border-slate-200/70 p-3.5 text-[11px] text-slate-500 leading-relaxed flex items-start gap-2">
          <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
          <span>
            解锁后本设备 30 天内无需重复输入口令；如果忘记口令，在电脑端直接打开{" "}
            <code className="px-1 py-0.5 rounded bg-white border border-slate-200 text-slate-700">
              127.0.0.1:{window.location.port}
            </code>{" "}
            即可免密进入「设置」重置。
          </span>
        </div>
      </div>
    </div>
  );
}
