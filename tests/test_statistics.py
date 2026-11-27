import itertools
from datetime import datetime, timedelta, timezone

from app import db
from app.models.audit_log import AuditLog
from app.models.booking import Booking
from app.models.key import Key
from app.models.key_transaction import KeyTransaction
from app.models.maintenance_slot import MaintenanceSlot
from app.models.room import Room
from app.services.preferences import mark_installed
from app.services.statistics import daily_usage, key_usage, room_usage, weekly_usage
from tests.helpers import assert_status

_counter = itertools.count()

NOW = datetime.now(timezone.utc).replace(tzinfo=None)
TODAY = NOW.date()

USAGE_WINDOW_END = datetime.combine(TODAY + timedelta(days=1), datetime.min.time())
USAGE_WINDOW_START = USAGE_WINDOW_END - timedelta(days=30)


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


def _create_room(**overrides):
    n = next(_counter)
    defaults = {"code": f"ST{n}", "location": "Building ST", "capacity": 10}
    defaults.update(overrides)
    room = Room(**defaults)
    db.session.add(room)
    db.session.commit()
    return room


def _create_key(room, **overrides):
    n = next(_counter)
    defaults = {"tag": f"ST-KEY-{n}", "is_master_key": False, "room_id": room.id}
    defaults.update(overrides)
    key = Key(**defaults)
    db.session.add(key)
    db.session.commit()
    return key


def _create_booking(room, **overrides):
    defaults = {
        "start_date": NOW,
        "end_date": NOW + timedelta(hours=1),
        "state": "PENDING",
        "room_id": room.id,
        "requester_id": None,
    }
    defaults.update(overrides)
    booking = Booking(**defaults)
    db.session.add(booking)
    db.session.commit()
    return booking


def _create_maintenance_slot(room, **overrides):
    defaults = {
        "room_id": room.id,
        "start_date": NOW,
        "end_date": NOW + timedelta(hours=1),
        "created_by_id": None,
    }
    defaults.update(overrides)
    slot = MaintenanceSlot(**defaults)
    db.session.add(slot)
    db.session.commit()
    return slot


def _create_key_transaction(key, **overrides):
    defaults = {
        "key_id": key.id,
        "booking_id": None,
        "holder_id": None,
        "operator_id": None,
        "identification_id": None,
        "state": "RETURNED",
        "issued_at": NOW,
    }
    defaults.update(overrides)
    transaction = KeyTransaction(**defaults)
    db.session.add(transaction)
    db.session.commit()
    return transaction


def test_route_rejects_unauthenticated_request(client):
    mark_installed()

    response = client.get("/statistics")

    assert_status(response, 401)


def test_route_rejects_non_auditor_role(client, login_as):
    login_as("REQUESTER")

    response = client.get("/statistics")

    assert_status(response, 403)


def test_auditor_can_reach_statistics(client, login_as):
    login_as("AUDITOR")

    response = client.get("/statistics")

    assert_status(response, 200)


def test_admin_can_also_reach_statistics(client, login_as):
    login_as("ADMIN")

    response = client.get("/statistics")

    assert_status(response, 200)


def test_daily_usage_buckets_counts_by_calendar_date(client):
    _create_log(occurred_at=datetime.combine(TODAY, datetime.min.time()))
    _create_log(occurred_at=datetime.combine(TODAY, datetime.min.time()))
    _create_log(
        occurred_at=datetime.combine(TODAY - timedelta(days=1), datetime.min.time())
    )
    _create_log(
        occurred_at=datetime.combine(TODAY - timedelta(days=5), datetime.min.time())
    )

    result = daily_usage()
    rows = result["rows"]

    assert len(rows) == 14
    assert [row["date"] for row in rows] == [
        TODAY - timedelta(days=13 - offset) for offset in range(14)
    ]
    assert rows[-1]["date"] == TODAY
    assert rows[-1]["count"] == 2
    assert rows[-2]["count"] == 1
    assert rows[-6]["count"] == 1
    assert rows[-3]["count"] == 0
    assert result["max"] == 2


def test_daily_usage_respects_days_window(client):
    result = daily_usage(days=3)

    assert len(result["rows"]) == 3
    assert result["rows"][-1]["date"] == TODAY
    assert result["rows"][0]["date"] == TODAY - timedelta(days=2)


