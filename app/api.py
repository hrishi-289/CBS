import io
from datetime import date, datetime, timedelta

import qrcode
from flask import Blueprint, abort, jsonify, request, send_file, url_for
from flask_login import current_user, login_required

from app import db
from app.models import NOTE_COLORS, Booking, Kiosk, RescheduleRequest, SlotRequest, Room, User, today

bp = Blueprint("api", __name__, url_prefix="/api")


def err(message, status=400):
    return jsonify({"error": message}), status


def parse_date(value):
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        return None


def validate_slot(room, on_date, start, end, exclude_id=None, parent_id=None):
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
    if (end - start) > room.max_booking_hours * 60:
        return f"booking cannot exceed {room.max_booking_hours} hours"
    if start < room.open_min or end > room.close_min:
        return "outside this room's hours"
    if on_date == today():
        now = datetime.now()
        if start < now.hour * 60 + now.minute:
            is_live_update = False
            if exclude_id is not None:
                existing = db.session.get(Booking, exclude_id)
                if existing and existing.is_live:
                    is_live_update = True
            if not is_live_update:
                return "that slot is already in the past"
    if Booking.overlaps(room.id, on_date, start, end, exclude_id=exclude_id, parent_id=parent_id):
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
            viewer is not None and viewer.is_authenticated and (b.user_id == viewer.id or viewer.is_admin) and not b.is_over
        ),
        "is_live": b.is_live,
        "is_over": b.is_over,
        "parent_id": b.parent_id,
    }
    if b.parent_id:
        parent_booking = db.session.get(Booking, b.parent_id)
        if parent_booking:
            data["parent_start"] = parent_booking.start_min
            data["parent_end"] = parent_booking.end_min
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
    if booking.is_over:
        return err("Cannot cancel a completed meeting.", 400)
    # Detach all child slot bookings to make them independent bookings
    child_slots = Booking.query.filter_by(parent_id=booking.id).all()
    for slot in child_slots:
        slot.parent_id = None
        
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
    problem = validate_slot(booking.room, on_date, start, end, exclude_id=booking.id, parent_id=booking.parent_id)
    if problem:
        return err(problem, 409 if "already has a note" in problem else 400)
        
    if booking.parent_id:
        parent_booking = db.session.get(Booking, booking.parent_id)
        if parent_booking:
            if start < parent_booking.start_min or end > parent_booking.end_min:
                return err("slot must fit entirely within the parent meeting timing", 400)
                
    if (booking.end_min - booking.start_min) >= 180:
        if start != booking.start_min or end != booking.end_min:
            has_slots = Booking.query.filter_by(parent_id=booking.id).first() is not None
            if has_slots:
                return err("Cannot move or resize a major booking that has slot bookings.", 400)

    # If this is a parent booking, check that all child slots fit inside new bounds
    child_slots = Booking.query.filter_by(parent_id=booking.id).all()
    for slot in child_slots:
        if slot.start_min < start or slot.end_min > end:
            return err("meeting range must contain all existing slot bookings", 400)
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
    if booking.is_live or booking.is_over:
        return err("Cannot reschedule a live or completed meeting.")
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

    if booking.user.email:
        from app.email_utils import send_email_async, get_reschedule_requested_html
        from app.main import fmt_min
        original_time = f"{booking.date.strftime('%a %d %b')} @ {fmt_min(booking.start_min)} - {fmt_min(booking.end_min)}"
        proposed_time = f"{on_date.strftime('%a %d %b')} @ {fmt_min(start)} - {fmt_min(end)}"
        bookings_url = url_for("main.my_bookings", _external=True)
        html = get_reschedule_requested_html(
            receiver_name=booking.user.name or booking.user.username,
            sender_name=current_user.name or current_user.username,
            room_name=booking.room.name,
            reason=req.message or "any chance you could move this?",
            original_time=original_time,
            proposed_time=proposed_time,
            bookings_url=bookings_url
        )
        send_email_async(booking.user.email, f"[ROOM/BOARD] Reschedule Request from {current_user.name or current_user.username}", html)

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
        if other.requester.email:
            from app.email_utils import send_email_async, get_reschedule_resolved_html
            from app.main import fmt_min
            other_proposed_time = f"{other.proposed_date.strftime('%a %d %b')} @ {fmt_min(other.proposed_start_min)} - {fmt_min(other.proposed_end_min)}"
            other_html = get_reschedule_resolved_html(
                receiver_name=other.requester.name or other.requester.username,
                responder_name=current_user.name or current_user.username,
                room_name=booking.room.name,
                proposed_time=other_proposed_time,
                status="declined"
            )
            send_email_async(other.requester.email, "[ROOM/BOARD] Reschedule Request Declined", other_html)

    db.session.commit()

    if req.requester.email:
        from app.email_utils import send_email_async, get_reschedule_resolved_html
        from app.main import fmt_min
        proposed_time = f"{req.proposed_date.strftime('%a %d %b')} @ {fmt_min(req.proposed_start_min)} - {fmt_min(req.proposed_end_min)}"
        html = get_reschedule_resolved_html(
            receiver_name=req.requester.name or req.requester.username,
            responder_name=current_user.name or current_user.username,
            room_name=booking.room.name,
            proposed_time=proposed_time,
            status="accepted"
        )
        send_email_async(req.requester.email, "[ROOM/BOARD] Reschedule Request Approved", html)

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

    if req.requester.email:
        from app.email_utils import send_email_async, get_reschedule_resolved_html
        from app.main import fmt_min
        proposed_time = f"{req.proposed_date.strftime('%a %d %b')} @ {fmt_min(req.proposed_start_min)} - {fmt_min(req.proposed_end_min)}"
        html = get_reschedule_resolved_html(
            receiver_name=req.requester.name or req.requester.username,
            responder_name=current_user.name or current_user.username,
            room_name=req.booking.room.name,
            proposed_time=proposed_time,
            status="declined"
        )
        send_email_async(req.requester.email, "[ROOM/BOARD] Reschedule Request Declined", html)

    return jsonify({"ok": True})


