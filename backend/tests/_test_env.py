"""
ScholarPilot 自动化测试隔离环境夹具：
将 DB_PATH、NOTES_DIR、BACKUPS_DIR 与加密钥匙路径全部重定向到 D 盘临时目录 data/_test_tmp/，
测试结束后自动恢复原路径并清理临时文件，绝对不触碰线上真实数据库与 C 盘。
"""

import importlib
from pathlib import Path
import shutil
import sys
import uuid

# 确保 backend 目录在 Python 导入路径中
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


class IsolatedTestEnv:
    """管理单个测试用例或测试类的临时 D 盘隔离沙箱。"""

    def __init__(self) -> None:
        self.root = PROJECT_ROOT / "data" / "_test_tmp" / uuid.uuid4().hex[:10]
        self.db_path = self.root / "scholarpilot.db"
        self.notes_dir = self.root / "notes"
        self.backups_dir = self.root / "backups"
        self.exports_dir = self.root / "exports"
        self.key_file = self.root / ".secret.key"
        self._saved: list[tuple[object, str, object]] = []

    def _patch(self, mod: object, attr: str, value: object) -> None:
        if hasattr(mod, attr):
            self._saved.append((mod, attr, getattr(mod, attr)))
            setattr(mod, attr, value)

    def setup(self) -> "IsolatedTestEnv":
        self.root.mkdir(parents=True, exist_ok=True)
        self.notes_dir.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)

        import app.config as cfg
        import app.database as db
        import app.security as sec

        self._patch(cfg, "DATA_DIR", self.root)
        self._patch(cfg, "DB_PATH", self.db_path)
        self._patch(cfg, "NOTES_DIR", self.notes_dir)
        self._patch(cfg, "BACKUPS_DIR", self.backups_dir)
        self._patch(cfg, "EXPORTS_DIR", self.exports_dir)

        self._patch(db, "DB_PATH", self.db_path)
        self._patch(sec, "KEY_FILE", self.key_file)

        # 如果路由器或模块已经导入过旧路径引用，一并打补丁重定向
        for mod_name in (
            "app.routers.studio",
            "app.routers.notes",
            "app.routers.inbox",
            "app.routers.phase4",
            "app.routers.bot_routes.chat",
            "app.routers.bot_routes.notifications",
            "app.bot_brain",
            "app.exam_docx",
        ):
            if mod_name in sys.modules:
                m = sys.modules[mod_name]
                self._patch(m, "DATA_DIR", self.root)
                self._patch(m, "DB_PATH", self.db_path)
                self._patch(m, "NOTES_DIR", self.notes_dir)
                self._patch(m, "BACKUPS_DIR", self.backups_dir)
                self._patch(m, "EXPORTS_DIR", self.exports_dir)

        importlib.invalidate_caches()
        db.init_db()
        return self

    def teardown(self) -> None:
        for mod, attr, old_val in reversed(self._saved):
            setattr(mod, attr, old_val)
        self._saved.clear()
        shutil.rmtree(self.root, ignore_errors=True)
        # 若 _test_tmp 父目录已空则顺手清理
        parent = PROJECT_ROOT / "data" / "_test_tmp"
        if parent.exists():
            try:
                if not any(parent.iterdir()):
                    parent.rmdir()
            except OSError:
                pass
