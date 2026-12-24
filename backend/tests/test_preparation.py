import io
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from app.answer_rules import answer_known, extract_questions
from app.database import db_session
from app.preparation import claim, execute, work_once
from app.study_bank import parse_material
from fastapi.testclient import TestClient
from tests._test_env import PROJECT_ROOT, IsolatedTestEnv

DEMO = (PROJECT_ROOT / "frontend/public/transport-demo.txt").read_text("utf8")
BASE = "/api/studio/prep"


class StudyTest(unittest.TestCase):
    def setUp(self):
        self.env = IsolatedTestEnv().setup()
        self.addCleanup(self.env.teardown)
        from app.main import app

        self.client = TestClient(app, base_url="http://127.0.0.1")
        self.client._transport.client = ("127.0.0.1", 51000)
        self.goal = {
            "name": "计算机网络",
            "chapter": "运输层",
            "spec": {"choice": 16, "judge": 2, "multi_choice": 2},
            "enabled": True,
        }
        self.gid = self.post("/goals", self.goal)["id"]
        self.url = f"/goals/{self.gid}"
        self.import_url = BASE + self.url + "/import"

    def post(self, path, data=None):
        r = self.client.post(BASE + path, json=data)
        self.assertEqual(r.status_code, 200, r.text[:200])
        return r.json()

    def get(self, path=""):
        r = self.client.get(BASE + path)
        self.assertEqual(r.status_code, 200, r.text[:200])
        return r.json()

    def ingest(self, text=DEMO):
        r = self.client.post(self.import_url, data={"text": text})
        self.assertEqual(r.status_code, 200, r.text[:200])
        preview = r.json()
        result = self.client.post(
            self.import_url, data={"text": text, "confirm": preview["token"]}
        )
        self.assertEqual(result.status_code, 200, result.text[:200])
        return preview, result.json()

    def prepare(self):
        self.ingest()
        self.assertTrue(work_once())
        self.assertTrue(work_once())
        return self.get()["papers"]

    def test_web_paper_lookup_survives_history_reload(self):
        self.prepare()
        with patch("app.bot_brain.has_active_profile", side_effect=AssertionError):
            r = self.client.post("/api/bot/chat", json={"message": "我的备卷"})
        self.assertEqual(r.status_code, 200)
        lookup = r.json()
        self.assertIn("运输层 · 章节练习", lookup["reply"])
        self.assertIn("运输层 · 模拟卷", lookup["reply"])
        history = self.client.get("/api/bot/messages").json()["messages"]
        self.assertEqual([m["role"] for m in history], ["user", "assistant"])
        self.assertEqual(history[0]["content"], "我的备卷")
        self.assertEqual(history[1]["id"], lookup["message_id"])
        self.assertEqual(history[1]["content"], lookup["reply"])
        # A later model call must not include the local list of papers.
        with (
            patch("app.bot_brain.has_active_profile", return_value=True),
            patch("app.bot_brain.select_candidate_profiles", return_value=[{}]),
            patch("app.bot_brain.call_llm_with_fallback", return_value="你好") as model,
        ):
            self.client.post("/api/bot/chat", json={"message": "你好"})
            self.assertNotIn("运输层", model.call_args.kwargs["user_prompt"])

    def test_stream_paper_lookup_without_model(self):
        body = {"message": "已备试卷", "session_id": "stream_test"}
        with patch("app.bot_brain.has_active_profile") as check:
            check.return_value = False
            r = self.client.post("/api/bot/chat/stream", json=body)
            check.assert_not_called()
        frames = [f.splitlines() for f in r.text.split("\n\n") if f]
        data = [(f[0][7:], json.loads(f[1][6:])) for f in frames]
        self.assertEqual(data[-1][0], "done")
        reply = "".join(d["text"] for event, d in data if event == "delta")
        self.assertIn("暂无可练试卷", reply)
        self.assertEqual(data[-1][1]["reply"], reply)
        history = self.client.get("/api/bot/messages?session_id=stream_test").json()
        self.assertEqual([m["content"] for m in history["messages"]], ["已备试卷", reply])
        self.assertEqual(self.client.get("/api/bot/messages").json()["messages"], [])

    def test_40_item_truth_and_duplicate(self):
        p, out = self.ingest()
        self.assertEqual((p["verified"], p["pending"], out["added"]), (36, 4, 40))
        self.assertEqual(self.ingest()[1]["added"], 0)
        truth = (
            (PROJECT_ROOT / "docs/demo/运输层标准答案.txt")
            .read_text("utf8")
            .splitlines()
        )
        items = self.get(self.url + "/questions")["items"]
        self.assertEqual(len(items), 40)
        for i, it in enumerate(items, 1):
            c = it["content"]
            self.assertEqual(c["sources"][0]["number"], i)
            if i <= 36:
                self.assertEqual(c["answer"], truth[i - 1].split(". ")[1])
            else:
                self.assertFalse(answer_known(it["atomType"], c))
        self.assertEqual(items[4]["content"]["correct_index"], 3)
        self.assertEqual(items[32]["content"]["correct_indices"], [0, 1, 3])

    def test_parser_edge_cases_and_multisource(self):
        a = "1. 下面哪项为偶数？\nA. 2\nB. 3\nAnswer: A"
        b = "1. 下面哪项为偶数？\nA. 3\nB. 2\n答案：B"
        self.ingest(a)
        self.assertEqual(self.ingest(b)[1]["added"], 0)
        item = self.get(self.url + "/questions")["items"][0]
        self.assertEqual(len(item["content"]["sources"]), 2)
        self.assertEqual(item["content"]["answer_status"], "verified")
        self.ingest(b[:-1] + "A")
        self.assertEqual(self.get()["goals"][0]["pending"], 1)
        for text in [
            a[:-1] + "E",
            a.replace("B.", "C."),
            a.replace("偶数", "下图"),
            a.replace("B. 3", "B. 2"),
        ]:
            c = parse_material("", b"", text)["items"][0]["content"]
            self.assertEqual(c["answer_status"], "pending")
        self.assertTrue(extract_questions(a.replace("1.", "3."))[1])

    def test_quiz_save_resume_idempotency_and_history(self):
        with patch(
            "app.studio.compiler.call_llm_with_fallback",
            side_effect=AssertionError("network"),
        ) as llm:
            paper, exam = self.prepare()
            self.assertEqual((paper["total"], exam["total"]), (10, 20))
            path = f"/papers/{paper['tool_id']}/open"
            a = self.post(path)
            self.assertEqual(a, self.post(path))
            dest = f"/attempts/{a['id']}"
            item = a["items"][0]
            self.assertNotIn("correct_index", item["content"])
            body = {
                "operation": "op1",
                "version": 0,
                "item_id": item["id"],
                "selected": [0],
            }
            r = self.client.put(BASE + dest, json=body)
            self.assertEqual(r.status_code, 200, r.text[:200])
            self.assertEqual(
                self.client.put(BASE + dest, json=body).json()["version"], 1
            )
            self.assertEqual(
                self.client.put(
                    BASE + dest, json=dict(body, operation="op2")
                ).status_code,
                409,
            )
            self.assertEqual(
                self.post(path)["items"][0]["user_state"]["gradeStatus"], "wrong"
            )
            final = self.post(dest + "/submit?version=1")
            self.assertEqual(final["report"]["wrong_count"], 1)
            self.assertEqual(final, self.post(dest + "/submit?version=1"))
            self.assertEqual(len(self.get()["attempts"]), 1)
            tool = f"/api/studio/tools/{paper['tool_id']}"
            self.assertEqual(
                self.client.post(tool + "/wrongs-to-book").json()["added_count"], 1
            )
            self.assertEqual(
                self.client.post(tool + "/wrongs-to-book").json()["added_count"], 0
            )
            self.assertEqual(self.client.post(tool + "/reset").status_code, 409)
            self.assertNotEqual(a["id"], self.post(path + "?redo=true")["id"])
            self.assertEqual(self.get(dest), final)
            self.assertTrue(work_once())
            exam_a = self.post(f"/papers/{exam['tool_id']}/open")
            row = next(
                it for it in exam_a["items"] if it["atom_type"] == "multi_choice"
            )
            saved = self.client.put(
                BASE + f"/attempts/{exam_a['id']}",
                json=dict(body, item_id=row["id"], selected=[0, 1, 3]),
            ).json()
            self.assertNotIn(
                "correct_indices",
                next(it for it in saved["items"] if it["id"] == row["id"])["content"],
            )
            self.assertEqual(
                self.post(f"/attempts/{exam_a['id']}/submit?version=1")["report"][
                    "correct_count"
                ],
                1,
            )
            llm.assert_not_awaited()

    def test_expired_lease_stale_job_and_review(self):
        self.ingest()
        old = claim()
        c = self.get(self.url + "/questions")["items"][36]["content"]
        path = BASE + f"/questions/{c['bank_id']}"
        correction = {"answer": "A", "revision": c["revision"]}
        self.assertEqual(self.client.put(path, json=correction).status_code, 200)
        self.assertEqual(self.client.put(path, json=correction).status_code, 409)
        execute(old)
        self.assertFalse(self.get()["papers"])
        job = claim()
        with db_session() as db:
            db.execute("UPDATE preparation_jobs SET lease=0 WHERE id=?", (job["id"],))
        self.assertTrue(work_once())
        execute(job)
        self.assertEqual(len(self.get()["papers"]), 1)
        self.assertEqual(self.get()["goals"][0]["pending"], 3)

    def test_shortage_and_frozen_paper(self):
        self.ingest("1. 判断题，零是偶数。\n答案：正确")
        work_once()
        work_once()
        view = self.get()
        self.assertEqual(len(view["papers"]), 1)
        self.assertTrue(
            any(j["state"] == "review" and "缺" in j["message"] for j in view["jobs"])
        )
        tid = view["papers"][0]["tool_id"]
        a = self.post(f"/papers/{tid}/open")
        c = a["items"][0]["content"]
        self.client.put(
            BASE + f"/questions/{c['bank_id']}", json={"revision": 1, "answer": "错误"}
        )
        dest = BASE + f"/attempts/{a['id']}"
        self.client.put(
            dest,
            json={
                "operation": "a",
                "version": 0,
                "item_id": a["items"][0]["id"],
                "selected": [0],
            },
        )
        self.assertEqual(
            self.client.post(dest + "/submit?version=1").json()["report"][
                "correct_count"
            ],
            1,
        )
        pack = self.client.get(f"/api/studio/tools/{tid}/export-pack")
        self.assertTrue(
            parse_material("paper.spexam.json", pack.content, "")["items"][0][
                "content"
            ]["correct_judge"]
        )
        word = self.client.get(f"/api/studio/tools/{tid}/export-docx?variant=answers")
        with ZipFile(io.BytesIO(word.content)) as doc:
            self.assertIn("正确", doc.read("word/document.xml").decode())

    def test_legacy_pending_no_wrong_or_default_answer(self):
        for text, full in [("1. 哪个是偶数？\nA. 3\nB. 4", 0), (DEMO, 72)]:
            r = self.client.post(
                "/api/studio/tools/from-import",
                data={"raw_text": text, "title": "试卷"},
            )
            self.assertEqual(r.status_code, 200, r.text[:200])
            t = r.json()
            tool = f"/api/studio/tools/{t['id']}"
            rep = self.client.post(
                tool + "/submit-exam", json={"grade_subjective": False}
            ).json()["report"]
            self.assertEqual(rep["full_score"], full)
            self.assertEqual(rep["wrong_count"], 0)
            self.assertEqual(rep["pending_count"], 1 if full == 0 else 4)
            self.assertEqual(
                self.client.post(tool + "/wrongs-to-book").json()["added_count"], 0
            )
            self.assertEqual(
                self.client.post(
                    f"/api/studio/items/{t['items'][-1]['id']}/to-wrong"
                ).status_code,
                409,
            )
            doc = self.client.get(tool + "/export-docx?variant=answers")
            with ZipFile(io.BytesIO(doc.content)) as z:
                self.assertIn("待核对", z.read("word/document.xml").decode())

    def test_pdf_page_boundary_and_word(self):
        import pymupdf
        from docx import Document

        with pymupdf.open() as doc:
            doc.new_page().insert_text((40, 40), "1. Select two\nA. 1")
            doc.new_page().insert_text((40, 40), "B. 2\nAnswer: B")
            doc.new_page()
            parsed = parse_material("demo.pdf", doc.tobytes(), "")
            self.assertEqual(parsed["skipped"], [3])
            self.assertEqual(parsed["items"][0]["content"]["options"], ["1", "2"])
        d = Document()
        d.add_paragraph("1. Select two\nA. 1\nB. 2")
        d.add_paragraph("Answer: B")
        buf = io.BytesIO()
        d.save(buf)
        self.assertEqual(
            parse_material("test.docx", buf.getvalue(), "")["items"][0]["content"][
                "correct_index"
            ],
            1,
        )

    def test_figure_only_after_review_and_docx_roundtrip(self):
        import asyncio
        import base64

        from app.routers.phase4 import create_local_snapshot, restore_from_backup_zip
        from fastapi import UploadFile

        text = "1. 如图，哪个选项与题干相符？\nA. 甲\nB. 乙\n答案：A"
        self.assertEqual(self.ingest(text)[0]["pending"], 1)
        c = self.get(self.url + "/questions")["items"][0]["content"]
        path = BASE + f"/questions/{c['bank_id']}"
        body = {"answer": "B", "revision": 1}
        self.assertEqual(self.client.put(path, json=body).status_code, 400)
        self.assertEqual(
            self.client.put(
                path, json=dict(body, figure="https://example.com/fig")
            ).status_code,
            400,
        )
        data = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
        self.assertEqual(
            self.client.put(path, json=dict(body, figure=data)).status_code, 200
        )
        work_once()
        tid = self.get()["papers"][0]["tool_id"]
        a = self.post(f"/papers/{tid}/open")
        self.assertEqual(a["items"][0]["content"]["figure"], data)
        word = self.client.get(f"/api/studio/tools/{tid}/export-docx")
        with ZipFile(io.BytesIO(word.content)) as doc:
            self.assertEqual(
                doc.read("word/media/image1.png"), base64.b64decode(data.split(",")[1])
            )
        snap = create_local_snapshot()
        with (self.env.backups_dir / snap["filename"]).open("rb") as fp:
            asyncio.run(restore_from_backup_zip(UploadFile(fp, filename="test.zip")))
        self.assertEqual(
            self.get(f"/attempts/{a['id']}")["items"][0]["content"]["figure"], data
        )

    def test_scope_change_cancels_job_and_rejects_stale_preview(self):
        p = self.client.post(self.import_url, data={"text": DEMO}).json()
        g = self.get()["goals"][0]
        self.post(
            "/goals",
            {
                **self.goal,
                "id": self.gid,
                "space_id": g["space_id"],
                "chapter": "旧版",
                "enabled": False,
            },
        )
        r = self.client.post(
            self.import_url, data={"text": DEMO, "confirm": p["token"]}
        )
        self.assertEqual(r.status_code, 409)
        self.assertFalse(work_once())
        self.assertEqual(self.get()["goals"][0]["total"], 0)

    def test_local_directory_and_sample_only(self):
        course = dict(
            self.goal,
            chapter_list="网络层\n运输层\n应用层",
            book_title="计网 1.0",
            enabled=False,
        )
        gid = self.post("/goals", course)["id"]
        view = self.get()
        self.assertEqual(view["books"][-1]["chapters"][1], "运输层")
        goal = next(g for g in view["goals"] if g["id"] == gid)
        self.assertEqual(goal["syllabus_id"], view["books"][-1]["id"])
        self.assertEqual(goal["total"], 0)
        r = self.client.post(BASE + f"/goals/{gid}/import", data={"text": DEMO})
        self.assertEqual(r.json()["verified"], 36)
        self.assertEqual(self.get(f"/goals/{gid}/questions")["items"], [])
