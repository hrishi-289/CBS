from datetime import date, timedelta

from app import db
from app.models import Booking, Room, User
from conftest import jdelete, jpost, login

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
