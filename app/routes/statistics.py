from flask import render_template
from flask_login import current_user

from app.services.auth import role_required
from app.services.nav import grouped_visible_nav_items
from app.services.page import htmx_only, render_page
from app.services.statistics import daily_usage, key_usage, room_usage, weekly_usage


def register_statistics_routes(app):
    @app.get("/statistics")
    @role_required("AUDITOR")
    def statistics_page():
        return render_page(
            "partials/statistics/list.html",
            nav_groups=grouped_visible_nav_items(current_user.role),
            title="Statistics",
            daily=daily_usage(),
            weekly=weekly_usage(),
        )

    @app.get("/statistics/usage")
    @htmx_only
    @role_required("AUDITOR")
    def statistics_usage():
        return render_template(
            "partials/statistics/usage.html",
            daily=daily_usage(),
            weekly=weekly_usage(),
        )

    @app.get("/statistics/rooms")
    @htmx_only
    @role_required("AUDITOR")
    def statistics_rooms():
        return render_template("partials/statistics/rooms.html", rooms=room_usage())

    @app.get("/statistics/keys")
    @htmx_only
    @role_required("AUDITOR")
    def statistics_keys():
        return render_template("partials/statistics/keys.html", keys=key_usage())
