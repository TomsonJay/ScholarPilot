"""大模型重试/备胎接力、SSE 流式解析与机器人 2 步 ReAct 测试（Mock HTTP 无外部联网）。"""

import json
import unittest
from unittest.mock import patch

import httpx

from tests._test_env import IsolatedTestEnv


class TestLLMAndBot(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.env = IsolatedTestEnv().setup()

    def tearDown(self) -> None:
        self.env.teardown()

    async def test_retry_and_fallback_profile(self) -> None:
        from app.llm_client import call_llm

        call_urls: list[str] = []

        class _FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, headers=None, json=None):
                call_urls.append(url)
                # 主模型第 1 次 429 限流，第 2 次依然 503，随后验证重试后成功；第二组测试备胎切换
                if "primary.invalid" in url:
                    return httpx.Response(401, json={"error": {"message": "bad key"}}, request=httpx.Request("POST", url))
                if len(call_urls) == 1:
                    return httpx.Response(429, json={"error": {"message": "rate limit"}}, request=httpx.Request("POST", url))
                return httpx.Response(
                    200,
                    json={
                        "choices": [{"message": {"content": "OK_RETRY"}}],
                        "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
                    },
                    request=httpx.Request("POST", url),
                )

        p_retry = {
            "id": 1,
            "name": "RetryModel",
            "provider": "openai_compatible",
            "base_url": "https://retry.example/v1",
            "api_key": "k1",
            "model_name": "m1",
            "supports_vision": 0,
        }
        with patch("app.llm_client._RETRY_BACKOFF_SECONDS", (0.01, 0.01)), patch(
            "app.llm_client.httpx.AsyncClient", _FakeClient
        ):
            res = await call_llm(p_retry, "sys", "hi")
            self.assertEqual(res, "OK_RETRY")
            self.assertEqual(len(call_urls), 2)

            call_urls.clear()
            p_bad = {
                "id": 2,
                "name": "BadPrimary",
                "provider": "openai_compatible",
                "base_url": "https://primary.invalid/v1",
                "api_key": "k_bad",
                "model_name": "m_bad",
                "supports_vision": 0,
            }
            p_backup = {
                "id": 3,
                "name": "GoodBackup",
                "provider": "openai_compatible",
                "base_url": "https://backup.example/v1",
                "api_key": "k_ok",
                "model_name": "m_ok",
                "supports_vision": 0,
            }
            res2 = await call_llm(p_bad, "sys", "hi", fallback_profiles=[p_backup])
            self.assertEqual(res2, "OK_RETRY")
            self.assertTrue(any("backup.example" in u for u in call_urls))

    async def test_stream_llm_openai_sse(self) -> None:
        from app.llm_client import stream_llm

        class _FakeStreamResp:
            is_success = True
            status_code = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def aiter_lines(self):
                yield 'data: {"choices":[{"delta":{"content":"你好"}}]}'
                yield 'data: {"choices":[{"delta":{"content":"，解汤姆！"}}],"usage":{"prompt_tokens":4,"completion_tokens":5,"total_tokens":9}}'
                yield "data: [DONE]"

        class _FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            def stream(self, method, url, **kwargs):
                return _FakeStreamResp()

        prof = {
            "id": 1,
            "name": "StreamTest",
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-test",
            "model_name": "deepseek-flash",
        }
        with patch("app.llm_client.httpx.AsyncClient", _FakeClient):
            chunks = [c async for c in stream_llm(prof, "sys", "hi")]
        self.assertEqual("".join(chunks), "你好，解汤姆！")

    async def test_bot_two_step_react(self) -> None:
        from app.bot_brain import handle_bot_message
        from app.database import db_session, now_iso
        from app.search_engine import upsert_search_doc
        from app.security import encrypt_secret

        ts = now_iso()
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO llm_profiles (name, provider, base_url, api_key, model_name, role, is_active, created_at, updated_at)
                VALUES ('MockDS', 'deepseek', 'https://api.deepseek.com/v1', ?, 'deepseek-flash', 'both', 1, ?, ?)
                """,
                (encrypt_secret("sk-mock"), ts, ts),
            )
            fp = self.env.notes_dir / "euler.md"
            fp.write_text("# 欧拉公式\n\ne^(i*pi) + 1 = 0 是数学中最美的恒等式。\n", encoding="utf-8")
            cur = conn.execute(
                """
                INSERT INTO notes (title, file_path, domain_mode, tags_json, summary, subject, created_at, updated_at)
                VALUES ('欧拉公式笔记', ?, 'general', '[]', '欧拉恒等式总结', '高等数学', ?, ?)
                """,
                (str(fp), ts, ts),
            )
            upsert_search_doc(conn, "notes", int(cur.lastrowid), "欧拉公式笔记", "e^(i*pi) + 1 = 0", meta="高等数学")

        round_calls: list[str] = []

        async def _fake_call_llm_with_fallback(profiles, system_prompt, user_prompt, **kwargs):
            round_calls.append(user_prompt)
            if len(round_calls) == 1:
                return json.dumps(
                    {
                        "reply": "我先翻一下你的笔记～",
                        "actions": [{"type": "search_notes", "query": "欧拉公式", "subject": ""}],
                        "need_followup": True,
                    },
                    ensure_ascii=False,
                )
            self.assertIn("欧拉公式笔记", user_prompt)
            return json.dumps(
                {
                    "reply": "翻到你的《欧拉公式笔记》啦：欧拉恒等式就是 e^(i*pi) + 1 = 0！",
                    "actions": [],
                    "need_followup": False,
                },
                ensure_ascii=False,
            )

        with patch("app.bot_brain.call_llm_with_fallback", _fake_call_llm_with_fallback):
            res = await handle_bot_message("test_sess", "web", "帮我查笔记里欧拉公式是什么")

        self.assertEqual(len(round_calls), 2)
        self.assertIn("欧拉恒等式", res["reply"])
        self.assertEqual(res["actions"][0]["type"], "search_notes")
