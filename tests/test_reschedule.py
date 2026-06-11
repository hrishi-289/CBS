from datetime import date, timedelta

from app import db
from app.models import Booking, RescheduleRequest
from conftest import jpost, login

D1 = lambda: (date.today() + timedelta(days=1)).isoformat()


def book(client, start=600, end=660, **over):
    payload = {"date": D1(), "start_min": start, "end_min": end, "title": "sync", **over}
    return jpost(client, "/api/room/1/bookings", payload).get_json()


def ask(client, booking_id, start=720, end=780, msg="any chance?"):
    return jpost(
        client,
        f"/api/bookings/{booking_id}/reschedule-request",
        {"proposed_date": D1(), "start_min": start, "end_min": end, "message": msg},
    )


def test_full_lifecycle_accept(client, app):
    login(client, "alice")
    bid = book(client)["id"]
    client.get("/logout")

    login(client, "bob")
    res = ask(client, bid)
    assert res.status_code == 201
    rid = res.get_json()["request_id"]
    # bob can't accept someone else's request
    assert jpost(client, f"/api/requests/{rid}/accept").status_code == 403
    client.get("/logout")

    login(client, "alice")
    res = jpost(client, f"/api/requests/{rid}/accept")
    assert res.status_code == 200
    b = db.session.get(Booking, bid)
    assert (b.start_min, b.end_min) == (720, 780)
    assert db.session.get(RescheduleRequest, rid).status == "accepted"


def test_accept_with_conflict_409_and_decline(client, app):
    login(client, "alice")
    bid = book(client)["id"]
    book(client, start=720, end=780)  # occupies the proposed slot
    client.get("/logout")

    login(client, "bob")
    rid = ask(client, bid).get_json()["request_id"]
    rid2 = ask(client, bid, start=840, end=900).get_json()["request_id"]
    client.get("/logout")

    login(client, "alice")
    assert jpost(client, f"/api/requests/{rid}/accept").status_code == 409
    assert jpost(client, f"/api/requests/{rid2}/accept").status_code == 200
    # accepting one declines remaining pending siblings
    assert db.session.get(RescheduleRequest, rid).status == "declined"


def test_cannot_request_own_booking(as_alice):
    bid = book(as_alice)["id"]
    assert ask(as_alice, bid).status_code == 400


def test_qr_visibility(client, app):
    login(client, "alice")
    shown = book(client, show_contact=True)
    hidden = book(client, start=840, end=900)
    client.get("/logout")

    login(client, "bob")
    assert client.get(f"/api/qr/booking/{shown['id']}.png").status_code == 200
    assert client.get(f"/api/qr/booking/{shown['id']}.png").mimetype == "image/png"
    assert client.get(f"/api/qr/booking/{hidden['id']}.png").status_code == 404
