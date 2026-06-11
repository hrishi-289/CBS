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