def test_weekly_usage_buckets_counts_by_iso_week(client):
    this_monday = TODAY - timedelta(days=TODAY.weekday())
    last_monday = this_monday - timedelta(weeks=1)
    old_monday = this_monday - timedelta(weeks=3)

    _create_log(occurred_at=datetime.combine(this_monday, datetime.min.time()))
    _create_log(
        occurred_at=datetime.combine(
            this_monday + timedelta(days=2), datetime.min.time()
        )
    )
    _create_log(occurred_at=datetime.combine(last_monday, datetime.min.time()))
    _create_log(occurred_at=datetime.combine(old_monday, datetime.min.time()))

    result = weekly_usage()
    rows = result["rows"]

    assert len(rows) == 8
    assert [row["week_start"] for row in rows] == [
        this_monday - timedelta(weeks=7 - offset) for offset in range(8)
    ]
    assert rows[-1]["week_start"] == this_monday
    assert rows[-1]["count"] == 2
    assert rows[-2]["week_start"] == last_monday
    assert rows[-2]["count"] == 1
    assert rows[-3]["count"] == 0

    iso_year, iso_week, _ = this_monday.isocalendar()
    assert rows[-1]["label"] == f"{iso_year}-W{iso_week:02d}"


def test_weekly_usage_respects_weeks_window(client):
    this_monday = TODAY - timedelta(days=TODAY.weekday())

    result = weekly_usage(weeks=2)

    assert len(result["rows"]) == 2
    assert result["rows"][-1]["week_start"] == this_monday
    assert result["rows"][0]["week_start"] == this_monday - timedelta(weeks=1)


def test_page_renders_daily_table_with_dates_and_counts(client, login_as):
    login_as("AUDITOR")
    _create_log(occurred_at=datetime.combine(TODAY, datetime.min.time()))
    _create_log(occurred_at=datetime.combine(TODAY, datetime.min.time()))

    response = client.get("/statistics")

    assert_status(response, 200)
    body = response.get_data(as_text=True)
    assert "Daily usage" in body
    assert "Weekly usage" in body
    assert TODAY.strftime("%Y-%m-%d") in body


def test_usage_fragment_route_renders_daily_and_weekly(client, login_as):
    login_as("AUDITOR")
    _create_log(occurred_at=datetime.combine(TODAY, datetime.min.time()))

    response = client.get("/statistics/usage", headers={"HX-Request": "true"})

    assert_status(response, 200)
    body = response.get_data(as_text=True)
    assert "Daily usage" in body
    assert "Weekly usage" in body


def test_usage_fragment_route_without_hx_header_is_404(client, login_as):
    login_as("AUDITOR")

    response = client.get("/statistics/usage")

    assert_status(response, 404)


def test_room_usage_sums_booked_hours_per_room(client):
    room = _create_room()
    day_start = datetime.combine(TODAY, datetime.min.time())
    _create_booking(
        room,
        start_date=day_start + timedelta(hours=10),
        end_date=day_start + timedelta(hours=12),
    )

    result = room_usage()
    row = next(r for r in result["rows"] if r["room"].id == room.id)

    assert row["booked_hours"] == 2.0
    assert row["maintenance_hours"] == 0.0
    assert row["no_shows"] == 0


def test_room_usage_clips_booking_hours_at_window_start(client):
    room = _create_room()
    _create_booking(
        room,
        start_date=USAGE_WINDOW_START - timedelta(hours=2),
        end_date=USAGE_WINDOW_START + timedelta(hours=3),
    )

    result = room_usage()
    row = next(r for r in result["rows"] if r["room"].id == room.id)

    assert row["booked_hours"] == 3.0


def test_room_usage_clips_maintenance_hours_at_window_start(client):
    room = _create_room()
    _create_maintenance_slot(
        room,
        start_date=USAGE_WINDOW_START - timedelta(hours=5),
        end_date=USAGE_WINDOW_START + timedelta(hours=1),
    )

    result = room_usage()
    row = next(r for r in result["rows"] if r["room"].id == room.id)

    assert row["maintenance_hours"] == 1.0


def test_room_usage_counts_no_show_with_start_date_in_window(client):
    room = _create_room()
    _create_booking(
        room, state="NO_SHOW", start_date=NOW, end_date=NOW + timedelta(hours=1)
    )

    result = room_usage()
    row = next(r for r in result["rows"] if r["room"].id == room.id)

    assert row["no_shows"] == 1


def test_room_usage_excludes_no_show_with_start_date_before_window(client):
    room = _create_room()
    _create_booking(
        room,
        state="NO_SHOW",
        start_date=USAGE_WINDOW_START - timedelta(hours=2),
        end_date=USAGE_WINDOW_START + timedelta(hours=1),
    )

    result = room_usage()
    row = next(r for r in result["rows"] if r["room"].id == room.id)

    assert row["no_shows"] == 0


