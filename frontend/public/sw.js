/**
 * ScholarPilot 阶段 4 轻量 PWA 离线缓存 Service Worker
 * 核心作用：
 * 1. 让手机在地下室/地铁等断网场景下，仍能秒开已缓存的「今日概览」「课程表」与「记忆闪卡」；
 * 2. 有网时永远优先走最新接口（Network-First），只在网络失败时才回退到本地离线缓存。
 */

const SHELL_CACHE = "sp-shell-v4";
const API_CACHE = "sp-api-v4";
const CACHEABLE_API_PREFIXES = ["/api/dashboard", "/api/flashcards", "/api/schedule", "/api/studio/tools"];

self.addEventListener("install", (event) => {
  // 预缓存 PWA 入口与图标，确保断网也能点开桌面图标
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) => cache.addAll(["/", "/index.html", "/manifest.json", "/icon.svg"])).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  // 激活时清理旧版本缓存，防止占用过多空间
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((k) => k !== SHELL_CACHE && k !== API_CACHE)
          .map((k) => caches.delete(k))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // 1. 对课表/闪卡/驾驶舱接口采用 Network-First，断网时回退缓存并打上自定义头
  if (CACHEABLE_API_PREFIXES.some((prefix) => url.pathname.startsWith(prefix))) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) {
            const cloned = res.clone();
            caches.open(API_CACHE).then((cache) => cache.put(req, cloned));
          }
          return res;
        })
        .catch(async () => {
          const cached = await caches.match(req);
          if (cached) {
            const headers = new Headers(cached.headers);
            headers.set("X-SP-Offline-Cache", "1");
            return new Response(cached.body, { status: cached.status, headers });
          }
          return new Response(JSON.stringify({ detail: "当前处于离线模式且暂无缓存数据" }), {
            status: 503,
            headers: { "Content-Type": "application/json" },
          });
        })
    );
    return;
  }

  // 2. 其他 /api/* 请求直接走网络，不拦截缓存
  if (url.pathname.startsWith("/api/")) return;

  // 3. 静态前端资源与页面导航：网络优先，断网时回退缓存的 index.html 或静态资源
  event.respondWith(
    fetch(req)
      .then((res) => {
        if (res.ok) {
          const cloned = res.clone();
          caches.open(SHELL_CACHE).then((cache) => cache.put(req, cloned));
        }
        return res;
      })
      .catch(async () => {
        const cached = await caches.match(req);
        if (cached) return cached;
        if (req.mode === "navigate") {
          const shell = await caches.match("/index.html");
          if (shell) return shell;
        }
        return new Response("Offline", { status: 503 });
      })
  );
});
