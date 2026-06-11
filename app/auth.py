from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user, logout_user

import msal

from app import db
from app.models import Setting, User

bp = Blueprint("auth", __name__)

AZURE_SCOPES = ["User.Read"]


def azure_config():
    cfg = {
        "enabled": Setting.get("azure_enabled") == "1",
        "tenant_id": Setting.get("azure_tenant_id"),
        "client_id": Setting.get("azure_client_id"),
        "client_secret": Setting.get("azure_client_secret"),
    }
    cfg["ready"] = cfg["enabled"] and cfg["tenant_id"] and cfg["client_id"] and cfg["client_secret"]
    return cfg


def _msal_app(cfg):
    return msal.ConfidentialClientApplication(
        cfg["client_id"],
        client_credential=cfg["client_secret"],
        authority="https://login.microsoftonline.com/" + cfg["tenant_id"],
    )


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))
    if request.method == "POST":
        username = (request.form.get("username") or "").strip().lower()
        password = request.form.get("password") or ""
        user = User.query.filter(db.func.lower(User.username) == username).first()
        if user and user.auth_source == "local" and user.active and user.check_password(password):
            login_user(user)
            return redirect(request.args.get("next") or url_for("main.index"))
        flash("Wrong name on the note — check your username and password.", "error")
    return render_template("login.html", azure_ready=azure_config()["ready"])


@bp.route("/logout")
def logout():
    logout_user()
    return redirect(url_for("auth.login"))


@bp.route("/auth/azure")
def azure_start():
    cfg = azure_config()
    if not cfg["ready"]:
        flash("Microsoft sign-in is not configured.", "error")
        return redirect(url_for("auth.login"))
    flow = _msal_app(cfg).initiate_auth_code_flow(
        AZURE_SCOPES, redirect_uri=url_for("auth.azure_callback", _external=True)
    )
    session["azure_flow"] = flow
    return redirect(flow["auth_uri"])


@bp.route("/auth/azure/callback")
def azure_callback():
    cfg = azure_config()
    flow = session.pop("azure_flow", None)
    if not cfg["ready"] or not flow:
        flash("Microsoft sign-in failed — try again.", "error")
        return redirect(url_for("auth.login"))
    try:
        result = _msal_app(cfg).acquire_token_by_auth_code_flow(flow, request.args)
    except ValueError:
        result = {}
    claims = result.get("id_token_claims")
    if not claims:
        flash("Microsoft sign-in failed: " + str(result.get("error_description", "no token")), "error")
        return redirect(url_for("auth.login"))

    username = (claims.get("preferred_username") or claims.get("upn") or "").lower()
    if not username:
        flash("Microsoft account has no usable username.", "error")
        return redirect(url_for("auth.login"))

    user = User.query.filter(db.func.lower(User.username) == username).first()
    if user is None:
        user = User(
            username=username,
            email=username if "@" in username else "",
            auth_source="azure",
            name=claims.get("name", ""),
        )
        db.session.add(user)
        db.session.commit()
    if not user.active:
        flash("Your account is deactivated.", "error")
        return redirect(url_for("auth.login"))
    login_user(user)
    return redirect(url_for("main.index"))