def test_room_usage_zero_row_for_room_with_no_activity(client):
    room = _create_room()

    result = room_usage()
    row = next(r for r in result["rows"] if r["room"].id == room.id)

    assert row["booked_hours"] == 0.0
    assert row["maintenance_hours"] == 0.0
    assert row["no_shows"] == 0
    assert row["occupancy_pct"] == 0.0


def test_room_usage_occupancy_pct_relative_to_default_window(client):
    room = _create_room()
    day_start = datetime.combine(TODAY, datetime.min.time())
    _create_booking(
        room, start_date=day_start, end_date=day_start + timedelta(hours=12)
    )

    result = room_usage()
    row = next(r for r in result["rows"] if r["room"].id == room.id)

    assert row["booked_hours"] == 12.0
    assert row["occupancy_pct"] == 1.7


def test_room_usage_occupancy_pct_uses_custom_days_window(client):
    room = _create_room()
    day_start = datetime.combine(TODAY, datetime.min.time())
    _create_booking(
        room, start_date=day_start, end_date=day_start + timedelta(hours=24)
    )

    result = room_usage(days=10)
    row = next(r for r in result["rows"] if r["room"].id == room.id)

    assert result["days"] == 10
    assert row["booked_hours"] == 24.0
    assert row["occupancy_pct"] == 10.0


def test_room_usage_does_not_return_max_key(client):
    _create_room()

    result = room_usage()

    assert "max" not in result


def test_room_usage_rows_ordered_by_room_code(client):
    room_b = _create_room(code="STZZZ")
    room_a = _create_room(code="STAAA")

    result = room_usage()
    codes = [row["room"].code for row in result["rows"]]

    assert codes.index(room_a.code) < codes.index(room_b.code)


def test_key_usage_counts_pickups_and_distinguishes_adhoc(client):
    room = _create_room()
    key = _create_key(room)
    booking = _create_booking(room)
    _create_key_transaction(key, booking_id=None)
    _create_key_transaction(key, booking_id=None)
    _create_key_transaction(key, booking_id=booking.id)

    result = key_usage()
    row = next(r for r in result["rows"] if r["key"].id == key.id)

    assert row["pickups"] == 3
    assert row["adhoc"] == 2


def test_key_usage_ignores_transactions_before_window(client):
    room = _create_room()
    key = _create_key(room)
    _create_key_transaction(key, issued_at=USAGE_WINDOW_START - timedelta(days=1))

    result = key_usage()
    row = next(r for r in result["rows"] if r["key"].id == key.id)

    assert row["pickups"] == 0
    assert row["adhoc"] == 0


def test_key_usage_zero_row_for_key_with_no_activity(client):
    room = _create_room()
    key = _create_key(room)

    result = key_usage()
    row = next(r for r in result["rows"] if r["key"].id == key.id)

    assert row["pickups"] == 0
    assert row["adhoc"] == 0
    assert row["no_shows"] == 0


def test_key_usage_non_master_key_only_counts_own_room_no_shows(client):
    room_a = _create_room()
    room_b = _create_room()
    key = _create_key(room_a, is_master_key=False)
    _create_booking(room_a, state="NO_SHOW")
    _create_booking(room_b, state="NO_SHOW")

    result = key_usage()
    row = next(r for r in result["rows"] if r["key"].id == key.id)

    assert row["no_shows"] == 1


def test_key_usage_master_key_aggregates_no_shows_across_keys_rooms(client):
    room_a = _create_room()
    room_b = _create_room()
    key = _create_key(room_a, is_master_key=True)
    key.rooms.append(room_b)
    db.session.commit()
    _create_booking(room_a, state="NO_SHOW")
    _create_booking(room_b, state="NO_SHOW")

    result = key_usage()
    row = next(r for r in result["rows"] if r["key"].id == key.id)

    assert row["no_shows"] == 2


def test_key_usage_totals_all_adhoc(client):
    room = _create_room()
    key = _create_key(room)
    _create_key_transaction(key, booking_id=None)
    _create_key_transaction(key, booking_id=None)
    _create_key_transaction(key, booking_id=None)

    result = key_usage()

    assert result["total_pickups"] == 3
    assert result["total_adhoc"] == 3
    assert result["total_linked"] == 0


def test_key_usage_totals_all_linked(client):
    room = _create_room()
    key = _create_key(room)
    booking = _create_booking(room)
    _create_key_transaction(key, booking_id=booking.id)
    _create_key_transaction(key, booking_id=booking.id)
    _create_key_transaction(key, booking_id=booking.id)

    result = key_usage()

    assert result["total_pickups"] == 3
    assert result["total_adhoc"] == 0
    assert result["total_linked"] == 3


