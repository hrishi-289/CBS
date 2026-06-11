import io
from datetime import date, datetime, timedelta

import qrcode
from flask import Blueprint, abort, jsonify, request, send_file, url_for
from flask_login import current_user, login_required

from app import db
from app.models import NOTE_COLORS, Booking, Kiosk, RescheduleRequest, Room, User, today

bp = Blueprint("api", __name__, url_prefix="/api")


def err(message, status=400):
    return jsonify({"error": message}), status


def parse_date(value):
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        return None


def validate_slot(room, on_date, start, end, exclude_id=None):
    """Authoritative booking rules. Returns an error string or None."""
    if not room.active:
        return "this room is closed"
    if on_date is None:
        return "invalid date"
    if on_date < today():
        return "that day is already gone"
    if on_date > today() + timedelta(days=room.advance_days):
        return f"this room only opens {room.advance_days} days ahead"
    if not isinstance(start, int) or not isinstance(end, int):
        return "invalid time"
    if start % room.slot_minutes or end % room.slot_minutes:
        return f"times must snap to {room.slot_minutes} minutes"
    if start >= end:
        return "the note has to end after it starts"
    if start < room.open_min or end > room.close_min:
        return "outside this room's hours"
    if on_date == today():
        now = datetime.now()
        if start < now.hour * 60 + now.minute:
            return "that slot is already in the past"
    if Booking.overlaps(room.id, on_date, start, end, exclude_id=exclude_id):
        return "that slot already has a note on it — pick another gap"
    return None


def note_dict(b, viewer=None, kiosk_token=None):
    """Public shape of a booking. The phone number itself is NEVER included."""
    owner = b.user
    data = {
        "id": b.id,
        "room_id": b.room_id,
        "date": b.date.isoformat(),
        "start_min": b.start_min,
        "end_min": b.end_min,
        "title": b.title,
        "company": b.company,
        "department": b.department,
        "color": b.color,
        "has_contact": bool(b.show_contact and owner and owner.phone),
        "mine": bool(viewer is not None and viewer.is_authenticated and b.user_id == viewer.id),
        "can_remove": bool(
            viewer is not None and viewer.is_authenticated and (b.user_id == viewer.id or viewer.is_admin)
        ),
    }
    if b.show_name and owner:
        data["name"] = owner.name or owner.username
    if data["has_contact"]:
        qr = url_for("api.booking_qr", booking_id=b.id)
        if kiosk_token:
            qr += "?k=" + kiosk_token
        data["qr_url"] = qr
    return data


@bp.route("/room/<int:room_id>/bookings")
@login_required
def list_bookings(room_id):
    room = db.session.get(Room, room_id) or abort(404)
    on_date = parse_date(request.args.get("date")) or today()
    rows = (
        Booking.query.filter(Booking.room_id == room.id, Booking.date == on_date)
        .order_by(Booking.start_min)
        .all()
    )
    return jsonify({"date": on_date.isoformat(), "bookings": [note_dict(b, current_user) for b in rows]})


@bp.route("/room/<int:room_id>/bookings", methods=["POST"])
@login_required
def create_booking(room_id):
    room = db.session.get(Room, room_id) or abort(404)
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        return err("write something on the note first ✎")
    on_date = parse_date(data.get("date"))
    start, end = data.get("start_min"), data.get("end_min")
    problem = validate_slot(room, on_date, start, end)
    if problem:
        return err(problem, 409 if "already has a note" in problem else 400)
    color = data.get("color") if data.get("color") in NOTE_COLORS else NOTE_COLORS[0]
    booking = Booking(
        room_id=room.id,
        user_id=current_user.id,
        date=on_date,
        start_min=start,
        end_min=end,
        title=title[:120],
        company=current_user.company,
        department=current_user.department,
        color=color,
        show_name=bool(data.get("show_name")),
        show_contact=bool(data.get("show_contact")) and bool(current_user.phone),
    )
    db.session.add(booking)
    db.session.commit()
    return jsonify(note_dict(booking, current_user)), 201


def _owned_booking_or_403(booking_id):
    booking = db.session.get(Booking, booking_id) or abort(404)
    if booking.user_id != current_user.id and not current_user.is_admin:
        abort(403, description="notes are sacred — you can only peel your own")
    return booking


