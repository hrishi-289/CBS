from app import db
from app.models import Setting, User
from conftest import csrf_token, login


def test_local_login_success(client):
    res = login(client, "alice")
    assert res.status_code == 200
    assert b"login" not in res.request.path.encode()


def test_local_login_bad_password(client):
    client.get("/login")
    res = client.post(
        "/login",
        data={"username": "alice", "password": "wrong", "csrf_token": csrf_token(client)},
        follow_redirects=True,
    )
    assert b"Wrong name on the note" in res.data


def test_inactive_user_rejected(client, app):
    User.query.filter_by(username="alice").update({"active": False})
    db.session.commit()
    res = login(client, "alice")
    assert b"Wrong name on the note" in res.data


def test_azure_start_unconfigured_redirects_to_login(client):
    res = client.get("/auth/azure")
    assert res.status_code == 302
    assert "/login" in res.headers["Location"]


def _configure_azure():
    Setting.set("azure_enabled", "1")
    Setting.set("azure_tenant_id", "tid")
    Setting.set("azure_client_id", "cid")
    Setting.set("azure_client_secret", "sec")


def test_azure_callback_provisions_user(client, app, monkeypatch):
    _configure_azure()

    class FakeMsal:
        def initiate_auth_code_flow(self, scopes, redirect_uri):
            return {"auth_uri": "https://login.microsoftonline.com/fake", "state": "s"}

        def acquire_token_by_auth_code_flow(self, flow, args):
            return {"id_token_claims": {"preferred_username": "Carol@Corp.com", "name": "Carol C"}}

    import app.auth as auth_mod

    monkeypatch.setattr(auth_mod, "_msal_app", lambda cfg: FakeMsal())

    res = client.get("/auth/azure")
    assert res.status_code == 302
    res = client.get("/auth/azure/callback?code=x&state=s")
    assert res.status_code == 302
    user = User.query.filter_by(username="carol@corp.com").first()
    assert user is not None
    assert user.auth_source == "azure"
    assert user.name == "Carol C"


def test_logout(client):
    login(client, "alice")
    res = client.get("/profile")
    assert res.status_code == 200
    
    res = client.get("/logout", follow_redirects=True)
    assert res.status_code == 200
    assert "login" in res.request.path
    
    res = client.get("/profile")
    assert res.status_code == 302

