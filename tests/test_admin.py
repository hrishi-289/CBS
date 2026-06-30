import json

from app.models import Kiosk, Room, Setting, User
from conftest import fpost, login


def test_non_admin_gets_403(as_alice):
    assert as_alice.get("/admin/rooms").status_code == 403


def test_room_create_with_attributes(as_admin, app):
    res = fpost(
        as_admin,
        "/admin/rooms/create",
        {
            "name": "War Room",
            "location_id": "1",
            "capacity": "10",
            "subtitle": "Basement",
            "amenities": "Projector, Big table",
            "open_hour": "9",
            "close_hour": "18",
            "slot_minutes": "30",
            "advance_days": "14",
            "active": "on",
        },
    )
    assert res.status_code == 200
    room = Room.query.filter_by(name="War Room").first()
    assert room.advance_days == 14
    assert room.amenities == ["Projector", "Big table"]
    assert (room.open_min, room.close_min) == (540, 1080)


def test_user_create_and_self_demotion_guard(as_admin, app):
    fpost(
        as_admin,
        "/admin/users/create",
        {"username": "dave", "password": "pw", "role": "user", "company": "ACME"},
    )
    assert User.query.filter_by(username="dave").first() is not None

    me = User.query.filter_by(username="admin").first()
    fpost(as_admin, f"/admin/users/{me.id}/edit", {"role": "user", "active": "on"})
    assert User.query.filter_by(username="admin").first().role == "admin"  # unchanged

    # Delete Dave user
    dave = User.query.filter_by(username="dave").first()
    res = fpost(as_admin, f"/admin/users/{dave.id}/delete")
    assert res.status_code == 200
    assert User.query.filter_by(username="dave").first() is None

    # Cannot delete self
    res = fpost(as_admin, f"/admin/users/{me.id}/delete")
    assert res.status_code == 200
    assert User.query.filter_by(username="admin").first() is not None


def test_kiosk_create_caps_rooms_at_four(as_admin, app):
    data = {"name": "Wall Pi", "orientation": "portrait", "active": "on"}
    for i in range(1, 5):
        data[f"room_id_{i}"] = "1"
        data[f"direction_{i}"] = f"dir{i}"
    fpost(as_admin, "/admin/kiosks/create", data)
    kiosk = Kiosk.query.first()
    assert kiosk.orientation == "portrait"
    assert len(json.loads(kiosk.rooms_json)) == 4


def test_azure_settings_blank_secret_keeps_old(as_admin, app):
    fpost(
        as_admin,
        "/admin/settings",
        {"azure_enabled": "on", "tenant_id": "t", "client_id": "c", "client_secret": "shh"},
    )
    assert Setting.get("azure_client_secret") == "shh"
    fpost(
        as_admin,
        "/admin/settings",
        {"azure_enabled": "on", "tenant_id": "t2", "client_id": "c", "client_secret": ""},
    )
    assert Setting.get("azure_client_secret") == "shh"
    assert Setting.get("azure_tenant_id") == "t2"


def test_location_create_with_rooms(as_admin, app):
    from app.models import Location, Room
    res = fpost(
        as_admin,
        "/admin/locations/create",
        {
            "name": "HQ Floor 4",
            "notes": "East Wing",
            "num_rooms": "3"
        }
    )
    assert res.status_code == 200
    loc = Location.query.filter_by(name="HQ Floor 4").first()
    assert loc is not None
    assert loc.notes == "East Wing"
    assert loc.rooms.count() == 3
    
    rooms = loc.rooms.order_by(Room.name).all()
    assert rooms[0].name == "Room 1"
    assert rooms[1].name == "Room 2"
    assert rooms[2].name == "Room 3"


def test_admin_cannot_delete_past_booking(as_admin, app):
    from datetime import date
    from app import db
    from app.models import Booking
    past_booking = Booking(
        room_id=1,
        user_id=2,
        date=date(2020, 1, 1),
        start_min=600,
        end_min=660,
        title="Old Meeting"
    )
    db.session.add(past_booking)
    db.session.commit()
    
    res = fpost(as_admin, f"/admin/bookings/{past_booking.id}/delete")
    assert res.status_code == 200
    assert Booking.query.get(past_booking.id) is not None


def test_admin_email_validation(as_admin, app):
    # Creating a user with invalid email format should fail
    res = fpost(
        as_admin,
        "/admin/users/create",
        {"username": "evan", "password": "pw", "email": "invalidemailformat"},
    )
    assert User.query.filter_by(username="evan").first() is None
    
    # Correct email format should succeed
    res = fpost(
        as_admin,
        "/admin/users/create",
        {"username": "evan", "password": "pw", "email": "evan@gmail.com"},
    )
    assert User.query.filter_by(username="evan").first() is not None



