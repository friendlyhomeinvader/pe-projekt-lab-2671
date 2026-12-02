import itertools
from datetime import datetime, timedelta, timezone

from app import db
from app.models.audit_log import AuditLog
from app.models.user import User
from app.services.audit import list_audit_logs
from app.services.preferences import mark_installed
from tests.helpers import assert_status

_counter = itertools.count()

NOW = datetime.now(timezone.utc).replace(tzinfo=None)


def _create_user(**overrides):
    n = next(_counter)
    defaults = {
        "username": f"audit.user.{n}",
        "display_name": f"Audit User {n}",
        "email": f"audit.user.{n}@uni.su",
        "role": "REQUESTER",
    }
    defaults.update(overrides)
    user = User(**defaults)
    user.set_password("Password123456!!")
    db.session.add(user)
    db.session.commit()
    return user


def _create_log(**overrides):
    n = next(_counter)
    defaults = {
        "actor_id": None,
        "action": f"test.action.{n}",
        "entity_type": None,
        "entity_id": None,
        "details": None,
        "occurred_at": NOW,
    }
    defaults.update(overrides)
    entry = AuditLog(**defaults)
    db.session.add(entry)
    db.session.commit()
    return entry


def test_list_audit_logs_orders_newest_first(client):
    oldest = _create_log(occurred_at=NOW - timedelta(hours=2))
    newest = _create_log(occurred_at=NOW)
    middle = _create_log(occurred_at=NOW - timedelta(hours=1))

    logs = list_audit_logs()

    assert [log.id for log in logs] == [newest.id, middle.id, oldest.id]


def test_list_audit_logs_respects_limit(client):
    entries = [_create_log(occurred_at=NOW - timedelta(hours=5 - i)) for i in range(5)]
    most_recent_three = entries[-3:]

    logs = list_audit_logs(limit=3)

    assert len(logs) == 3
    assert [log.id for log in logs] == [
        entry.id for entry in reversed(most_recent_three)
    ]


def test_route_rejects_unauthenticated_request(client):
    mark_installed()

    response = client.get("/reports-audit")

    assert_status(response, 401)


def test_route_rejects_non_auditor_role(client, login_as):
    login_as("REQUESTER")

    response = client.get("/reports-audit")

    assert_status(response, 403)


def test_auditor_sees_action_entity_and_details(client, login_as):
    login_as("AUDITOR")
    _create_log(
        action="booking.cancel",
        entity_type="booking",
        entity_id=42,
        details="cancelled by operator",
    )

    response = client.get("/reports-audit")

    assert_status(response, 200)
    body = response.get_data(as_text=True)
    assert "booking.cancel" in body
    assert "booking#42" in body
    assert "cancelled by operator" in body


def test_auditor_sees_iso_8601_timestamp(client, login_as):
    login_as("AUDITOR")
    _create_log(
        occurred_at=datetime(2026, 3, 4, 13, 5, 9, tzinfo=timezone.utc).replace(
            tzinfo=None
        )
    )

    response = client.get("/reports-audit")

    assert_status(response, 200)
    assert "2026-03-04T13:05:09Z" in response.get_data(as_text=True)


def test_log_without_actor_renders_system(client, login_as):
    login_as("AUDITOR")
    _create_log(actor_id=None, action="no_show.auto")

    response = client.get("/reports-audit")

    assert_status(response, 200)
    assert "System" in response.get_data(as_text=True)


def test_log_with_actor_renders_display_name_not_username_or_id(client, login_as):
    login_as("AUDITOR")
    actor = _create_user(username="jane.doe", display_name="Jane Doe")
    _create_log(actor_id=actor.id, action="key.issue")

    response = client.get("/reports-audit")

    assert_status(response, 200)
    body = response.get_data(as_text=True)
    assert "Jane Doe" in body
    assert "jane.doe" not in body


def test_admin_can_also_reach_reports_audit(client, login_as):
    login_as("ADMIN")

    response = client.get("/reports-audit")

    assert_status(response, 200)


def test_empty_state_shows_fallback_text(client, login_as):
    login_as("AUDITOR")
    AuditLog.query.delete()
    db.session.commit()

    response = client.get("/reports-audit")

    assert_status(response, 200)
    assert "No audit log entries yet." in response.get_data(as_text=True)


def test_list_audit_logs_filters_by_actor_username(client):
    actor = _create_user(username="uniqueuser77", display_name="Random Name")
    match = _create_log(actor_id=actor.id)
    other = _create_user(username="other999", display_name="Different Name")
    _create_log(actor_id=other.id)

    logs = list_audit_logs(actor="uniqueuser")

    assert [log.id for log in logs] == [match.id]


def test_list_audit_logs_filters_by_actor_display_name(client):
    actor = _create_user(username="zzz111", display_name="Jane Doe")
    match = _create_log(actor_id=actor.id)
    other = _create_user(username="qqq222", display_name="Other Person")
    _create_log(actor_id=other.id)

    logs = list_audit_logs(actor="Jane")

    assert [log.id for log in logs] == [match.id]


def test_list_audit_logs_filters_by_actor_system_substring(client):
    match = _create_log(actor_id=None, action="no_show.auto")
    actor = _create_user()
    _create_log(actor_id=actor.id, action="key.issue")

    logs = list_audit_logs(actor="sys")

    assert [log.id for log in logs] == [match.id]


