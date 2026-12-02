from functools import wraps

from flask import abort, request
from flask_login import current_user

from app.models.user import User
from app.services.audit import log_action


def authenticate(username, password):
    user = User.query.filter_by(username=username).first()
    if user is None or not user.check_password(password):
        return None
    return user


def log_access_denied(reason):
    actor_id = current_user.id if current_user.is_authenticated else None
    log_action(
        actor_id,
        "access.denied",
        entity_type="route",
        details=f"path={request.path}; {reason}",
        status="FAILURE",
    )


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                log_access_denied("reason=unauthenticated")
                abort(401)
            if current_user.role != "ADMIN" and current_user.role not in roles:
                log_access_denied(
                    f"role={current_user.role}; required={','.join(roles)}"
                )
                abort(403)
            return view_func(*args, **kwargs)

        return wrapper

    return decorator