@bp.route("/bookings/<int:booking_id>", methods=["DELETE"])
@login_required
def delete_booking(booking_id):
    booking = _owned_booking_or_403(booking_id)
    db.session.delete(booking)
    db.session.commit()
    return jsonify({"ok": True})


@bp.route("/bookings/<int:booking_id>", methods=["PUT"])
@login_required
def update_booking(booking_id):
    booking = _owned_booking_or_403(booking_id)
    data = request.get_json(silent=True) or {}
    on_date = parse_date(data.get("date", booking.date.isoformat()))
    start = data.get("start_min", booking.start_min)
    end = data.get("end_min", booking.end_min)
    problem = validate_slot(booking.room, on_date, start, end, exclude_id=booking.id)
    if problem:
        return err(problem, 409 if "already has a note" in problem else 400)
    booking.date, booking.start_min, booking.end_min = on_date, start, end
    if (data.get("title") or "").strip():
        booking.title = data["title"].strip()[:120]
    if data.get("color") in NOTE_COLORS:
        booking.color = data["color"]
    if "show_name" in data:
        booking.show_name = bool(data["show_name"])
    if "show_contact" in data:
        booking.show_contact = bool(data["show_contact"]) and bool(booking.user.phone)
    db.session.commit()
    return jsonify(note_dict(booking, current_user))


# ---------------- reschedule requests ----------------

@bp.route("/bookings/<int:booking_id>/reschedule-request", methods=["POST"])
@login_required
def request_reschedule(booking_id):
    booking = db.session.get(Booking, booking_id) or abort(404)
    if booking.user_id == current_user.id:
        return err("it's your own note — just move it")
    data = request.get_json(silent=True) or {}
    on_date = parse_date(data.get("proposed_date"))
    start, end = data.get("start_min"), data.get("end_min")
    if on_date is None or not isinstance(start, int) or not isinstance(end, int) or start >= end:
        return err("pick a valid proposed time")
    req = RescheduleRequest(
        booking_id=booking.id,
        requester_id=current_user.id,
        proposed_date=on_date,
        proposed_start_min=start,
        proposed_end_min=end,
        message=(data.get("message") or "").strip()[:300],
    )
    db.session.add(req)
    db.session.commit()
    return jsonify({"ok": True, "request_id": req.id}), 201


@bp.route("/requests/<int:request_id>/accept", methods=["POST"])
@login_required
def accept_request(request_id):
    req = db.session.get(RescheduleRequest, request_id) or abort(404)
    booking = req.booking
    if booking.user_id != current_user.id:
        abort(403, description="only the note's owner can accept")
    if req.status != "pending":
        return err("this request was already handled")
    problem = validate_slot(
        booking.room, req.proposed_date, req.proposed_start_min, req.proposed_end_min, exclude_id=booking.id
    )
    if problem:
        return err("can't move it there: " + problem, 409)
    booking.date = req.proposed_date
    booking.start_min = req.proposed_start_min
    booking.end_min = req.proposed_end_min
    req.status = "accepted"
    for other in booking.requests.filter(
        RescheduleRequest.status == "pending", RescheduleRequest.id != req.id
    ):
        other.status = "declined"
    db.session.commit()
    return jsonify({"ok": True, "booking": note_dict(booking, current_user)})


@bp.route("/requests/<int:request_id>/decline", methods=["POST"])
@login_required
def decline_request(request_id):
    req = db.session.get(RescheduleRequest, request_id) or abort(404)
    if req.booking.user_id != current_user.id:
        abort(403, description="only the note's owner can decline")
    if req.status != "pending":
        return err("this request was already handled")
    req.status = "declined"
    db.session.commit()
    return jsonify({"ok": True})


# ---------------- contact QR ----------------

@bp.route("/qr/booking/<int:booking_id>.png")
def booking_qr(booking_id):
    # Accessible to logged-in users, or kiosks presenting their token via ?k=
    if not current_user.is_authenticated:
        token = request.args.get("k", "")
        kiosk = Kiosk.query.filter_by(token=token, active=True).first() if token else None
        if kiosk is None:
            abort(404)
    booking = db.session.get(Booking, booking_id)
    if booking is None or not booking.show_contact:
        abort(404)
    owner = db.session.get(User, booking.user_id)
    if owner is None or not owner.phone:
        abort(404)
    img = qrcode.make("tel:" + owner.phone, box_size=6, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return send_file(buf, mimetype="image/png", max_age=0)
