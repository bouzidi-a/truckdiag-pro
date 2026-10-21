import ast

from app.core import paths
from app.main import create_context
from app.services.audit import AuditCategory

NETWORK_MODULES = {"socket", "ssl", "http", "urllib", "requests", "httpx", "aiohttp", "ftplib", "smtplib", "websocket"}


def test_create_context_prepares_data_folder(data_dir):
    context = create_context()
    try:
        assert context.data_dir == data_dir
        assert (data_dir / paths.DATABASE_FILE).is_file()
        assert (data_dir / paths.LOG_DIR / "truckdiag.log").is_file()
        assert context.db.current_revision() == context.db.head_revision()
        context.audit.record(AuditCategory.APP, "app_started")
        assert context.audit.recent()[0].action == "app_started"
    finally:
        context.db.dispose()


def test_app_code_never_imports_network_modules():
    """Offline-first: no module in the app package may import networking libraries."""
    offenders = []
    for path in (paths.project_root() / "app").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            offenders += [f"{path.name}: {n}" for n in names if n.split(".")[0] in NETWORK_MODULES]
    assert offenders == []


def test_main_audits_start_and_stop(data_dir, qapp, monkeypatch):
    from app import main as main_module
    from app.services.audit import AuditService
    from app.services.db import Database

    monkeypatch.setattr(type(qapp), "exec", lambda self: 0)
    assert main_module.main([]) == 0

    db = Database(data_dir / paths.DATABASE_FILE)
    try:
        actions = [entry.action for entry in AuditService(db).recent()]
    finally:
        db.dispose()
    assert actions == ["app_stopped", "app_started"]
