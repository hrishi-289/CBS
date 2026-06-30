from datetime import date, timedelta

from app import db
from app.models import Booking, Room, User
from conftest import jdelete, jpost, login, jput

TOMORROW = lambda: (date.today() + timedelta(days=1)).isoformat()


def make(client, **over):
    payload = {
        "date": TOMORROW(),
        "start_min": 600,
        "end_min": 660,
        "title": "Design crit",
        "color": "#FFD60A",
        "show_name": False,
        "show_contact": False,
    }
    payload.update(over)
    return jpost(client, "/api/room/1/bookings", payload)


def test_create_booking(as_alice):
    res = make(as_alice)
    assert res.status_code == 201
    body = res.get_json()
    assert body["company"] == "ACME" and body["department"] == "Design"
    assert body["mine"] is True
    assert "name" not in body and "qr_url" not in body


def test_validation_rules(as_alice):
    assert make(as_alice, title="  ").status_code == 400
    assert make(as_alice, date="2020-01-01").status_code == 400          # past day
    far = (date.today() + timedelta(days=30)).isoformat()
    assert make(as_alice, date=far).status_code == 400                   # beyond advance_days
    assert make(as_alice, start_min=605, end_min=665).status_code == 400 # not snapped
    assert make(as_alice, start_min=660, end_min=600).status_code == 400 # inverted
    assert make(as_alice, start_min=420, end_min=480).status_code == 400 # before open
    assert make(as_alice, start_min=1170, end_min=1230).status_code == 400  # past close
    assert make(as_alice, start_min=600, end_min=780).status_code == 400  # exceeds 2 hours max limit


def test_past_slot_today_rejected(as_alice, monkeypatch):
    import app.api as api_mod

    class FakeDT:
        @staticmethod
        def now():
            from datetime import datetime

            return datetime.combine(date.today(), datetime.min.time()).replace(hour=12)

    monkeypatch.setattr(api_mod, "datetime", FakeDT)
    res = make(as_alice, date=date.today().isoformat(), start_min=600, end_min=660)
    assert res.status_code == 400
    res = make(as_alice, date=date.today().isoformat(), start_min=750, end_min=810)
    assert res.status_code == 201


def test_overlap_conflict(as_alice):
    assert make(as_alice).status_code == 201
    res = make(as_alice, start_min=630, end_min=690)
    assert res.status_code == 409
    assert "already has a note" in res.get_json()["error"]


def test_only_owner_or_admin_can_delete(client, app):
    login(client, "alice")
    bid = make(client).get_json()["id"]
    client.get("/logout")

    login(client, "bob")
    assert jdelete(client, f"/api/bookings/{bid}").status_code == 403
    client.get("/logout")

    login(client, "admin")
    assert jdelete(client, f"/api/bookings/{bid}").status_code == 200


def test_privacy_flags_and_phone_never_leaks(client, app):
    login(client, "alice")
    res = make(client, show_name=True, show_contact=True)
    body = res.get_json()
    assert body["name"] == "Alice"
    assert body["has_contact"] is True and "qr_url" in body
    client.get("/logout")

    login(client, "bob")
    listing = client.get(f"/api/room/1/bookings?date={TOMORROW()}").get_json()
    note = listing["bookings"][0]
    assert "+1555" not in str(listing)  # raw phone never serialized
    assert note["mine"] is False and note["can_remove"] is False


def test_contact_requires_phone_on_profile(client, app):
    login(client, "bob")  # bob has no phone
    body = make(client, show_contact=True).get_json()
    assert body["has_contact"] is False and "qr_url" not in body


def test_cannot_delete_completed_booking(client, app):
    from datetime import date
    login(client, "alice")
    
    with app.app_context():
        past_booking = Booking(
            room_id=1,
            user_id=2,
            date=date(2020, 1, 1),
            start_min=600,
            end_min=660,
            title="Completed Sync",
            color="#FFD60A"
        )
        db.session.add(past_booking)
        db.session.commit()
        bid = past_booking.id
        
    res = jdelete(client, f"/api/bookings/{bid}")
    assert res.status_code == 400
    assert "Cannot cancel a completed meeting." in res.get_json()["error"]


