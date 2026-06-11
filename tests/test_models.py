from datetime import date, timedelta

from app import db
from app.models import Booking, Room, Setting, User


def test_password_hashing(app):
    u = User.query.filter_by(username="alice").first()
    assert u.check_password("pw")
    assert not u.check_password("nope")
    azure = User(username="x@corp.com", auth_source="azure")
    assert not azure.check_password("anything")


def test_overlap_edges(app):
    room = Room.query.first()
    alice = User.query.filter_by(username="alice").first()
    d = date.today() + timedelta(days=1)
    db.session.add(
        Booking(room_id=room.id, user_id=alice.id, date=d, start_min=600, end_min=660, title="t")
    )
    db.session.commit()
    assert Booking.overlaps(room.id, d, 630, 690)          # straddles end
    assert Booking.overlaps(room.id, d, 570, 630)          # straddles start
    assert not Booking.overlaps(room.id, d, 660, 720)      # touching edge ok
    assert not Booking.overlaps(room.id, d, 540, 600)      # touching edge ok
    assert not Booking.overlaps(room.id, d + timedelta(days=1), 600, 660)  # other day


def test_settings_helpers(app):
    assert Setting.get("missing", "dflt") == "dflt"
    Setting.set("k", "v")
    assert Setting.get("k") == "v"
    Setting.set("k", "")
    assert Setting.get("k", "dflt") == "dflt"
