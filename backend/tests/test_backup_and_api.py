"""FastAPI 全链路 API 冒烟测试：健康检查、搜索重建、脱敏导出、ZIP 安全还原、流式聊天与 CORS。"""

import io
import sqlite3
import unittest
import zipfile

from fastapi.testclient import TestClient

from tests._test_env import IsolatedTestEnv


class TestBackupAndAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.env = IsolatedTestEnv().setup()
        from app.main import app

        self.client = TestClient(app, base_url="http://127.0.0.1")
        self.client._transport.client = ("127.0.0.1", 50001)

    def tearDown(self) -> None:
        self.env.teardown()

    def test_unconfigured_remote_cannot_read_workspace(self):
        from app.main import app
        self.assertEqual(TestClient(app).get("/api/dashboard").status_code, 401)

    def test_local_proxy_cannot_pair_on_behalf_of_another_origin(self):
        for headers in ({"Origin":"https://example.org"}, {"X-Forwarded-For":"192.168.1.3"}):
            r=self.client.post("/api/bot/pair/feishu",headers=headers,json={"action":"start"})
            self.assertEqual(r.status_code,401)

    def test_health_search_and_cors(self) -> None:
        r = self.client.get("/api/health", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")
        self.assertEqual(r.headers.get("access-control-allow-origin"), "http://localhost:5173")

        # 恶意第三方域名不应获得 CORS 允许头
        r_evil = self.client.get("/api/health", headers={"Origin": "https://evil-attacker.example"})
        self.assertEqual(r_evil.status_code, 200)
        self.assertIsNone(r_evil.headers.get("access-control-allow-origin"))

        reb = self.client.post("/api/search/rebuild")
        self.assertEqual(reb.status_code, 200)
        self.assertTrue(reb.json()["ok"])

    def test_sanitized_export_and_safe_restore(self) -> None:
        from app.database import db_session, now_iso
        from app.security import encrypt_secret

        ts = now_iso()
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO llm_profiles (name, provider, base_url, api_key, model_name, created_at, updated_at)
                VALUES ('TestDS', 'deepseek', 'https://api.deepseek.com/v1', ?, 'deepseek-flash', ?, ?)
                """,
                (encrypt_secret("sk-must-be-wiped"), ts, ts),
            )

        # 1. 导出脱敏备份，验证内部数据库 API Key 已被清空
        resp = self.client.get("/api/backup/export?sanitize=1")
        self.assertEqual(resp.status_code, 200)
        zf = zipfile.ZipFile(io.BytesIO(resp.content), "r")
        tmp_check = self.env.root / "verify_sanitized.db"
        tmp_check.write_bytes(zf.read("scholarpilot.db"))
        c = sqlite3.connect(str(tmp_check))
        try:
            k = c.execute("SELECT api_key FROM llm_profiles").fetchone()[0]
        finally:
            c.close()
        self.assertEqual(k, "")

        # 2. 上传损坏的 DB 备份应被拦截
        bad_buf = io.BytesIO()
        with zipfile.ZipFile(bad_buf, "w") as bzf:
            bzf.writestr("scholarpilot.db", b"not-a-sqlite-file")
        r_bad = self.client.post(
            "/api/backup/restore",
            files={"file": ("bad.zip", bad_buf.getvalue(), "application/zip")},
        )
        self.assertEqual(r_bad.status_code, 400)

        # 3. 上传包含 Zip-Slip 路径的合法备份包，应安全还原并忽略越权文件
        good_buf = io.BytesIO()
        with zipfile.ZipFile(good_buf, "w") as gzf:
            gzf.writestr("scholarpilot.db", zf.read("scholarpilot.db"))
            gzf.writestr("notes/ok.md", "# 正常笔记\n\n安全内容")
            gzf.writestr("notes/../../escape.md", "should-be-blocked")
        r_ok = self.client.post(
            "/api/backup/restore",
            files={"file": ("good.zip", good_buf.getvalue(), "application/zip")},
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertTrue((self.env.notes_dir / "ok.md").is_file())
        self.assertFalse((self.env.root / "escape.md").exists())

    def test_bot_stream_endpoint_offline(self) -> None:
        resp = self.client.post("/api/bot/chat/stream", json={"message": "今天有什么课"})
        self.assertEqual(resp.status_code, 200)
        body = resp.text
        self.assertIn("event: status", body)
        self.assertIn("event: delta", body)
        self.assertIn("event: done", body)
