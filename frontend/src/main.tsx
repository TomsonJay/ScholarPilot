import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.tsx";
import "./index.css";

// 挂载 React 根组件到 index.html 的 #root 节点
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>
);

// 阶段 4：注册 PWA 轻量离线缓存 Service Worker（断网时可继续查看缓存的课表与闪卡）
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      // 忽略局域网非 HTTPS 环境下部分浏览器的注册限制，不影响正常使用
    });
  });
}
