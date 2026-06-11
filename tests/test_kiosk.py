import json
from datetime import date

from app import db
from app.models import Booking, Kiosk, Room, User
from conftest import login


def make_kiosk(app, **over):
    room = Room.query.first()
    kiosk = Kiosk(
        name="Lobby Pi",
        rooms_json=json.dumps([{"room_id": room.id, "direction": "← down the hall"}]),
        **over,
    )
    db.session.add(kiosk)
    db.session.commit()
    return kiosk


def test_valid_token_anonymous_ok(client, app):
    kiosk = make_kiosk(app)
    assert client.get(f"/kiosk/{kiosk.token}").status_code == 200
    assert client.get("/kiosk/not-a-token").status_code == 404


def test_inactive_kiosk_404(client, app):
    kiosk = make_kiosk(app, active=False)
    assert client.get(f"/kiosk/{kiosk.token}").status_code == 404


def test_data_shape_and_privacy(client, app):
    kiosk = make_kiosk(app)
    alice = User.query.filter_by(username="alice").first()
    db.session.add(
        Booking(
            room_id=Room.query.first().id,
            user_id=alice.id,
            date=date.today(),
            start_min=600,
            end_min=660,
            title="standup",
            company="ACME",
            department="Design",
            show_contact=True,
        )
    )
    db.session.commit()
    data = client.get(f"/kiosk/{kiosk.token}/data").get_json()
    assert data["rooms"][0]["direction"] == "← down the hall"
    note = data["rooms"][0]["bookings"][0]
    assert note["company"] == "ACME"
    assert "k=" in note["qr_url"]  # kiosk can render the QR without a session
    assert "+1555" not in str(data)


def test_pinned_ip_redirects_root(client, app):
    kiosk = make_kiosk(app, pinned_ip="10.0.0.50")
    res = client.get("/", environ_base={"REMOTE_ADDR": "10.0.0.50"})
    assert res.status_code == 302
    assert f"/kiosk/{kiosk.token}" in res.headers["Location"]
    # other IPs still go to login
    res = client.get("/", environ_base={"REMOTE_ADDR": "10.0.0.99"})
    assert "/login" in res.headers["Location"]


def test_logged_in_user_not_hijacked_by_pinned_ip(client, app):
    make_kiosk(app, pinned_ip="127.0.0.1")
    login(client, "alice")
    res = client.get("/")
    assert "/kiosk/" not in (res.headers.get("Location") or "")
