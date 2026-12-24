"""Durable local paper queue. One job produces at most one immutable paper."""

import asyncio
import json
import time

from app.answer_rules import answer_known
from app.database import db_session, now_iso
from app.logger import get_logger
from app.studio.compiler import materialize_import
from app.study_bank import bank

log = get_logger("preparation")
LABELS = {"choice": "单选", "multi_choice": "多选", "judge": "判断"}


def available_papers(db, limit=-1):
    """List the same active and ready versions in the dashboard and local chat."""
    rows = db.execute(
        """SELECT p.*, t.title, count(i.id) AS total,
                  sum(CASE WHEN i.user_state_json!='{}' THEN 1 ELSE 0 END) AS answered,
                  MIN(CASE WHEN i.user_state_json='{}' THEN i.global_index+1 END) AS next
           FROM paper_versions p JOIN studio_tools t ON p.tool_id=t.id
           JOIN studio_items i ON i.tool_id=p.tool_id WHERE p.state IN ('active','ready')
           GROUP BY p.tool_id ORDER BY p.state,t.updated_at DESC,p.tool_id LIMIT ?""",
        (limit,),
    )
    return [dict(row) for row in rows]


def enqueue(db, gid, kind, cycle=0):
    goal = db.execute("SELECT * FROM study_goals WHERE id=?", (gid,)).fetchone()
    if not goal or not goal["enabled"]:
        return
    if kind == "exam" and not sum(json.loads(goal["spec"]).values()):
        return
    db.execute(
        """INSERT OR IGNORE INTO preparation_jobs(goal_id,revision,kind,cycle,state,updated_at)
                  VALUES(?,?,?,?,'queued',?)""",
        (gid, goal["revision"], kind, cycle, now_iso()),
    )


def revise(db, gid):
    db.execute(
        "UPDATE study_goals SET revision=revision+1,updated_at=? WHERE id=?",
        (now_iso(), gid),
    )
    db.execute(
        """UPDATE preparation_jobs SET state='cancelled',updated_at=?
                  WHERE goal_id=? AND state IN ('queued','running','review','failed')""",
        (now_iso(), gid),
    )
    db.execute(
        "UPDATE paper_versions SET state='retired' WHERE goal_id=? AND state='ready'",
        (gid,),
    )
    for kind in ("practice", "exam"):
        enqueue(db, gid, kind)


def replenish(db, paper):
    job = db.execute(
        "SELECT * FROM preparation_jobs WHERE id=?", (paper["job_id"],)
    ).fetchone()
    goal = db.execute(
        "SELECT * FROM study_goals WHERE id=?", (paper["goal_id"],)
    ).fetchone()
    if goal["revision"] == job["revision"]:
        enqueue(db, job["goal_id"], job["kind"], job["cycle"] + 1)


def claim():
    with db_session() as db:
        now = time.time()
        sql = """SELECT * FROM preparation_jobs WHERE state IN ('queued','running')
                 AND lease <= ? ORDER BY id LIMIT 1"""
        job = db.execute(sql, (now,)).fetchone()
        if not job:
            return
        until = now + 60
        if db.execute(
            """UPDATE preparation_jobs SET state='running', progress=10,lease=?,updated_at=?
                         WHERE id=? AND state IN ('queued','running') AND lease<=?""",
            (until, now_iso(), job["id"], now),
        ).rowcount:
            return dict(job, lease=until)