def test_key_usage_totals_mixed(client):
    room = _create_room()
    key = _create_key(room)
    booking = _create_booking(room)
    _create_key_transaction(key, booking_id=None)
    _create_key_transaction(key, booking_id=None)
    _create_key_transaction(key, booking_id=booking.id)
    _create_key_transaction(key, booking_id=booking.id)
    _create_key_transaction(key, booking_id=booking.id)

    result = key_usage()

    assert result["total_pickups"] == 5
    assert result["total_adhoc"] == 2
    assert result["total_linked"] == 3


def test_key_usage_totals_zero_transactions(client):
    result = key_usage()

    assert result["total_pickups"] == 0
    assert result["total_adhoc"] == 0
    assert result["total_linked"] == 0


def test_rooms_route_rejects_unauthenticated_request(client):
    mark_installed()

    response = client.get("/statistics/rooms", headers={"HX-Request": "true"})

    assert_status(response, 401)


def test_rooms_route_rejects_non_auditor_role(client, login_as):
    login_as("REQUESTER")

    response = client.get("/statistics/rooms", headers={"HX-Request": "true"})

    assert_status(response, 403)


def test_rooms_route_auditor_can_access(client, login_as):
    login_as("AUDITOR")
    room = _create_room()

    response = client.get("/statistics/rooms", headers={"HX-Request": "true"})

    assert_status(response, 200)
    assert room.code in response.get_data(as_text=True)


def test_rooms_route_renders_occupancy_column_and_percentage(client, login_as):
    login_as("AUDITOR")
    room = _create_room()
    day_start = datetime.combine(TODAY, datetime.min.time())
    _create_booking(
        room, start_date=day_start, end_date=day_start + timedelta(hours=12)
    )

    response = client.get("/statistics/rooms", headers={"HX-Request": "true"})

    assert_status(response, 200)
    body = response.get_data(as_text=True)
    assert "Occupancy" in body
    assert "1.7%" in body


def test_rooms_route_admin_can_access(client, login_as):
    login_as("ADMIN")

    response = client.get("/statistics/rooms", headers={"HX-Request": "true"})

    assert_status(response, 200)


def test_rooms_route_without_hx_header_is_404(client, login_as):
    login_as("AUDITOR")

    response = client.get("/statistics/rooms")

    assert_status(response, 404)


def test_keys_route_rejects_unauthenticated_request(client):
    mark_installed()

    response = client.get("/statistics/keys", headers={"HX-Request": "true"})

    assert_status(response, 401)


def test_keys_route_rejects_non_auditor_role(client, login_as):
    login_as("REQUESTER")

    response = client.get("/statistics/keys", headers={"HX-Request": "true"})

    assert_status(response, 403)


def test_keys_route_auditor_can_access(client, login_as):
    login_as("AUDITOR")
    room = _create_room()
    key = _create_key(room)

    response = client.get("/statistics/keys", headers={"HX-Request": "true"})

    assert_status(response, 200)
    assert key.tag in response.get_data(as_text=True)


def test_keys_route_renders_pickup_type_card_with_mix(client, login_as):
    login_as("AUDITOR")
    room = _create_room()
    key = _create_key(room)
    booking = _create_booking(room)
    _create_key_transaction(key, booking_id=None)
    _create_key_transaction(key, booking_id=None)
    _create_key_transaction(key, booking_id=booking.id)
    _create_key_transaction(key, booking_id=booking.id)
    _create_key_transaction(key, booking_id=booking.id)

    response = client.get("/statistics/keys", headers={"HX-Request": "true"})

    assert_status(response, 200)
    body = response.get_data(as_text=True)
    assert "Pickup type" in body
    assert "conic-gradient" in body
    assert "Adhoc: 2 (40%)" in body
    assert "Linked to booking: 3 (60%)" in body


def test_keys_route_zero_pickups_shows_no_pickups_message(client, login_as):
    login_as("AUDITOR")
    _create_room()

    response = client.get("/statistics/keys", headers={"HX-Request": "true"})

    assert_status(response, 200)
    body = response.get_data(as_text=True)
    assert "No pickups recorded." in body
    assert "Adhoc: 0 (0%)" in body
    assert "Linked to booking: 0 (0%)" in body


def test_keys_route_admin_can_access(client, login_as):
    login_as("ADMIN")

    response = client.get("/statistics/keys", headers={"HX-Request": "true"})

    assert_status(response, 200)


def test_keys_route_without_hx_header_is_404(client, login_as):
    login_as("AUDITOR")

    response = client.get("/statistics/keys")

    assert_status(response, 404)