# ---------------- slot requests ----------------

@bp.route("/bookings/<int:booking_id>/slot-request", methods=["POST"])
@login_required
def create_slot_request(booking_id):
    booking = db.session.get(Booking, booking_id) or abort(404)
    if booking.user_id == current_user.id:
        return err("it's your own note — no need for a slot request")
    if booking.is_over:
        return err("Cannot request a slot inside a completed meeting.")
        
    data = request.get_json(silent=True) or {}
    start = data.get("start_min")
    end = data.get("end_min")
    title = (data.get("title") or "").strip()
    
    if not title:
        return err("write something on the note first ✎")
        
    if not isinstance(start, int) or not isinstance(end, int) or start >= end:
        return err("pick a valid slot time")
        
    # Check parent constraints
    if start < booking.start_min or end > booking.end_min:
        return err("slot must fit entirely within the parent meeting timing")
        
    parent_dur = booking.end_min - booking.start_min
    req_dur = end - start
    
    if parent_dur >= 240: # 4 hours
        max_dur = 90
    elif parent_dur >= 180: # 3 hours
        max_dur = 60
    else:
        return err("parent meeting is too short for slot booking")
        
    if req_dur > max_dur:
        return err(f"slot duration cannot exceed {max_dur / 60.0:.1f} hours")
        
    # Check accumulated slot limit
    booked_slots = Booking.query.filter_by(parent_id=booking.id).all()
    booked_dur = sum(slot.end_min - slot.start_min for slot in booked_slots)
    remaining_limit = max_dur - booked_dur
    if booked_dur >= max_dur:
        return err("This meeting has already reached its slot booking limit.")
    if req_dur > remaining_limit:
        return err(f"Slot duration exceeds the remaining limit of {remaining_limit / 60.0:.1f} hours.")
        
    # Check overlap
    if Booking.overlaps(booking.room_id, booking.date, start, end, parent_id=booking.id):
        return err("that slot already has a note on it — pick another gap")
        
    show_name = bool(data.get("show_name", False))
    show_contact = bool(data.get("show_contact", False))

    req = SlotRequest(
        booking_id=booking.id,
        user_id=current_user.id,
        start_min=start,
        end_min=end,
        title=title[:100],
        show_name=show_name,
        show_contact=show_contact
    )
    db.session.add(req)
    db.session.commit()
    
    # Send email notification to owner of parent booking
    if booking.user.email:
        from app.email_utils import send_email_async, get_slot_requested_html
        from app.main import fmt_min
        slot_time = f"{booking.date.strftime('%a %d %b')} @ {fmt_min(start)} - {fmt_min(end)}"
        original_meeting_date = booking.date.strftime('%a %d %b')
        original_meeting_time = f"{fmt_min(booking.start_min)} - {fmt_min(booking.end_min)}"
        bookings_url = url_for("main.my_bookings", _external=True)
        html = get_slot_requested_html(
            receiver_name=booking.user.name or booking.user.username,
            sender_name=current_user.name or current_user.username,
            room_name=booking.room.name,
            original_booking_title=booking.title,
            original_meeting_date=original_meeting_date,
            original_meeting_time=original_meeting_time,
            slot_time=slot_time,
            reason=title,
            bookings_url=bookings_url
        )
        send_email_async(booking.user.email, f"[ROOM/BOARD] Slot Booking Request from {current_user.name or current_user.username}", html)
        
    return jsonify({"ok": True, "request_id": req.id}), 201