def test_list_audit_logs_filters_by_action(client):
    match = _create_log(action="booking.cancel")
    _create_log(action="booking.create")

    logs = list_audit_logs(action="cancel")

    assert [log.id for log in logs] == [match.id]


def test_list_audit_logs_filters_by_entity_type(client):
    match = _create_log(entity_type="booking")
    _create_log(entity_type="key")

    logs = list_audit_logs(entity_type="book")

    assert [log.id for log in logs] == [match.id]


def test_list_audit_logs_filters_by_entity_id(client):
    match = _create_log(entity_id=42)
    _create_log(entity_id=43)

    logs = list_audit_logs(entity_id=42)

    assert [log.id for log in logs] == [match.id]


def test_list_audit_logs_filters_by_details(client):
    match = _create_log(details="cancelled by operator")
    _create_log(details="created automatically")

    logs = list_audit_logs(details="operator")

    assert [log.id for log in logs] == [match.id]


def test_list_audit_logs_filters_by_date_from(client):
    _create_log(occurred_at=NOW - timedelta(days=5))
    recent = _create_log(occurred_at=NOW)

    logs = list_audit_logs(date_from=(NOW - timedelta(days=1)).date())

    assert [log.id for log in logs] == [recent.id]


def test_list_audit_logs_filters_by_date_to(client):
    old = _create_log(occurred_at=NOW - timedelta(days=5))
    _create_log(occurred_at=NOW)

    logs = list_audit_logs(date_to=(NOW - timedelta(days=1)).date())

    assert [log.id for log in logs] == [old.id]


def test_list_audit_logs_filters_by_date_range(client):
    _create_log(occurred_at=NOW - timedelta(days=10))
    in_range = _create_log(occurred_at=NOW - timedelta(days=5))
    _create_log(occurred_at=NOW)

    logs = list_audit_logs(
        date_from=(NOW - timedelta(days=6)).date(),
        date_to=(NOW - timedelta(days=4)).date(),
    )

    assert [log.id for log in logs] == [in_range.id]


def test_list_audit_logs_combines_filters_with_and(client):
    actor = _create_user(username="combo.user", display_name="Combo User")
    match = _create_log(actor_id=actor.id, action="booking.cancel")
    _create_log(actor_id=actor.id, action="booking.create")
    other = _create_user(username="other.user", display_name="Other User")
    _create_log(actor_id=other.id, action="booking.cancel")

    logs = list_audit_logs(actor="combo", action="cancel")

    assert [log.id for log in logs] == [match.id]


def test_list_audit_logs_with_no_filters_returns_everything_within_limit(client):
    entries = [_create_log() for _ in range(3)]

    logs = list_audit_logs()

    assert {log.id for log in logs} == {entry.id for entry in entries}


def test_route_filters_by_actor_and_action(client, login_as):
    login_as("AUDITOR")
    actor = _create_user(username="route.user", display_name="Route User")
    _create_log(
        actor_id=actor.id, action="booking.cancel", entity_type="booking", entity_id=1
    )
    _create_log(action="booking.create", entity_type="booking", entity_id=2)

    response = client.get("/reports-audit?actor=route&action=cancel")

    assert_status(response, 200)
    body = response.get_data(as_text=True)
    assert "booking.cancel" in body
    assert "booking.create" not in body


def test_route_filters_by_entity_id_and_details(client, login_as):
    login_as("AUDITOR")
    _create_log(entity_type="booking", entity_id=42, details="cancelled by operator")
    _create_log(entity_type="booking", entity_id=43, details="created automatically")

    response = client.get("/reports-audit?entity_id=42&details=operator")

    assert_status(response, 200)
    body = response.get_data(as_text=True)
    assert "booking#42" in body
    assert "booking#43" not in body


def test_route_filters_by_entity_type(client, login_as):
    login_as("AUDITOR")
    _create_log(action="key.issue", entity_type="key", entity_id=5)
    _create_log(action="booking.cancel", entity_type="booking", entity_id=5)

    response = client.get("/reports-audit?entity_type=key")

    assert_status(response, 200)
    body = response.get_data(as_text=True)
    assert "key.issue" in body
    assert "booking.cancel" not in body


def test_route_filters_by_date_range(client, login_as):
    login_as("AUDITOR")
    _create_log(action="old.action", occurred_at=NOW - timedelta(days=10))
    _create_log(action="recent.action", occurred_at=NOW)

    date_from = (NOW - timedelta(days=1)).date().isoformat()
    response = client.get(f"/reports-audit?date_from={date_from}")

    assert_status(response, 200)
    body = response.get_data(as_text=True)
    assert "recent.action" in body
    assert "old.action" not in body


def test_route_shows_no_match_message_when_filters_exclude_all(client, login_as):
    login_as("AUDITOR")
    _create_log(action="booking.create")

    response = client.get("/reports-audit?action=nonexistent")

    assert_status(response, 200)
    assert "No audit log entries match these filters." in response.get_data(
        as_text=True
    )


def test_route_ignores_invalid_date_from(client, login_as):
    login_as("AUDITOR")
    _create_log(action="booking.create")

    response = client.get("/reports-audit?date_from=not-a-date")

    assert_status(response, 200)
    assert "booking.create" in response.get_data(as_text=True)
