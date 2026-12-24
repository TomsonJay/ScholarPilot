"""学习画布模块化兼容与 FSRS 防遗忘调度单元测试。"""

import json
import unittest

from tests._test_env import IsolatedTestEnv


class TestStudioAndFSRS(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.env = IsolatedTestEnv().setup()

    def tearDown(self) -> None:
        self.env.teardown()

    def test_fsrs_schedule_ratings(self) -> None:
        from app.fsrs_lite import schedule_next_review

        r1 = schedule_next_review(rating=1, stability=4.0, reps=2, lapses=0)
        self.assertEqual(r1["interval_days"], 0)
        self.assertEqual(r1["lapses"], 1)

        r3 = schedule_next_review(rating=3, stability=1.0, reps=0, lapses=0)
        self.assertEqual(r3["interval_days"], 4)

        r4 = schedule_next_review(rating=4, stability=1.0, reps=0, lapses=0)
        self.assertEqual(r4["interval_days"], 9)

    def test_studio_facade_and_parser(self) -> None:
        import app.studio as studio_pkg
        import app.studio_engine as facade

        for sym in (
            "ATOM_TYPES",
            "parse_sections_from_text",
            "compile_new_studio_tool",
            "evaluate_and_submit_exam",
            "seed_default_studio_data",
        ):
            self.assertIs(getattr(facade, sym), getattr(studio_pkg, sym))

        parsed = facade.parse_sections_from_text("四级模考：10道单选，5道判断，45分钟，710分制，模拟考")
        self.assertEqual(parsed["examMode"], "exam")
        self.assertEqual(parsed["scoreScale"], 710)
        self.assertEqual(parsed["passScore"], 425)
        self.assertEqual(parsed["timerSeconds"], 45 * 60)
        self.assertEqual(len(parsed["sections"]), 2)

    async def test_compile_and_grade_710_scale(self) -> None:
        from app.database import db_session
        from app.studio_engine import compile_new_studio_tool, evaluate_and_submit_exam

        with db_session() as conn:
            tool_id = await compile_new_studio_tool(conn, "英语小测：2道单选，710分制，模拟考")
            items = conn.execute(
                "SELECT id, content_json FROM studio_items WHERE tool_id = ? ORDER BY global_index ASC",
                (tool_id,),
            ).fetchall()
            # 第 1 题答对，第 2 题答错 -> 原始分一半 -> 710 分制折合 355.0
            c0 = json.loads(items[0]["content_json"])
            c1 = json.loads(items[1]["content_json"])
            right_idx = int(c0.get("correct_index") or 0)
            wrong_idx = (int(c1.get("correct_index") or 0) + 1) % 4
            conn.execute(
                "UPDATE studio_items SET user_state_json = ? WHERE id = ?",
                (json.dumps({"selectedIdx": right_idx}), items[0]["id"]),
            )
            conn.execute(
                "UPDATE studio_items SET user_state_json = ? WHERE id = ?",
                (json.dumps({"selectedIdx": wrong_idx}), items[1]["id"]),
            )
            report = await evaluate_and_submit_exam(conn, tool_id, elapsed_seconds=120, grade_subjective=False)

        self.assertEqual(report["correct_count"], 1)
        self.assertEqual(report["wrong_count"], 1)
        self.assertEqual(report["scale_max"], 710)
        self.assertEqual(report["scaled_score"], 355.0)
        self.assertFalse(report["passed"])