@bp.route("/slot-requests/<int:request_id>/accept", methods=["POST"])
@login_required
def accept_slot_request(request_id):
    req = db.session.get(SlotRequest, request_id) or abort(404)
    booking = req.booking
    if booking.user_id != current_user.id:
        abort(403, description="only the note's owner can accept slot requests")
    if req.status != "pending":
        return err("this request was already handled")
        
    # Double check overlap before accepting
    if Booking.overlaps(booking.room_id, booking.date, req.start_min, req.end_min, parent_id=booking.id):
        return err("can't accept: that slot now overlaps with another booking", 409)
        
    # Check accumulated slot limit
    parent_dur = booking.end_min - booking.start_min
    if parent_dur >= 240:
        max_dur = 90
    elif parent_dur >= 180:
        max_dur = 60
    else:
        return err("parent meeting is too short for slot booking")

    booked_slots = Booking.query.filter_by(parent_id=booking.id).all()
    booked_dur = sum(slot.end_min - slot.start_min for slot in booked_slots)
    req_dur = req.end_min - req.start_min

    if booked_dur + req_dur > max_dur:
        return err("can't accept: this would exceed the meeting's slot booking limit", 409)
        
    # Book the slot booking
    slot_booking = Booking(
        room_id=booking.room_id,
        date=booking.date,
        start_min=req.start_min,
        end_min=req.end_min,
        title=req.title,
        user_id=req.user_id,
        parent_id=booking.id,
        color="#2742F5",
        show_name=req.show_name,
        show_contact=req.show_contact
    )
    req.status = "accepted"
    db.session.add(slot_booking)
    db.session.commit()
    
    # Send email notification to requester
    if req.user.email:
        from app.email_utils import send_email_async, get_slot_resolved_html
        from app.main import fmt_min
        slot_time = f"{booking.date.strftime('%a %d %b')} @ {fmt_min(req.start_min)} - {fmt_min(req.end_min)}"
        html = get_slot_resolved_html(
            receiver_name=req.user.name or req.user.username,
            responder_name=current_user.name or current_user.username,
            room_name=booking.room.name,
            original_booking_title=booking.title,
            slot_time=slot_time,
            status="accepted"
        )
        send_email_async(req.user.email, "[ROOM/BOARD] Slot Booking Request Approved", html)
        
    return jsonify({"ok": True, "booking": note_dict(slot_booking, current_user)})


@bp.route("/slot-requests/<int:request_id>/decline", methods=["POST"])
@login_required
def decline_slot_request(request_id):
    req = db.session.get(SlotRequest, request_id) or abort(404)
    booking = req.booking
    if booking.user_id != current_user.id:
        abort(403, description="only the note's owner can decline slot requests")
    if req.status != "pending":
        return err("this request was already handled")
        
    req.status = "declined"
    db.session.commit()
    
    # Send email notification to requester
    if req.user.email:
        from app.email_utils import send_email_async, get_slot_resolved_html
        from app.main import fmt_min
        slot_time = f"{booking.date.strftime('%a %d %b')} @ {fmt_min(req.start_min)} - {fmt_min(req.end_min)}"
        html = get_slot_resolved_html(
            receiver_name=req.user.name or req.user.username,
            responder_name=current_user.name or current_user.username,
            room_name=booking.room.name,
            original_booking_title=booking.title,
            slot_time=slot_time,
            status="declined"
        )
        send_email_async(req.user.email, "[ROOM/BOARD] Slot Booking Request Declined", html)
        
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