def test_booking_resize_and_slots_constraint(client, app):
    # Enable min_booking_hours to 3 for room 1
    with app.app_context():
        room = db.session.get(Room, 1)
        room.min_booking_hours = 3.0
        room.max_booking_hours = 4.0
        db.session.commit()

    # 1. Create a 3-hour parent booking as Alice (600 to 780, i.e. 10:00 to 13:00)
    login(client, "alice")
    res = jpost(client, "/api/room/1/bookings", {
        "date": TOMORROW(),
        "start_min": 600,
        "end_min": 780,
        "title": "Parent Booking"
    })
    assert res.status_code == 201
    parent_id = res.get_json()["id"]

    # Log out Alice, log in Bob
    client.get("/logout")
    login(client, "bob")

    # 2. Bob requests a slot (600 to 660)
    res = jpost(client, f"/api/bookings/{parent_id}/slot-request", {
        "start_min": 600,
        "end_min": 660,
        "title": "Bob Slot"
    })
    assert res.status_code == 201
    req_id = res.get_json()["request_id"]

    # Log out Bob, log in Alice
    client.get("/logout")
    login(client, "alice")

    # Accept the slot request
    res = jpost(client, f"/api/slot-requests/{req_id}/accept")
    assert res.status_code == 200

    # 3. Alice tries to resize parent booking (600 to 750) -> should fail
    # because it is a major booking (duration 180) that has slot bookings
    res = jput(client, f"/api/bookings/{parent_id}", {
        "start_min": 600,
        "end_min": 750
    })
    assert res.status_code == 400
    assert "Cannot move or resize a major booking that has slot bookings" in res.get_json()["error"]

    # 6. Alice deletes the parent booking
    res = jdelete(client, f"/api/bookings/{parent_id}")
    assert res.status_code == 200

    # 7. Verify that the parent booking is gone, but Bob's slot booking is still there and has parent_id = None
    with app.app_context():
        parent = db.session.get(Booking, parent_id)
        assert parent is None

        slots = Booking.query.filter_by(user_id=3).all()
        assert len(slots) == 1
        assert slots[0].parent_id is None
        bob_booking_id = slots[0].id

    # 8. Log in as Bob and resize the independent booking to be a major booking (600 to 780, i.e. 3 hours) -> should succeed
    client.get("/logout")
    login(client, "bob")

    res = jput(client, f"/api/bookings/{bob_booking_id}", {
        "start_min": 600,
        "end_min": 780
    })
    assert res.status_code == 200

    # 9. Since it does not have slot bookings inside it, Bob should still be allowed to move or resize it
    res = jput(client, f"/api/bookings/{bob_booking_id}", {
        "start_min": 660,
        "end_min": 840
    })
    assert res.status_code == 200


def test_live_booking_rules(client, app):
    from datetime import datetime
    now = datetime.now()
    now_min = now.hour * 60 + now.minute
    
    with app.app_context():
        # Ensure room open_min / close_min are default 8:00 AM (480) to 10:00 PM (1320)
        room = db.session.get(Room, 1)
        room.open_min = 480
        room.close_min = 1320
        room.max_booking_hours = 4.0
        db.session.commit()
        
        # Calculate snap points for starts in the past and ends in the future
        start_min = ((now_min - 60) // 30) * 30
        end_min = start_min + 180
        if start_min < 480:
            start_min = 480
            end_min = 660
            
        booking = Booking(
            room_id=1,
            user_id=2, # Alice
            date=date.today(),
            start_min=start_min,
            end_min=end_min,
            title="Live Meeting",
            color="#FFD60A"
        )
        db.session.add(booking)
        db.session.commit()
        booking_id = booking.id

    # Log in as Alice
    login(client, "alice")

    # 1. Live meeting can be updated/resized (end time increased) even if start time is in the past
    res = jput(client, f"/api/bookings/{booking_id}", {
        "start_min": start_min,
        "end_min": end_min + 30
    })
    assert res.status_code == 200, res.get_json()

    # Log out Alice, log in Bob
    client.get("/logout")
    login(client, "bob")

    # 2. Rescheduling a live meeting is NOT allowed (returns 400)
    res = jpost(client, f"/api/bookings/{booking_id}/reschedule-request", {
        "proposed_date": TOMORROW(),
        "start_min": 600,
        "end_min": 660
    })
    assert res.status_code == 400, res.get_json()
    assert "Cannot reschedule a live or completed meeting." in res.get_json()["error"]

    # 3. Requesting a slot in the future segment of a live meeting is allowed
    future_start = ((now_min + 10) // 30 + 1) * 30
    future_end = future_start + 30
    if future_end <= end_min:
        res = jpost(client, f"/api/bookings/{booking_id}/slot-request", {
            "start_min": future_start,
            "end_min": future_end,
            "title": "Bob Live Slot"
        })
        assert res.status_code == 201

    # Log out Bob, log in Alice
    client.get("/logout")
    login(client, "alice")

    # 4. Deleting a live meeting is allowed
    res = jdelete(client, f"/api/bookings/{booking_id}")
    assert res.status_code == 200

