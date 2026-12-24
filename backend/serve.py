"""Process owner for the desktop launcher. Run in the foreground in LaunchBay."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser

import psutil

HERE = Path(__file__).resolve()
parser = argparse.ArgumentParser(description="ScholarPilot")
parser.add_argument("action", choices=("run", "start", "stop", "open"))
parser.add_argument("--port", type=int)
parser.add_argument("--lan", action="store_true")
args = parser.parse_args()
if args.port is not None:
    os.environ["SCHOLARPILOT_PORT"] = str(args.port)
if args.lan:
    os.environ["SCHOLARPILOT_LAN"] = "1"
from app.config import DATA_DIR, FRONTEND_DIST_DIR, SERVER_PORT

url = f"http://127.0.0.1:{SERVER_PORT}"
state = DATA_DIR / f"server-{SERVER_PORT}.json"
stop = state.with_suffix(".stop")
client = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def owner():
    try:
        entry = json.loads(state.read_text("utf-8"))
        proc = psutil.Process(entry["pid"])
        if (proc.create_time() == entry["created"] and any((Path(proc.cwd()) / arg).resolve() == HERE
                for arg in proc.cmdline() if arg.endswith("serve.py"))
                and "run" in proc.cmdline() and proc.is_running()):
            return entry
    except (OSError, KeyError, TypeError, ValueError, psutil.Error):
        pass
    return None


def ready():
    try:
        with client.open(url + "/api/health", timeout=0.6) as resp:
            health = json.load(resp)
            return (health.get("service") == "ScholarPilot" and health.get("frontend_built")
                    and health.get("data_dir") == str(DATA_DIR))
    except (OSError, ValueError):
        return False


async def run():
    import uvicorn
    from app.database import db_session, init_db
    from app.utils import get_app_settings_map
    if args.lan:
        init_db()
        with db_session() as conn:
            config = get_app_settings_map(conn)
        if config.get("remote_auth_enabled") != "1" or not config.get("remote_password_hash"):
            sys.exit("先以本机模式启动，在设置中启用访问口令，再用 -Lan 启动。")
    else:
        os.environ.pop("SCHOLARPILOT_LAN", None)
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    server = uvicorn.Server(uvicorn.Config("app.main:app", host=host, port=SERVER_PORT,
                                           proxy_headers=False, access_log=False))
    with socket.socket() as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, SERVER_PORT))
        sock.listen()
        proc = psutil.Process()
        data = dict(pid=proc.pid, created=proc.create_time(), lan=args.lan)
        stop.unlink(missing_ok=True)
        state.write_text(json.dumps(data), encoding="utf-8")

        async def watch():
            while not server.should_exit:
                await asyncio.sleep(0.3)
                if stop.exists() and stop.read_text("utf-8") == str(proc.pid):
                    server.should_exit = True
        task = asyncio.create_task(watch())
        try:
            await server.serve(sockets=[sock])
        finally:
            task.cancel()
            if owner() == data:
                state.unlink(missing_ok=True)
                stop.unlink(missing_ok=True)


def main():
    entry = owner()
    if args.action == "stop":
        if not entry:
            print("未找到本项目管理的服务。")
            return
        stop.write_text(str(entry["pid"]), encoding="utf-8")
        for _ in range(80):
            if owner() != entry:
                print("ScholarPilot 已停止。")
                return
            time.sleep(0.25)
        sys.exit("服务尚在退出，未强制结束其他进程。")
    if not (FRONTEND_DIST_DIR / "index.html").is_file():
        sys.exit("请先在 frontend 目录执行 npm ci 和 npm run build。")
    if args.action == "run":
        return asyncio.run(run())
    if entry and entry["lan"] != args.lan:
        sys.exit("要切换局域网模式，请先停止当前实例。")
    if not entry:
        with socket.socket() as check:
            if check.connect_ex(("127.0.0.1", SERVER_PORT)) == 0:
                sys.exit(f"端口 {SERVER_PORT} 已占用，未打开或停止该程序。")
        with (DATA_DIR / "server.log").open("ab") as log:
            child = subprocess.Popen(
                [sys.executable, str(HERE), "run"] + (["--lan"] if args.lan else []),
                cwd=HERE.parent, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
    for _ in range(80):
        if owner() and ready():
            print(url)
            if args.action == "open":
                webbrowser.open(url)
            return
        if not entry and child.poll() is not None:
            break
        time.sleep(0.25)
    sys.exit(f"启动失败，请查看 {DATA_DIR / 'server.log'}")


if __name__ == "__main__":
    main()
