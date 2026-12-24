"""安全与鉴权测试：本机识别、口令哈希/限流、Fernet 本地加密、SSRF 防御与脱敏备份。"""

import socket
import sqlite3
import unittest
from unittest.mock import patch

from starlette.requests import Request

from tests._test_env import IsolatedTestEnv


def _make_request(client_ip: str = "127.0.0.1", headers: dict[str, str] | None = None) -> Request:
    raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in (headers or {"host": "127.0.0.1:8765"}).items()]
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/health",
        "headers": raw_headers,
        "client": (client_ip, 50000),
        "scheme": "http",
    }
    return Request(scope)


class TestSecurityAndAuth(unittest.TestCase):
    def setUp(self) -> None:
        self.env = IsolatedTestEnv().setup()

    def tearDown(self) -> None:
        self.env.teardown()

    def test_is_local_direct_blocks_proxy_headers(self) -> None:
        from app.auth import is_local_direct

        self.assertTrue(is_local_direct(_make_request("127.0.0.1", {"host": "127.0.0.1:8765"})))
        self.assertFalse(
            is_local_direct(
                _make_request("127.0.0.1", {"host": "127.0.0.1:8765", "cf-connecting-ip": "1.2.3.4"})
            )
        )
        self.assertFalse(
            is_local_direct(
                _make_request("127.0.0.1", {"host": "demo.trycloudflare.com", "x-forwarded-for": "8.8.8.8"})
            )
        )

    def test_password_cookie_and_rate_limiter_cap(self) -> None:
        from app.auth import (
            LoginRateLimiter,
            create_session_token,
            hash_password,
            verify_password,
            verify_session_token,
        )

        h = hash_password("MyPass123!")
        self.assertTrue(verify_password("MyPass123!", h))
        self.assertFalse(verify_password("wrong", h))

        tok = create_session_token("sec_a", ttl_seconds=60)
        self.assertTrue(verify_session_token(tok, "sec_a"))
        self.assertFalse(verify_session_token(tok, "sec_b"))

        limiter = LoginRateLimiter()
        for _ in range(5):
            limiter.record_failure("9.9.9.9")
        blocked, wait_sec = limiter.is_blocked("9.9.9.9")
        self.assertTrue(blocked)
        self.assertGreater(wait_sec, 0)

        # 验证追踪 IP 上限不会无限增长
        for i in range(2100):
            limiter.record_failure(f"10.0.{i // 256}.{i % 256}")
        self.assertLessEqual(len(limiter._failures), 2000)

    def test_ssrf_guard(self) -> None:
        from app.security import validate_external_url

        for bad in (
            "http://127.0.0.1:8765/api/health",
            "http://localhost/admin",
            "http://192.168.1.10/status",
            "http://169.254.169.254/latest/meta-data",
            "file:///etc/passwd",
        ):
            with self.assertRaises(ValueError):
                validate_external_url(bad)

        fake_public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        with patch("app.security.socket.getaddrinfo", return_value=fake_public):
            self.assertEqual(validate_external_url("https://example.com/news"), "https://example.com/news")

    def test_local_encryption_and_sanitize_backup(self) -> None:
        from app.database import db_session, now_iso
        from app.security import decrypt_secret, encrypt_secret, sanitize_sqlite_backup
        from app.utils import get_app_settings_map, upsert_app_settings

        enc = encrypt_secret("sk-secret-key-999")
        self.assertTrue(enc.startswith("enc:v1:"))
        self.assertEqual(decrypt_secret(enc), "sk-secret-key-999")
        # 历史明文向后兼容透传
        self.assertEqual(decrypt_secret("legacy-plain-key"), "legacy-plain-key")

        ts = now_iso()
        with db_session() as conn:
            upsert_app_settings(conn, {"wecom_corp_secret": "wecom-xyz", "bot_name": "测试助手"}, ts=ts)
            conn.execute(
                """
                INSERT INTO llm_profiles (name, provider, base_url, api_key, model_name, created_at, updated_at)
                VALUES ('DeepSeek', 'deepseek', 'https://api.deepseek.com/v1', ?, 'deepseek-flash', ?, ?)
                """,
                (enc, ts, ts),
            )
            conn.execute(
                """
                INSERT INTO push_channels (name, channel_type, config_json, scenes_json, created_at, updated_at)
                VALUES ('Test', 'pushplus', '{"token":"pp-secret"}', '["digest"]', ?, ?)
                """,
                (ts, ts),
            )
            settings_map = get_app_settings_map(conn)
            self.assertEqual(settings_map["wecom_corp_secret"], "wecom-xyz")

        copy_db = self.env.root / "clean_copy.db"
        src = sqlite3.connect(str(self.env.db_path))
        dst = sqlite3.connect(str(copy_db))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        sanitize_sqlite_backup(copy_db)
        chk = sqlite3.connect(str(copy_db))
        try:
            api_key = chk.execute("SELECT api_key FROM llm_profiles").fetchone()[0]
            sec_val = chk.execute("SELECT value FROM app_settings WHERE key='wecom_corp_secret'").fetchone()[0]
            ch_cfg = chk.execute("SELECT config_json FROM push_channels").fetchone()[0]
        finally:
            chk.close()

        self.assertEqual(api_key, "")
        self.assertEqual(sec_val, "")
        self.assertEqual(ch_cfg, "{}")
