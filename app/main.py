from datetime import datetime, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.models import Booking, Location, RescheduleRequest, SlotRequest, Room, today

bp = Blueprint("main", __name__)


@bp.app_context_processor
def inject_globals():
    pending = 0
    if current_user.is_authenticated:
        from app.models import RescheduleRequest, SlotRequest, Booking
        # Incoming pending requests (need current user's approval)
        incoming_pending = (
            RescheduleRequest.query.join(Booking)
            .filter(Booking.user_id == current_user.id, RescheduleRequest.status == "pending")
            .count()
        )
        incoming_pending_slots = (
            SlotRequest.query.join(Booking)
            .filter(Booking.user_id == current_user.id, SlotRequest.status == "pending")
            .count()
        )
        # Outgoing resolved requests (notified back to current user, but not yet acknowledged)
        outgoing_resolved = (
            RescheduleRequest.query.join(Booking).filter(
                RescheduleRequest.requester_id == current_user.id,
                RescheduleRequest.status.in_(["accepted", "declined"]),
                RescheduleRequest.acknowledged == False,
            ).count()
        )
        outgoing_resolved_slots = (
            SlotRequest.query.join(Booking).filter(
                SlotRequest.user_id == current_user.id,
                SlotRequest.status.in_(["accepted", "declined"]),
                SlotRequest.acknowledged == False,
            ).count()
        )
        pending = incoming_pending + incoming_pending_slots + outgoing_resolved + outgoing_resolved_slots
    return {
        "pending_count": pending,
        "now_label": datetime.now().strftime("%a %d %b %Y").upper(),
    }


def room_status(room):
    """FREE/BUSY label for the wall cards, matching the prototype."""
    now = datetime.now()
    now_min = now.hour * 60 + now.minute
    todays = room.bookings.filter(Booking.date == today()).order_by(Booking.start_min).all()
    current = next((b for b in todays if b.start_min <= now_min < b.end_min), None)
    if current:
        return {"busy": True, "label": "BUSY · till " + fmt_min(current.end_min)}
    upcoming = next((b for b in todays if b.start_min > now_min), None)
    if upcoming:
        return {"busy": False, "label": "FREE · till " + fmt_min(upcoming.start_min)}
    return {"busy": False, "label": "FREE ALL DAY"}


def fmt_min(m):
    h, mm = divmod(m, 60)
    ap = "pm" if h >= 12 else "am"
    h12 = (h + 11) % 12 + 1
    return f"{h12}:{mm:02d}{ap}" if mm else f"{h12}{ap}"


@bp.route("/")
@login_required
def index():
    locations = Location.query.order_by(Location.name).all()
    if len(locations) == 1:
        return redirect(url_for("main.location_wall", location_id=locations[0].id))
    return render_template("locations.html", locations=locations)


@bp.route("/location/<int:location_id>")
@login_required
def location_wall(location_id):
    location = db.session.get(Location, location_id) or abort(404)
    rooms = location.rooms.filter_by(active=True).order_by(Room.name).all()
    cards = [{"room": r, "status": room_status(r)} for r in rooms]
    pins_today = Booking.query.filter(Booking.date == today()).count()
    return render_template("rooms.html", location=location, cards=cards, pins_today=pins_today)


@bp.route("/room/<int:room_id>")
@login_required
def board(room_id):
    room = db.session.get(Room, room_id) or abort(404)
    if not room.active:
        flash("That room is closed.", "error")
        return redirect(url_for("main.index"))
    dates = []
    for i in range(room.advance_days + 1):
        d = today() + timedelta(days=i)
        dates.append({"iso": d.isoformat(), "label": d.strftime("%a %d"), "today": i == 0})
    selected = request.args.get("date", dates[0]["iso"])
    if selected not in [d["iso"] for d in dates]:
        selected = dates[0]["iso"]
    return render_template("board.html", room=room, dates=dates, selected_date=selected)


@bp.route("/my-bookings")
@login_required
def my_bookings():
    unack_resolved = (
        RescheduleRequest.query.filter(
            RescheduleRequest.requester_id == current_user.id,
            RescheduleRequest.status.in_(["accepted", "declined"]),
            RescheduleRequest.acknowledged == False,
        ).all()
    )
    if unack_resolved:
        for r in unack_resolved:
            r.acknowledged = True
        db.session.commit()

    unack_resolved_slots = (
        SlotRequest.query.filter(
            SlotRequest.user_id == current_user.id,
            SlotRequest.status.in_(["accepted", "declined"]),
            SlotRequest.acknowledged == False,
        ).all()
    )
    if unack_resolved_slots:
        for r in unack_resolved_slots:
            r.acknowledged = True
        db.session.commit()

    mine = (
        Booking.query.filter(Booking.user_id == current_user.id, Booking.date >= today())
        .order_by(Booking.date, Booking.start_min)
        .all()
    )
    incoming = (
        RescheduleRequest.query.join(Booking)
        .filter(Booking.user_id == current_user.id, RescheduleRequest.status == "pending")
        .order_by(RescheduleRequest.created_at.desc())
        .all()
    )
    outgoing = (
        RescheduleRequest.query.filter(RescheduleRequest.requester_id == current_user.id)
        .order_by(RescheduleRequest.created_at.desc())
        .limit(20)
        .all()
    )
    incoming_slots = (
        SlotRequest.query.join(Booking)
        .filter(Booking.user_id == current_user.id, SlotRequest.status == "pending")
        .order_by(SlotRequest.created_at.desc())
        .all()
    )
    outgoing_slots = (
        SlotRequest.query.filter(SlotRequest.user_id == current_user.id)
        .order_by(SlotRequest.created_at.desc())
        .limit(20)
        .all()
    )
    incoming = [r for r in incoming if r.booking is not None]
    outgoing = [r for r in outgoing if r.booking is not None]
    incoming_slots = [r for r in incoming_slots if r.booking is not None]
    outgoing_slots = [r for r in outgoing_slots if r.booking is not None]

    return render_template(
        "my_bookings.html",
        mine=mine,
        incoming=incoming,
        outgoing=outgoing,
        incoming_slots=incoming_slots,
        outgoing_slots=outgoing_slots,
        fmt_min=fmt_min
    )


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        current_user.name = (request.form.get("name") or "").strip()
        current_user.company = (request.form.get("company") or "").strip()
        current_user.department = (request.form.get("department") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        if phone and (not phone.isdigit() or len(phone) != 10):
            flash("Phone number must be exactly 10 digits.", "error")
            return redirect(url_for("main.profile"))
        current_user.phone = phone
        db.session.commit()
        flash("Profile saved.", "ok")
        return redirect(url_for("main.profile"))
    return render_template("profile.html")
