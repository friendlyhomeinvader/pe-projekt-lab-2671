from datetime import date

from flask import request
from flask_login import current_user

from app.services.audit import list_audit_logs
from app.services.auth import role_required
from app.services.nav import grouped_visible_nav_items
from app.services.page import render_page


def register_audit_routes(app):
    @app.get("/reports-audit")
    @role_required("AUDITOR")
    def reports_audit_page():
        actor = request.args.get("actor") or None
        action = request.args.get("action") or None
        entity_type = request.args.get("entity_type") or None
        entity_id = request.args.get("entity_id", type=int)
        details = request.args.get("details") or None
        date_from = request.args.get("date_from", type=date.fromisoformat)
        date_to = request.args.get("date_to", type=date.fromisoformat)

        return render_page(
            "partials/audit/list.html",
            nav_groups=grouped_visible_nav_items(current_user.role),
            title="Reports / Audit",
            logs=list_audit_logs(
                actor=actor,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                details=details,
                date_from=date_from,
                date_to=date_to,
            ),
            actor_q=actor,
            action_q=action,
            entity_type_q=entity_type,
            entity_id_q=entity_id,
            details_q=details,
            date_from_q=date_from,
            date_to_q=date_to,
            has_filters=any(
                (
                    actor,
                    action,
                    entity_type,
                    entity_id is not None,
                    details,
                    date_from,
                    date_to,
                )
            ),
        )
