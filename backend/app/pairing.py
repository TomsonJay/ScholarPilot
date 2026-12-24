"""单人本地资料的私聊配对。身份来自平台事件，回执只通过私聊发送。"""

import json
import secrets
import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.auth import is_local_direct
from app.database import db_session, now_iso

router = APIRouter(prefix="/api/bot")
PLATFORMS = ("feishu", "dingtalk", "wechat_mp", "wecom", "webhook")
SCENES = {"course", "ddl", "digest", "radar"}


def migrate(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS private_bindings(
        platform TEXT PRIMARY KEY, challenge TEXT, expires REAL, candidate TEXT,
        receipt TEXT, owner TEXT, confirmed_at TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS private_events(
        platform TEXT, event_id TEXT, seen REAL, PRIMARY KEY(platform,event_id))""")
    conn.execute(
        "ALTER TABLE push_channels ADD COLUMN confirmed_at TEXT NOT NULL DEFAULT ''"
    )
    conn.execute(
        "UPDATE push_channels SET is_enabled=0,last_test_ok=0,last_tested_at='' WHERE channel_type!='windows_toast'"
    )


def revoke(conn, platform):
    conn.execute("DELETE FROM private_bindings WHERE platform=?", (platform,))
    conn.execute(
        """UPDATE push_channels SET is_enabled=0,confirmed_at='',last_test_ok=0,last_tested_at=''
                    WHERE channel_type=?""",
        (platform + "_app",),
    )


def invalidate_changed(conn, old, updates):
    for key, value in updates.items():
        if value == old.get(key, "") or key.endswith("_enabled"):
            continue
        for p in PLATFORMS:
            if key.startswith(p + "_") or (
                p == "webhook" and key == "bot_webhook_token"
            ):
                revoke(conn, p)


def owner(platform, conn=None):
    if conn is None:
        with db_session() as db:
            return owner(platform, db)
    row = conn.execute(
        "SELECT owner FROM private_bindings WHERE platform=?", (platform,)
    ).fetchone()
    return (row and row[0]) or ""


def require_owner(platform):
    user = owner(platform)
    if not user or user.lower() == "@all" or "|" in user:
        raise ValueError("尚未确认私聊接收人，请在本机配对")
    return user


def receive(platform, sender, private, text, event_id):
    """None 拒绝，非空字符串仅回复回执，空字符串才允许业务处理。"""
    if (
        not private
        or not sender
        or sender.lower() == "@all"
        or "|" in sender
        or not event_id
    ):
        return None
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM private_bindings WHERE platform=?", (platform,)
        ).fetchone()
        if not row:
            return None
        if row["owner"]:
            if row["owner"] != sender:
                return None
        elif (
            row["candidate"]
            or row["expires"] < time.time()
            or not secrets.compare_digest(text.encode(), row["challenge"].encode())
        ):
            return None
        conn.execute(
            "DELETE FROM private_events WHERE seen < ?", (time.time() - 7 * 86400,)
        )
        if not conn.execute(
            "INSERT OR IGNORE INTO private_events VALUES(?,?,?)",
            (platform, event_id, time.time()),
        ).rowcount:
            return None
        if row["owner"]:
            return ""
        receipt = secrets.token_hex(4)
        conn.execute(
            "UPDATE private_bindings SET challenge='',candidate=?, receipt=? WHERE platform=?",
            (sender, receipt, platform),
        )
        return f"ScholarPilot 配对回执 {receipt} 请在本人电脑输入回执。"


class PairAction(BaseModel):
    action: Literal["start", "confirm", "revoke"]
    receipt: str = ""
    scenes: list[str] = []


def local_only(request, platform):
    if not is_local_direct(request) or platform not in PLATFORMS:
        raise HTTPException(403, "请从本机管理绑定")


@router.get("/pair/{platform}")
def status(request: Request, platform: str):
    local_only(request, platform)
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM private_bindings WHERE platform=?", (platform,)
        ).fetchone()
        if not row or (not row["owner"] and row["expires"] < time.time()):
            return {"state": "unbound"}
        who = row["owner"] or row["candidate"] or ""
        return {
            "state": "bound" if row["owner"] else "received" if who else "waiting",
            "recipient": ("…" + who[-6:]) if who else "",
            "code": row["challenge"],
        }


@router.post("/pair/{platform}")
def change(request: Request, platform: str, body: PairAction):
    local_only(request, platform)
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if body.action == "revoke":
            revoke(conn, platform)
        elif body.action == "start":
            if owner(platform, conn):
                raise HTTPException(409, "更换账号请先解绑")
            conn.execute(
                "INSERT OR REPLACE INTO private_bindings(platform,challenge,expires) VALUES(?,?,?)",
                (platform, secrets.token_hex(5), time.time() + 300),
            )
        else:
            row = conn.execute(
                "SELECT * FROM private_bindings WHERE platform=?", (platform,)
            ).fetchone()
            if (
                not row
                or not row["candidate"]
                or row["expires"] < time.time()
                or not secrets.compare_digest(
                    body.receipt.strip().encode(), row["receipt"].encode()
                )
            ):
                raise HTTPException(400, "回执错误或配对码已过期")
            conn.execute(
                """UPDATE private_bindings SET owner=candidate,confirmed_at=?,candidate='',receipt=''
                            WHERE platform=?""",
                (now_iso(), platform),
            )
            scenes = sorted(SCENES.intersection(body.scenes))
            conn.execute(
                """UPDATE push_channels SET is_enabled=?,confirmed_at=?,scenes_json=?
                            WHERE id=(SELECT id FROM push_channels WHERE channel_type=? ORDER BY id LIMIT 1)""",
                (int(bool(scenes)), now_iso(), json.dumps(scenes), platform + "_app"),
            )
    return status(request, platform)


@router.post("/receipt/{channel_id}")
def acknowledge(request: Request, channel_id: int):
    if not is_local_direct(request):
        raise HTTPException(403, "请从本机确认")
    with db_session() as conn:
        if not conn.execute(
            """UPDATE push_channels SET is_enabled=1,confirmed_at=? WHERE id=?
                               AND last_test_ok=1 AND last_tested_at!=''""",
            (now_iso(), channel_id),
        ).rowcount:
            raise HTTPException(409, "请先完成本通道的测试发送")
    return {"ok": True}
