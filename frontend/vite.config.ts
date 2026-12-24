import { existsSync, readFileSync } from "node:fs";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Vite 构建与开发服务器配置
const portFile = new URL("../.scholarpilot-port", import.meta.url);
const apiPort = process.env.SCHOLARPILOT_PORT || (existsSync(portFile) ? readFileSync(portFile,"utf8").trim() : "8765");
export default defineConfig({
  // 启用 React JSX 编译插件与 Tailwind CSS v4 原生 Vite 插件
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // 本地开发模式（npm run dev）下将 /api 请求代理到 FastAPI 后端 8765 端口
    proxy: {
      "/api": {
        target: `http://127.0.0.1:${apiPort}`,
        changeOrigin: true,
      },
    },
  },
});
