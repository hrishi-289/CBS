import pytest

from app import create_app, db
from app.models import Location, Room, User


@pytest.fixture()
def app():
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "SECRET_KEY": "test",
        }
    )
    with app.app_context():
        db.create_all()
        admin = User(username="admin", role="admin", name="Admin", company="ACME", department="IT", phone="+15550000001")
        admin.set_password("admin")
        alice = User(username="alice", name="Alice", company="ACME", department="Design", phone="+15550000002")
        alice.set_password("pw")
        bob = User(username="bob", name="Bob", company="Globex", department="Sales", phone="")
        bob.set_password("pw")
        loc = Location(name="HQ")
        db.session.add_all([admin, alice, bob, loc])
        db.session.flush()
        room = Room(location_id=loc.id, name="The Greenhouse", capacity=12, advance_days=7)
        db.session.add(room)
        db.session.commit()
        yield app


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, username, password="pw"):
    if username == "admin":
        password = "admin"
    client.get("/login")  # establish session
    csrf = csrf_token(client)
    return client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": csrf},
        follow_redirects=True,
    )


def csrf_token(client):
    with client.session_transaction() as sess:
        import secrets

        if "csrf_token" not in sess:
            sess["csrf_token"] = secrets.token_urlsafe(32)
        return sess["csrf_token"]


def jpost(client, url, data=None):
    return client.post(url, json=data or {}, headers={"X-CSRF": csrf_token(client)})


def jput(client, url, data=None):
    return client.put(url, json=data or {}, headers={"X-CSRF": csrf_token(client)})


def jdelete(client, url):
    return client.delete(url, headers={"X-CSRF": csrf_token(client)})


def fpost(client, url, data=None):
    data = dict(data or {})
    data["csrf_token"] = csrf_token(client)
    return client.post(url, data=data, follow_redirects=True)


@pytest.fixture()
def as_alice(client):
    login(client, "alice")
    return client


@pytest.fixture()
def as_admin(client):
    login(client, "admin")
    return client
