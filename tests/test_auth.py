import itertools

from app import db
from app.models.audit_log import AuditLog
from app.models.user import User
from app.services.preferences import mark_installed
from tests.helpers import assert_status

_counter = itertools.count()

DEFAULT_PASSWORD = "Password123456!!"


def _create_user(**overrides):
    n = next(_counter)
    defaults = {
        "username": f"auth.user.{n}",
        "display_name": f"Auth User {n}",
        "email": f"auth.user.{n}@uni.su",
        "role": "REQUESTER",
    }
    defaults.update(overrides)
    user = User(**defaults)
    user.set_password(DEFAULT_PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


def test_failed_login_writes_failure_audit_log_with_no_actor(client):
    mark_installed()

    response = client.post(
        "/login", data={"username": "nonexistent", "password": "wrong-password"}
    )

    assert_status(response, 401)
    logs = AuditLog.query.filter_by(action="auth.login").all()
    assert len(logs) == 1
    assert logs[0].actor_id is None
    assert "[FAILURE]" in logs[0].details
    assert "username=nonexistent" in logs[0].details


def test_successful_login_writes_success_audit_log_with_actor(client):
    mark_installed()
    user = _create_user()

    response = client.post(
        "/login", data={"username": user.username, "password": DEFAULT_PASSWORD}
    )

    assert_status(response, 302)
    logs = AuditLog.query.filter_by(action="auth.login").all()
    assert len(logs) == 1
    assert logs[0].actor_id == user.id
    assert logs[0].entity_id == user.id
    assert "[SUCCESS]" in logs[0].details
    assert f"username={user.username}" in logs[0].details


def test_logout_while_authenticated_writes_success_audit_log(client, login_as):
    admin = login_as("ADMIN")

    response = client.get("/logout")

    assert_status(response, 302)
    logs = AuditLog.query.filter_by(action="auth.logout").all()
    assert len(logs) == 1
    assert logs[0].actor_id == admin.id
    assert logs[0].entity_id == admin.id
    assert "[SUCCESS]" in logs[0].details
    assert f"username={admin.username}" in logs[0].details


def test_logout_while_unauthenticated_writes_no_audit_log(client):
    mark_installed()
    before = AuditLog.query.count()

    response = client.get("/logout")

    assert_status(response, 302)
    assert AuditLog.query.count() == before


def test_unauthenticated_access_to_guarded_route_writes_access_denied_log(client):
    mark_installed()

    response = client.get("/reports-audit")

    assert_status(response, 401)
    logs = AuditLog.query.filter_by(action="access.denied").all()
    assert len(logs) == 1
    assert logs[0].actor_id is None
    assert "[FAILURE]" in logs[0].details
    assert "path=/reports-audit" in logs[0].details
    assert "reason=unauthenticated" in logs[0].details


def test_wrong_role_access_to_guarded_route_writes_access_denied_log(client, login_as):
    requester = login_as("REQUESTER")

    response = client.get("/reports-audit")

    assert_status(response, 403)
    logs = AuditLog.query.filter_by(action="access.denied").all()
    assert len(logs) == 1
    assert logs[0].actor_id == requester.id
    assert "[FAILURE]" in logs[0].details
    assert "path=/reports-audit" in logs[0].details
    assert "role=REQUESTER" in logs[0].details
    assert "required=AUDITOR" in logs[0].details


def test_unauthenticated_access_to_booking_page_writes_access_denied_log(client):
    mark_installed()

    response = client.get("/booking")

    assert_status(response, 401)
    logs = AuditLog.query.filter_by(action="access.denied").all()
    assert len(logs) == 1
    assert logs[0].actor_id is None
    assert "[FAILURE]" in logs[0].details
    assert "path=/booking" in logs[0].details
    assert "reason=unauthenticated" in logs[0].details


def test_wrong_role_access_to_booking_page_writes_access_denied_log(client, login_as):
    auditor = login_as("AUDITOR")

    response = client.get("/booking")

    assert_status(response, 403)
    logs = AuditLog.query.filter_by(action="access.denied").all()
    assert len(logs) == 1
    assert logs[0].actor_id == auditor.id
    assert "[FAILURE]" in logs[0].details
    assert "path=/booking" in logs[0].details
    assert "role=AUDITOR" in logs[0].details
    assert "required=booking" in logs[0].details


def test_authorized_access_to_guarded_route_writes_no_access_denied_log(
    client, login_as
):
    login_as("AUDITOR")

    response = client.get("/reports-audit")

    assert_status(response, 200)
    assert AuditLog.query.filter_by(action="access.denied").count() == 0
