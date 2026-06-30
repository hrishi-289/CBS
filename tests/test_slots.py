from datetime import date, timedelta
from app import db
from app.models import Booking, Room, User, SlotRequest
from conftest import jpost, login, fpost, jput


def make_parent(client, **over):
    payload = {
        "date": (date.today() + timedelta(days=2)).isoformat(),
        "start_min": 600,
        "end_min": 780,  # 3 hours (600 to 780)
        "title": "Big Sync",
        "color": "#FFD60A",
        "show_name": False,
        "show_contact": False,
    }
    payload.update(over)
    return jpost(client, "/api/room/1/bookings", payload)


def test_slot_booking_rules(client, app):
    # Enable min_booking_hours to 3 for room 1
    with app.app_context():
        room = db.session.get(Room, 1)
        room.min_booking_hours = 3.0
        room.max_booking_hours = 4.0
        db.session.commit()

    # 1. Create a 3-hour parent booking as Alice
    login(client, "alice")
    res = make_parent(client, start_min=600, end_min=780)
    assert res.status_code == 201
    parent_id = res.get_json()["id"]

    # Log out Alice, log in Bob
    client.get("/logout")
    login(client, "bob")

    # 2. Try to request a slot that doesn't fit in parent (e.g. 570 to 630) -> should fail
    res = jpost(client, f"/api/bookings/{parent_id}/slot-request", {
        "start_min": 570,
        "end_min": 630,
        "title": "Bob Slot"
    })
    assert res.status_code == 400
    assert "slot must fit entirely within the parent meeting timing" in res.get_json()["error"]

    # 3. Try to request a slot with duration exceeding max limit (e.g. 90 mins) -> should fail
    res = jpost(client, f"/api/bookings/{parent_id}/slot-request", {
        "start_min": 600,
        "end_min": 690,
        "title": "Bob Slot"
    })
    assert res.status_code == 400
    assert "slot duration cannot exceed 1.0 hours" in res.get_json()["error"]

    # 4. Request a valid slot (60 mins: 600 to 660) -> should succeed
    res = jpost(client, f"/api/bookings/{parent_id}/slot-request", {
        "start_min": 600,
        "end_min": 660,
        "title": "Bob Slot",
        "show_name": True,
        "show_contact": True
    })
    assert res.status_code == 201
    req_id = res.get_json()["request_id"]

    # Log out Bob, log in Alice (owner of parent)
    client.get("/logout")
    login(client, "alice")

    # 5. Resolve slot request -> accept
    res = jpost(client, f"/api/slot-requests/{req_id}/accept")
    assert res.status_code == 200

    # 6. Verify that slot booking is created and has parent_id, show_name, and show_contact
    with app.app_context():
        slot = Booking.query.filter_by(parent_id=parent_id).first()
        assert slot is not None
        assert slot.title == "Bob Slot"
        assert slot.start_min == 600
        assert slot.end_min == 660
        assert slot.user_id == 3  # Bob's ID
        assert slot.show_name is True
        assert slot.show_contact is True

    # Log out Alice, log in Bob
    client.get("/logout")
    login(client, "bob")

    # 7. Try to request another slot (e.g. 30 mins) in same parent when limit (60 mins) is fully booked -> should fail
    res = jpost(client, f"/api/bookings/{parent_id}/slot-request", {
        "start_min": 660,
        "end_min": 690,
        "title": "Bob Second Slot"
    })
    assert res.status_code == 400
    assert "This meeting has already reached its slot booking limit." in res.get_json()["error"]

    # 8. Try to move slot booking (ID: slot.id) within parent bounds -> should succeed
    with app.app_context():
        slot = Booking.query.filter_by(parent_id=parent_id).first()
        slot_id = slot.id

    # Move to 630 - 690 (fully within parent bounds 600 - 780)
    res = jput(client, f"/api/bookings/{slot_id}", {
        "start_min": 630,
        "end_min": 690
    })
    assert res.status_code == 200

    # 9. Try to move slot booking outside parent bounds -> should fail
    # Move to 750 - 810 (exceeds parent end time of 780)
    res = jput(client, f"/api/bookings/{slot_id}", {
        "start_min": 750,
        "end_min": 810
    })
    assert res.status_code == 400
    assert "slot must fit entirely within the parent meeting timing" in res.get_json()["error"]
