import { useEffect, useState } from "react";
import { request } from "../api";

type Refresh = () => unknown;
type Pair = { state: string; code?: string; recipient?: string };
const scenes = { course: "课前", ddl: "截止日期", digest: "早晚报", radar: "情报" };

export function PairControl({ platform, refresh }: { platform: string; refresh: Refresh }) {
  const path = "/api/bot/pair/" + platform;
  const [pair, setPair] = useState<Pair>();
  const [receipt, setReceipt] = useState("");
  const [enabled, setEnabled] = useState<string[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    const load = () =>
      request<Pair>(path)
        .then((r) => {
          if (alive) {
            setPair(r);
            setError("");
          }
        })
        .catch((e) => {
          if (alive) setError(e.message);
        });
    void load();
    const timer = setInterval(load, 2500);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [path]);
  async function change(action: string) {
    try {
      setPair(
        await request<Pair>(path, {
          method: "POST",
          body: JSON.stringify({ action, receipt, scenes: enabled }),
        }),
      );
      setError("");
      setReceipt("");
      refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  const btn = "px-4 min-h-11 rounded-xl bg-[#2364ac] text-white cursor-pointer";
  return (
    <div className="rounded-xl bg-sky-50 p-4 space-y-3 text-sm text-slate-800">
      <b>私聊身份 · {pair?.state === "bound" ? "已确认 " + pair.recipient : "在本机配对"}</b>
      {pair && pair.state !== "bound" && (
        <>
          {pair.code && (
            <p>
              请在 5 分钟内向机器人私发 <strong className="font-mono select-all">{pair.code}</strong>
              。没收到回执时，请检查订阅、可见范围和消息发送权限。
            </p>
          )}
          {pair.state === "received" && (
            <>
              <p>已收到 {pair.recipient} 的私聊。请查看机器人回复的回执。</p>
              <input
                className="border p-2 bg-white rounded-lg w-full"
                placeholder="输入私聊中的 8 位回执"
                value={receipt}
                onChange={(e) => setReceipt(e.target.value)}
              />
              {platform !== "webhook" && (
                <div>
                  选择提醒，留空只聊天
                  <div className="flex flex-wrap gap-3">
                    {Object.entries(scenes).map(([k, v]) => (
                      <label key={k}>
                        <input
                          type="checkbox"
                          checked={enabled.includes(k)}
                          onChange={(e) =>
                            setEnabled(e.target.checked ? [...enabled, k] : enabled.filter((s) => s !== k))
                          }
                        />{" "}
                        {v}
                      </label>
                    ))}
                  </div>
                </div>
              )}
              <button className={btn} onClick={() => change("confirm")}>
                确认本人收到回复
              </button>
            </>
          )}
          <button className="block underline cursor-pointer min-h-11" onClick={() => change("start")}>
            {pair.state === "unbound" ? "生成一次性配对码" : "更换配对码"}
          </button>
        </>
      )}
      {pair?.state === "bound" && (
        <button className="block underline cursor-pointer min-h-11" onClick={() => change("revoke")}>
          解绑并停用提醒
        </button>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}

export function Receipt({
  channel,
  refresh,
}: {
  channel?: { channel_id?: number | null; last_test_ok: boolean; is_enabled: boolean; confirmed_at?: string };
  refresh: Refresh;
}) {
  const [error, setError] = useState("");
  if (!channel?.channel_id) return <p>请先保存提醒渠道。</p>;
  if (channel.confirmed_at) return <p>本人已确认收到 · {channel.is_enabled ? "已启用" : "已暂停"}</p>;
  if (!channel.last_test_ok) return <p>已保存，等待测试。确认收到前暂停推送。</p>;
  return (
    <div className="p-3 rounded-xl bg-sky-50 text-sm">
      平台已接受，请检查接收端。
      <button
        className="underline block cursor-pointer min-h-11"
        onClick={async () => {
          try {
            await request("/api/bot/receipt/" + channel.channel_id, { method: "POST" });
            refresh();
          } catch (e) {
            setError((e as Error).message);
          }
        }}
      >
        我已收到测试消息，启用提醒
      </button>
      {error}
    </div>
  );
}
