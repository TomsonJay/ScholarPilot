import asyncio
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from tests._test_env import IsolatedTestEnv


class PairingTest(unittest.TestCase):
    def setUp(self):
        self.env = IsolatedTestEnv().setup()
        self.addCleanup(self.env.teardown)
        from app.main import app

        self.client = TestClient(app, base_url="http://127.0.0.1")
        self.client._transport.client = ("127.0.0.1", 51000)

    def test_pair_reconnect_dedup_and_revoke(self):
        from app.notifier import send_to_channel
        from app.stream_bots import FeishuStreamRunner

        path = "/api/bot/pair/feishu"
        code = self.client.post(path, json={"action": "start"}).json()["code"]
        runner = FeishuStreamRunner()

        def feed(actor, text, seq, group=False):
            data = {
                "header": {"event_type": "im.message.receive_v1"},
                "event": {
                    "sender": {"sender_id": {"open_id": actor}},
                    "message": {
                        "message_id": seq,
                        "message_type": "text",
                        "content": json.dumps({"text": text}),
                        "chat_type": "group" if group else "p2p",
                        "chat_id": "chat_" + actor,
                    },
                },
            }
            asyncio.run(runner._handle_event_payload(json.dumps(data).encode()))

        with (
            patch("app.stream_bots.send_feishu_reply_message") as reply,
            patch(
                "app.stream_bots.handle_bot_message", return_value={"reply": "ok"}
            ) as brain,
            patch("app.stream_bots.send_feishu_app_message") as push,
        ):
            feed("B", "查询", "e0")
            feed("B", code, "e1", True)
            reply.assert_not_called()
            feed("A", code, "e2")
            receipt = reply.call_args.args[-1].split()[2]
            feed("B", code, "e3")
            feed("A", "查询", "e4")
            brain.assert_not_called()
            self.assertEqual(
                self.client.post(
                    path, json={"action": "confirm", "receipt": "bad"}
                ).status_code,
                400,
            )
            self.assertEqual(
                self.client.post(
                    path, json={"action": "confirm", "receipt": receipt}
                ).json()["state"],
                "bound",
            )
            feed("A", "查询", "e5")
            runner = FeishuStreamRunner()
            feed("A", "查询", "e5")
            feed("A", "查询", "e6", True)
            feed("B", "查询", "e7")
            brain.assert_awaited_once()
            result = asyncio.run(
                send_to_channel("feishu_app", {"receive_id": "B"}, "测试", "编号")
            )
            self.assertTrue(result[0], result)
            self.assertEqual(push.call_args.args[2], "A")
            self.client.post(path, json={"action": "revoke"})
            feed("A", "查询", "e8")
            brain.assert_awaited_once()
            self.assertFalse(
                asyncio.run(send_to_channel("feishu_app", {}, "测试", "编号"))[0]
            )
            push.assert_awaited_once()

    def test_one_way_receipt_requires_current_configuration(self):
        from app.database import db_session
        from app.routers.bot_routes.common import PushChannelUpdate
        from app.routers.bot_routes.notifications import test_push_channel as send
        from app.routers.bot_routes.notifications import update_push_channel

        with db_session() as db:
            cid = db.execute("""INSERT INTO push_channels(name,channel_type,config_json,scenes_json,is_enabled,created_at,updated_at)
                              VALUES('试用','ntfy','{}','[]',0,'','')""").lastrowid
        url = f"/api/bot/receipt/{cid}"
        self.assertEqual(self.client.post(url).status_code, 409)
        with patch(
            "app.routers.bot_routes.notifications.send_to_channel",
            return_value=(True, ""),
        ):
            self.assertTrue(asyncio.run(send(cid))["ok"])
        with db_session() as db:
            self.assertFalse(
                db.execute(
                    "SELECT is_enabled FROM push_channels WHERE id=?", (cid,)
                ).fetchone()[0]
            )
        self.assertEqual(self.client.post(url).status_code, 200)
        update_push_channel(cid, PushChannelUpdate(config={"topic": "another"}))
        self.assertEqual(self.client.post(url).status_code, 409)

    def test_pair_expiry_account_change_and_clean_backup(self):
        import io
        import sqlite3
        import zipfile

        from app.database import db_session
        from app.pairing import owner, receive

        path = "/api/bot/pair/feishu"
        code = self.client.post(path, json={"action": "start"}).json()["code"]
        with db_session() as db:
            db.execute("UPDATE private_bindings SET expires=0")
        self.assertIsNone(receive("feishu", "user", True, code, "evt"))
        code = self.client.post(path, json={"action": "start"}).json()["code"]
        receipt = receive("feishu", "user", True, code, "evt").split()[2]
        self.assertEqual(
            self.client.post(
                path, json={"action": "confirm", "receipt": receipt}
            ).status_code,
            200,
        )
        self.assertEqual(owner("feishu"), "user")
        binary = self.client.get("/api/backup/export?sanitize=1").content
        file = self.env.root / "check.db"
        with zipfile.ZipFile(io.BytesIO(binary)) as z:
            file.write_bytes(z.read("scholarpilot.db"))
        db = sqlite3.connect(file)
        try:
            self.assertFalse(db.execute("SELECT * FROM private_bindings").fetchall())
        finally:
            db.close()
        self.assertEqual(
            self.client.put(
                "/api/bot/config", json={"feishu_app_id": "app2"}
            ).status_code,
            200,
        )
        self.assertFalse(owner("feishu"))
