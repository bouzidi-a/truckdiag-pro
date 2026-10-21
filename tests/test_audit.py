from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app import __version__
from app.models import AuditLog, AuditLogImmutableError
from app.services.audit import AuditCategory, AuditService


def test_record_writes_entry_with_utc_timestamp(audit):
    before = datetime.now(UTC).replace(tzinfo=None)
    entry_id = audit.record(AuditCategory.CONNECTION, "connected", {"bitrate": 250000}, session_id=7)
    after = datetime.now(UTC).replace(tzinfo=None)

    [entry] = audit.recent()
    assert entry.id == entry_id
    assert entry.category is AuditCategory.CONNECTION
    assert entry.action == "connected"
    assert entry.details == {"bitrate": 250000}
    assert entry.session_id == 7
    assert entry.app_version == __version__
    assert before - timedelta(seconds=1) <= entry.ts <= after + timedelta(seconds=1)


def test_injected_clock(db):
    fixed = datetime(2026, 10, 21, 8, 30, 0)
    service = AuditService(db, clock=lambda: fixed)
    service.record("app", "app_started")
    assert service.recent()[0].ts == fixed


def test_recent_is_newest_first_and_filters(audit):
    audit.record("app", "app_started")
    audit.record("user_action", "settings_changed", {"theme": {"old": "dark", "new": "light"}})
    audit.record("safety", "write_refused")
    assert [e.action for e in audit.recent()] == ["write_refused", "settings_changed", "app_started"]
    assert [e.action for e in audit.recent(category="user_action")] == ["settings_changed"]
    assert len(audit.recent(limit=1)) == 1


@pytest.mark.parametrize("category", ["app", "connection", "scan", "command", "user_action", "safety"])
def test_all_required_categories_exist(audit, category):
    audit.record(category, "x")


def test_invalid_input_rejected(audit):
    with pytest.raises(ValueError):
        audit.record("unknown", "x")
    with pytest.raises(ValueError):
        audit.record("app", "")
    with pytest.raises(TypeError):
        audit.record("app", "x", {"when": datetime.now()})
    assert audit.recent() == []


def test_service_has_no_update_or_delete_api():
    public = {name.lower() for name in dir(AuditService) if not name.startswith("_")}
    forbidden = ("update", "delete", "remove", "clear", "edit", "purge", "truncate")
    assert not [name for name in public if any(word in name for word in forbidden)]


def test_orm_refuses_update(audit, db):
    audit.record("app", "app_started")
    with pytest.raises(AuditLogImmutableError):
        with db.session() as session:
            row = session.scalars(select(AuditLog)).one()
            row.action = "tampered"
    assert audit.recent()[0].action == "app_started"


def test_orm_refuses_delete(audit, db):
    audit.record("app", "app_started")
    with pytest.raises(AuditLogImmutableError):
        with db.session() as session:
            session.delete(session.scalars(select(AuditLog)).one())
    assert len(audit.recent()) == 1
