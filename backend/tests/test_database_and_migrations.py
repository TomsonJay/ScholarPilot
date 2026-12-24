"""数据库 WAL 并发模式、busy_timeout、版本化迁移与并发记账测试。"""

import threading
import unittest

from tests._test_env import IsolatedTestEnv


class TestDatabaseAndMigrations(unittest.TestCase):
    def setUp(self) -> None:
        self.env = IsolatedTestEnv().setup()

    def tearDown(self) -> None:
        self.env.teardown()

    def test_wal_busy_timeout_and_migrations(self) -> None:
        from app.database import db_session

        with db_session() as conn:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
            versions = [
                int(r["version"])
                for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version ASC").fetchall()
            ]
            fts_row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='search_fts'"
            ).fetchone()

        self.assertEqual(str(mode).lower(), "wal")
        self.assertGreaterEqual(int(timeout), 15000)
        self.assertEqual(versions, [1, 2, 3, 4, 5])
        self.assertIsNotNone(fts_row)

    def test_concurrent_writes_and_usage_logging(self) -> None:
        from app.database import db_session
        from app.llm_client import _record_usage

        errors: list[Exception] = []

        def _worker(idx: int) -> None:
            try:
                _record_usage("deepseek", "deepseek-flash", 10 + idx, 20, 30 + idx, scene=f"test_{idx}")
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        with db_session() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM llm_usage_logs").fetchone()[0]
        self.assertEqual(cnt, 10)