def select_items(db, job, goal):
    pool = [
        it
        for it in bank(db, goal["id"])
        if it["atomType"] in LABELS and answer_known(it["atomType"], it["content"])
    ]
    history = db.execute(
        """SELECT i.content_json,i.user_state_json FROM studio_items i
                         JOIN paper_versions p ON i.tool_id=p.tool_id
                         WHERE p.goal_id=? AND p.state IN ('submitted','active','ready')
                         ORDER BY p.tool_id DESC LIMIT 300""",
        (goal["id"],),
    )
    # Prefer unseen questions, then weak or older items.
    ranks = {}
    for n, row in enumerate(history):
        key = json.loads(row[0])["bank_id"]
        wrong = json.loads(row[1]).get("gradeStatus") == "wrong"
        ranks.setdefault(key, (1 if wrong else 2, -n))
    pool.sort(key=lambda it: ranks.get(it["content"]["bank_id"], (0, 0)))
    # Round-robin nonempty difficulty bands without relaxing the chapter/type constraints.
    bands = {}
    for candidate in pool:
        bands.setdefault(candidate["content"].get("difficulty", "未标注"), []).append(
            candidate
        )
    pool = [
        part[i]
        for i in range(max(map(len, bands.values()), default=0))
        for part in bands.values()
        if i < len(part)
    ]
    if job["kind"] == "practice":
        return pool[:10], (
            f"还缺 {10 - len(pool)} 道已核对题" if len(pool) < 10 else ""
        )
    chosen, missing = [], []
    for atom, count in json.loads(goal["spec"]).items():
        part = [it for it in pool if it["atomType"] == atom][:count]
        chosen.extend(part)
        if count > len(part):
            missing.append(f"缺 {count - len(part)} 道{LABELS[atom]}题")
    return ([] if missing else chosen), "，".join(missing)


def execute(job):
    with db_session() as db:
        goal = db.execute(
            "SELECT * FROM study_goals WHERE id=?", (job["goal_id"],)
        ).fetchone()
        items, message = select_items(db, job, goal)
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute(
            """SELECT 1 FROM preparation_jobs j JOIN study_goals g ON j.goal_id=g.id
            JOIN learning_spaces s ON g.space_id=s.id WHERE j.id=? AND j.lease=? AND j.state='running'
            AND g.enabled=1 AND j.revision=g.revision""",
            (job["id"], job["lease"]),
        ).fetchone():
            db.execute(
                """UPDATE preparation_jobs SET state='cancelled' WHERE id=? AND lease=? AND state='running'""",
                (job["id"], job["lease"]),
            )
            return
        if items:
            label = "章节练习" if job["kind"] == "practice" else "模拟卷"
            title = f"{goal['chapter']} · {label}"
            for item in items:
                c = item["content"]
                if (
                    not c["prompt"]
                    or not c["sources"]
                    or not answer_known(item["atomType"], c)
                ):
                    raise ValueError("题目缺少题干、答案或出处")
            tool = materialize_import(db, title, items, job["kind"])
            db.execute(
                "INSERT INTO paper_versions VALUES(?,?,?,?,?,'ready',?)",
                (
                    tool,
                    job["id"],
                    job["goal_id"],
                    job["kind"],
                    job["revision"],
                    now_iso(),
                ),
            )
        db.execute(
            "UPDATE preparation_jobs SET state=?,progress=100,message=?,lease=0,updated_at=? WHERE id=?",
            ("done" if items else "review", message, now_iso(), job["id"]),
        )


def work_once():
    job = claim()
    if not job:
        return False
    try:
        execute(job)
    except Exception:
        log.exception("备卷失败，任务 %s", job["id"])
        with db_session() as db:
            count = job["retries"] + 1
            db.execute(
                """UPDATE preparation_jobs SET state=?,retries=?,message=?,lease=?,updated_at=?
                          WHERE id=? AND lease=? AND state='running'""",
                (
                    "queued" if count < 3 else "failed",
                    count,
                    "组卷失败，请检查资料后重试",
                    time.time() + count * 5,
                    now_iso(),
                    job["id"],
                    job["lease"],
                ),
            )
    return True


async def run_worker(stop):
    while not stop.is_set():
        try:
            if await asyncio.to_thread(work_once):
                continue
            await asyncio.wait_for(stop.wait(), timeout=1)
        except TimeoutError:
            pass
        except Exception:
            log.exception("无法读取备卷队列")
            await asyncio.sleep(2)
