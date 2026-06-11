def test_anonymous_root_redirects_to_login(client):
    res = client.get("/")
    assert res.status_code == 302
    assert "/login" in res.headers["Location"]


def test_mutating_request_without_csrf_rejected(as_alice):
    res = as_alice.post("/api/room/1/bookings", json={"title": "x"})
    assert res.status_code == 400
