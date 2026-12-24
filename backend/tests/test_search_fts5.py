"""FTS5 全站全文检索测试：验证超过 200 条历史笔记仍可命中、中文双字切词与特殊符号安全性。"""

import unittest

from tests._test_env import IsolatedTestEnv


class TestSearchFTS5(unittest.TestCase):
    def setUp(self) -> None:
        self.env = IsolatedTestEnv().setup()

    def tearDown(self) -> None:
        self.env.teardown()

    def test_search_past_200_limit_and_chinese_bigrams(self) -> None:
        from app.database import db_session, now_iso
        from app.search_engine import delete_search_doc, global_search, search_notes_for_rag, upsert_search_doc

        ts = now_iso()
        with db_session() as conn:
            # 写入 240 篇笔记，第 1 篇为最老的笔记，突破旧版 200 条截断限制
            for idx in range(240):
                title = "高数拉格朗日中值定理精讲" if idx == 0 else f"常规练习笔记 #{idx}"
                body = "柯西与罗尔定理在闭区间连续条件下的核心推导" if idx == 0 else f"普通内容占位 {idx}"
                fp = self.env.notes_dir / f"note_{idx}.md"
                fp.write_text(f"# {title}\n\n{body}\n", encoding="utf-8")
                cur = conn.execute(
                    """
                    INSERT INTO notes (title, file_path, domain_mode, tags_json, summary, subject, created_at, updated_at)
                    VALUES (?, ?, 'general', '[]', ?, '高等数学', ?, ?)
                    """,
                    (title, str(fp), body[:80], ts, ts),
                )
                upsert_search_doc(conn, "notes", int(cur.lastrowid), title, body, meta="高等数学")

            # 查询第 1 篇最老笔记中的子词“中值定理”
            hits = global_search(conn, "中值定理", scope="notes", limit=10)
            self.assertTrue(any("拉格朗日中值定理" in h["title"] for h in hits))

            # 验证 RAG 笔记检索同样不受 200 条限制
            rag_hits = search_notes_for_rag(conn, "中值定理", subject="高等数学", limit=3)
            self.assertTrue(any("拉格朗日中值定理" in n["title"] for n in rag_hits))

            # 验证特殊符号（C++ / 引号 / 连字符）不会触发 FTS5 语法崩溃
            special_hits = global_search(conn, 'C++ "test-case":1', scope="all", limit=10)
            self.assertIsInstance(special_hits, list)

            # 验证增量删除生效
            first_id = hits[0]["record_id"]
            delete_search_doc(conn, "notes", first_id)
            after_del = global_search(conn, "拉格朗日", scope="notes", limit=10)
            self.assertFalse(any(h["record_id"] == first_id for h in after_del))
