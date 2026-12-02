from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from app.models.audit_log import AuditLog
from app.models.booking import Booking
from app.models.key import Key
from app.models.key_transaction import KeyTransaction
from app.models.maintenance_slot import MaintenanceSlot
from app.models.room import Room
from app.services.key_transaction import key_room_ids

DEFAULT_DAILY_WINDOW = 14
DEFAULT_WEEKLY_WINDOW = 8
DEFAULT_USAGE_WINDOW_DAYS = 30


def _today():
    return datetime.now(timezone.utc).replace(tzinfo=None).date()


def daily_usage(days=DEFAULT_DAILY_WINDOW):
    start_date = _today() - timedelta(days=days - 1)
    start_dt = datetime.combine(start_date, datetime.min.time())

    logs = AuditLog.query.filter(AuditLog.occurred_at >= start_dt).all()
    counts = Counter(log.occurred_at.date() for log in logs)

    rows = [
        {
            "date": start_date + timedelta(days=offset),
            "count": counts.get(start_date + timedelta(days=offset), 0),
        }
        for offset in range(days)
    ]
    return {"rows": rows, "max": max((row["count"] for row in rows), default=0)}


def _week_start(date):
    return date - timedelta(days=date.weekday())


def weekly_usage(weeks=DEFAULT_WEEKLY_WINDOW):
    start_week = _week_start(_today()) - timedelta(weeks=weeks - 1)
    start_dt = datetime.combine(start_week, datetime.min.time())

    logs = AuditLog.query.filter(AuditLog.occurred_at >= start_dt).all()
    counts = Counter(_week_start(log.occurred_at.date()) for log in logs)

    rows = []
    for offset in range(weeks):
        monday = start_week + timedelta(weeks=offset)
        iso_year, iso_week, _ = monday.isocalendar()
        rows.append(
            {
                "label": f"{iso_year}-W{iso_week:02d}",
                "week_start": monday,
                "count": counts.get(monday, 0),
            }
        )
    return {"rows": rows, "max": max((row["count"] for row in rows), default=0)}


def _usage_window(days):
    window_end = datetime.combine(_today() + timedelta(days=1), datetime.min.time())
    window_start = window_end - timedelta(days=days)
    return window_start, window_end


def _clipped_hours(start, end, window_start, window_end):
    clipped_start = max(start, window_start)
    clipped_end = min(end, window_end)
    if clipped_end <= clipped_start:
        return 0.0
    return (clipped_end - clipped_start).total_seconds() / 3600


def room_usage(days=DEFAULT_USAGE_WINDOW_DAYS):
    window_start, window_end = _usage_window(days)

    bookings = Booking.query.filter(
        Booking.room_id.isnot(None),
        Booking.start_date < window_end,
        Booking.end_date > window_start,
    ).all()
    slots = MaintenanceSlot.query.filter(
        MaintenanceSlot.room_id.isnot(None),
        MaintenanceSlot.start_date < window_end,
        MaintenanceSlot.end_date > window_start,
    ).all()

    booked_hours = defaultdict(float)
    no_shows = defaultdict(int)
    for booking in bookings:
        booked_hours[booking.room_id] += _clipped_hours(
            booking.start_date, booking.end_date, window_start, window_end
        )
        if (
            booking.state == "NO_SHOW"
            and window_start <= booking.start_date < window_end
        ):
            no_shows[booking.room_id] += 1

    maintenance_hours = defaultdict(float)
    for slot in slots:
        maintenance_hours[slot.room_id] += _clipped_hours(
            slot.start_date, slot.end_date, window_start, window_end
        )

    window_hours = days * 24
    rows = [
        {
            "room": room,
            "booked_hours": round(booked_hours.get(room.id, 0.0), 1),
            "occupancy_pct": round(
                booked_hours.get(room.id, 0.0) / window_hours * 100, 1
            ),
            "maintenance_hours": round(maintenance_hours.get(room.id, 0.0), 1),
            "no_shows": no_shows.get(room.id, 0),
        }
        for room in Room.query.order_by(Room.code).all()
    ]
    return {
        "rows": rows,
        "days": days,
    }


def key_usage(days=DEFAULT_USAGE_WINDOW_DAYS):
    window_start, window_end = _usage_window(days)

    transactions = KeyTransaction.query.filter(
        KeyTransaction.issued_at >= window_start,
        KeyTransaction.issued_at < window_end,
    ).all()

    pickups = defaultdict(int)
    adhoc = defaultdict(int)
    for transaction in transactions:
        pickups[transaction.key_id] += 1
        if transaction.booking_id is None:
            adhoc[transaction.key_id] += 1

    room_no_shows = defaultdict(int)
    no_show_bookings = Booking.query.filter(
        Booking.state == "NO_SHOW",
        Booking.room_id.isnot(None),
        Booking.start_date >= window_start,
        Booking.start_date < window_end,
    ).all()
    for booking in no_show_bookings:
        room_no_shows[booking.room_id] += 1

    rows = []
    for key in Key.query.order_by(Key.tag).all():
        no_shows = sum(room_no_shows.get(room_id, 0) for room_id in key_room_ids(key))
        rows.append(
            {
                "key": key,
                "pickups": pickups.get(key.id, 0),
                "adhoc": adhoc.get(key.id, 0),
                "no_shows": no_shows,
            }
        )
    total_pickups = len(transactions)
    total_adhoc = sum(1 for t in transactions if t.booking_id is None)
    return {
        "rows": rows,
        "max": max((row["pickups"] for row in rows), default=0),
        "days": days,
        "total_pickups": total_pickups,
        "total_adhoc": total_adhoc,
        "total_linked": total_pickups - total_adhoc,
    }
