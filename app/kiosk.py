from datetime import datetime

from flask import Blueprint, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from app.api import note_dict
from app.models import Booking, Kiosk, today

bp = Blueprint("kiosk", __name__)


@bp.before_app_request
def pinned_ip_redirect():
    """A registered companion device hitting the root URL goes straight to its board."""
    if request.path != "/" or request.method != "GET" or current_user.is_authenticated:
        return None
    ip = request.remote_addr or ""
    if not ip:
        return None
    kiosk = Kiosk.query.filter_by(pinned_ip=ip, active=True).first()
    if kiosk:
        return redirect(url_for("kiosk.display", token=kiosk.token))
    return None


def _kiosk_or_404(token):
    return Kiosk.query.filter_by(token=token, active=True).first_or_404()


@bp.route("/kiosk/<token>")
def display(token):
    kiosk = _kiosk_or_404(token)
    return render_template("kiosk.html", kiosk=kiosk)


@bp.route("/kiosk/<token>/data")
def data(token):
    kiosk = _kiosk_or_404(token)
    now = datetime.now()
    rooms = []
    for entry in kiosk.room_entries:
        room = entry["room"]
        rows = (
            Booking.query.filter(Booking.room_id == room.id, Booking.date == today())
            .order_by(Booking.start_min)
            .all()
        )
        rooms.append(
            {
                "id": room.id,
                "name": room.name,
                "subtitle": room.subtitle,
                "capacity": room.capacity,
                "direction": entry["direction"],
                "open_min": room.open_min,
                "close_min": room.close_min,
                "bookings": [note_dict(b, viewer=None, kiosk_token=token) for b in rows],
            }
        )
    return jsonify(
        {
            "name": kiosk.name,
            "orientation": kiosk.orientation,
            "date": today().isoformat(),
            "date_label": now.strftime("%a %d %b %Y").upper(),
            "now_min": now.hour * 60 + now.minute,
            "rooms": rooms,
        }
    )
