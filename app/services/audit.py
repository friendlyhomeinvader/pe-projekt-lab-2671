from datetime import datetime, timedelta, timezone

from app import db
from app.models.audit_log import AuditLog
from app.models.user import User

DEFAULT_LIST_LIMIT = 200


def list_audit_logs(
    limit=DEFAULT_LIST_LIMIT,
    *,
    actor=None,
    action=None,
    entity_type=None,
    entity_id=None,
    details=None,
    date_from=None,
    date_to=None,
):
    query = AuditLog.query

    if actor:
        pattern = f"%{actor}%"
        conditions = [User.username.ilike(pattern), User.display_name.ilike(pattern)]
        if actor.lower() in "system":
            conditions.append(AuditLog.actor_id.is_(None))
        query = query.outerjoin(AuditLog.actor).filter(db.or_(*conditions))
    if action:
        query = query.filter(AuditLog.action.ilike(f"%{action}%"))
    if entity_type:
        query = query.filter(AuditLog.entity_type.ilike(f"%{entity_type}%"))
    if entity_id is not None:
        query = query.filter(AuditLog.entity_id == entity_id)
    if details:
        query = query.filter(AuditLog.details.ilike(f"%{details}%"))
    if date_from is not None:
        query = query.filter(
            AuditLog.occurred_at >= datetime.combine(date_from, datetime.min.time())
        )
    if date_to is not None:
        query = query.filter(
            AuditLog.occurred_at
            < datetime.combine(date_to, datetime.min.time()) + timedelta(days=1)
        )

    return (
        query.order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .all()
    )


def log_action(
    actor_id, action, entity_type=None, entity_id=None, details=None, status="SUCCESS"
):
    tagged_details = f"[{status}] {details}" if details else f"[{status}]"
    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=tagged_details,
        occurred_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.session.add(entry)
    db.session.commit()
    return entry
