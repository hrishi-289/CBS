import json
import os
import secrets
from functools import wraps

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from app import db
from app.models import Booking, Kiosk, Location, Room, Setting, User, today

bp = Blueprint("admin", __name__, url_prefix="/admin")

ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


@bp.route("/")
@admin_required
def index():
    return redirect(url_for("admin.rooms"))


# ---------------- locations ----------------

@bp.route("/locations")
@admin_required
def locations():
    return render_template("admin/locations.html", locations=Location.query.order_by(Location.name).all())


@bp.route("/locations/create", methods=["POST"])
@admin_required
def location_create():
    name = (request.form.get("name") or "").strip()
    if not name:
        flash("Location needs a name.", "error")
    else:
        loc = Location(name=name, notes=(request.form.get("notes") or "").strip())
        db.session.add(loc)
        db.session.commit()
        try:
            num_rooms = int(request.form.get("num_rooms") or 0)
        except ValueError:
            num_rooms = 0
        for i in range(1, num_rooms + 1):
            db.session.add(Room(name=f"Room {i}", location_id=loc.id, capacity=4, advance_days=7))
        if num_rooms > 0:
            db.session.commit()
        flash("Location added.", "ok")
    return redirect(url_for("admin.locations"))


@bp.route("/locations/<int:location_id>/edit", methods=["POST"])
@admin_required
def location_edit(location_id):
    loc = db.session.get(Location, location_id) or abort(404)
    loc.name = (request.form.get("name") or loc.name).strip()
    loc.notes = (request.form.get("notes") or "").strip()
    db.session.commit()
    flash("Location saved.", "ok")
    return redirect(url_for("admin.locations"))


@bp.route("/locations/<int:location_id>/delete", methods=["POST"])
@admin_required
def location_delete(location_id):
    loc = db.session.get(Location, location_id) or abort(404)
    if loc.rooms.count():
        flash("Move or delete its rooms first.", "error")
    else:
        db.session.delete(loc)
        db.session.commit()
        flash("Location deleted.", "ok")
    return redirect(url_for("admin.locations"))


# ---------------- rooms ----------------

def _save_room_image(file):
    if not file or not file.filename:
        return None
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        flash("Image must be png, jpg or webp.", "error")
        return None
    name = secrets.token_hex(8) + ext
    file.save(os.path.join(current_app.config["UPLOAD_FOLDER"], name))
    return name


def _apply_room_form(room):
    room.name = (request.form.get("name") or room.name or "Room").strip()
    room.location_id = int(request.form.get("location_id") or room.location_id)
    room.capacity = max(1, int(request.form.get("capacity") or 4))
    room.subtitle = (request.form.get("subtitle") or "").strip()
    room.description = (request.form.get("description") or "").strip()
    room.amenities = [a.strip() for a in (request.form.get("amenities") or "").split(",") if a.strip()]
    room.open_min = int(request.form.get("open_hour") or 8) * 60
    room.close_min = int(request.form.get("close_hour") or 20) * 60
    room.slot_minutes = int(request.form.get("slot_minutes") or 30)
    room.advance_days = max(0, min(90, int(request.form.get("advance_days") or 7)))
    room.max_booking_hours = max(1, min(4, int(request.form.get("max_booking_hours") or 2)))
    room.min_booking_hours = max(3.0, min(4.0, float(request.form.get("min_booking_hours") or 3.0)))
    room.active = request.form.get("active") == "on"
    image = _save_room_image(request.files.get("image"))
    if image:
        room.image = image


@bp.route("/rooms")
@admin_required
def rooms():
    return render_template(
        "admin/rooms.html",
        rooms=Room.query.order_by(Room.name).all(),
        locations=Location.query.order_by(Location.name).all(),
    )


@bp.route("/rooms/create", methods=["POST"])
@admin_required
def room_create():
    if not Location.query.count():
        flash("Create a location first.", "error")
        return redirect(url_for("admin.locations"))
    room = Room(name="Room", location_id=Location.query.first().id)
    _apply_room_form(room)
    db.session.add(room)
    db.session.commit()
    flash("Room added.", "ok")
    return redirect(url_for("admin.rooms"))


@bp.route("/rooms/<int:room_id>/edit", methods=["POST"])
@admin_required
def room_edit(room_id):
    room = db.session.get(Room, room_id) or abort(404)
    _apply_room_form(room)
    db.session.commit()
    flash("Room saved.", "ok")
    return redirect(request.referrer or url_for("admin.rooms"))


@bp.route("/rooms/<int:room_id>/delete", methods=["POST"])
@admin_required
def room_delete(room_id):
    room = db.session.get(Room, room_id) or abort(404)
    if room.bookings.filter(Booking.date >= today()).count():
        flash("That room has upcoming notes on it — clear them first.", "error")
    else:
        db.session.delete(room)
        db.session.commit()
        flash("Room deleted.", "ok")
    return redirect(url_for("admin.rooms"))


# ---------------- users ----------------

@bp.route("/users")
@admin_required
def users():
    return render_template("admin/users.html", users=User.query.order_by(User.username).all())


@bp.route("/users/create", methods=["POST"])
@admin_required
def user_create():
    username = (request.form.get("username") or "").strip().lower()
    password = request.form.get("password") or ""
    if not username or not password:
        flash("Username and password are required.", "error")
        return redirect(url_for("admin.users"))
    if User.query.filter(db.func.lower(User.username) == username).first():
        flash("That username is taken.", "error")
        return redirect(url_for("admin.users"))
    phone = (request.form.get("phone") or "").strip()
    if phone and (not phone.isdigit() or len(phone) != 10):
        flash("Phone number must be exactly 10 digits.", "error")
        return redirect(url_for("admin.users"))
    email = (request.form.get("email") or "").strip()
    if email:
        from app.email_utils import verify_email_existence
        valid, err_msg = verify_email_existence(email)
        if not valid:
            flash(err_msg, "error")
            return redirect(url_for("admin.users"))
    user = User(
        username=username,
        email=email,
        role="admin" if request.form.get("role") == "admin" else "user",
        name=(request.form.get("name") or "").strip(),
        company=(request.form.get("company") or "").strip(),
        department=(request.form.get("department") or "").strip(),
        phone=phone,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    flash("User created.", "ok")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/edit", methods=["POST"])
@admin_required
def user_edit(user_id):
    user = db.session.get(User, user_id) or abort(404)
    role = "admin" if request.form.get("role") == "admin" else "user"
    active = request.form.get("active") == "on"
    if user.id == current_user.id and (role != "admin" or not active):
        flash("You can't demote or deactivate yourself.", "error")
        return redirect(url_for("admin.users"))
    user.role = role
    user.active = active
    phone = (request.form.get("phone") or "").strip()
    if phone and (not phone.isdigit() or len(phone) != 10):
        flash("Phone number must be exactly 10 digits.", "error")
        return redirect(url_for("admin.users"))
    email = (request.form.get("email") or "").strip()
    if email:
        from app.email_utils import verify_email_existence
        valid, err_msg = verify_email_existence(email)
        if not valid:
            flash(err_msg, "error")
            return redirect(url_for("admin.users"))
    user.name = (request.form.get("name") or "").strip()
    user.email = email
    user.company = (request.form.get("company") or "").strip()
    user.department = (request.form.get("department") or "").strip()
    user.phone = phone
    password = request.form.get("password") or ""
    if password and user.auth_source == "local":
        user.set_password(password)
    db.session.commit()
    flash("User saved.", "ok")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def user_delete(user_id):
    from app.models import RescheduleRequest
    user = db.session.get(User, user_id) or abort(404)
    if user.id == current_user.id:
        flash("You cannot delete yourself.", "error")
        return redirect(url_for("admin.users"))
    
    # 1. Delete all RescheduleRequests sent by this user
    RescheduleRequest.query.filter_by(requester_id=user.id).delete()
    
    # 2. Delete all RescheduleRequests for this user's bookings and delete bookings
    for b in user.bookings:
        RescheduleRequest.query.filter_by(booking_id=b.id).delete()
        db.session.delete(b)
        
    db.session.delete(user)
    db.session.commit()
    flash("User deleted.", "ok")
    return redirect(url_for("admin.users"))



# ---------------- settings (Azure AD) ----------------

@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    if request.method == "POST":
        Setting.set("azure_enabled", "1" if request.form.get("azure_enabled") == "on" else "")
        Setting.set("azure_tenant_id", (request.form.get("tenant_id") or "").strip())
        Setting.set("azure_client_id", (request.form.get("client_id") or "").strip())
        secret = (request.form.get("client_secret") or "").strip()
        if secret:  # blank keeps the existing secret
            Setting.set("azure_client_secret", secret)
        flash("Settings saved.", "ok")
        return redirect(url_for("admin.settings"))
    return render_template(
        "admin/settings.html",
        azure_enabled=Setting.get("azure_enabled") == "1",
        tenant_id=Setting.get("azure_tenant_id"),
        client_id=Setting.get("azure_client_id"),
        has_secret=bool(Setting.get("azure_client_secret")),
    )


# ---------------- kiosks ----------------

def _apply_kiosk_form(kiosk):
    kiosk.name = (request.form.get("name") or kiosk.name or "Kiosk").strip()
    kiosk.pinned_ip = (request.form.get("pinned_ip") or "").strip()
    kiosk.orientation = "portrait" if request.form.get("orientation") == "portrait" else "landscape"
    kiosk.location_id = int(request.form.get("location_id")) if request.form.get("location_id") else None
    kiosk.active = request.form.get("active") == "on"
    entries = []
    for i in range(1, 5):  # hard cap: 4 rooms per device
        room_id = request.form.get(f"room_id_{i}")
        if room_id:
            entries.append(
                {"room_id": int(room_id), "direction": (request.form.get(f"direction_{i}") or "").strip()}
            )
    kiosk.rooms_json = json.dumps(entries[:4])


@bp.route("/kiosks")
@admin_required
def kiosks():
    return render_template(
        "admin/kiosks.html",
        kiosks=Kiosk.query.order_by(Kiosk.name).all(),
        rooms=Room.query.filter_by(active=True).order_by(Room.name).all(),
        locations=Location.query.order_by(Location.name).all(),
    )


@bp.route("/kiosks/create", methods=["POST"])
@admin_required
def kiosk_create():
    kiosk = Kiosk(name="Kiosk")
    _apply_kiosk_form(kiosk)
    db.session.add(kiosk)
    db.session.commit()
    flash("Companion device registered — point its browser at its kiosk URL.", "ok")
    return redirect(url_for("admin.kiosks"))


@bp.route("/kiosks/<int:kiosk_id>/edit", methods=["POST"])
@admin_required
def kiosk_edit(kiosk_id):
    kiosk = db.session.get(Kiosk, kiosk_id) or abort(404)
    _apply_kiosk_form(kiosk)
    db.session.commit()
    flash("Device saved.", "ok")
    return redirect(url_for("admin.kiosks"))


@bp.route("/kiosks/<int:kiosk_id>/regenerate", methods=["POST"])
@admin_required
def kiosk_regenerate(kiosk_id):
    kiosk = db.session.get(Kiosk, kiosk_id) or abort(404)
    kiosk.regenerate_token()
    db.session.commit()
    flash("New token issued — update the device's URL.", "ok")
    return redirect(url_for("admin.kiosks"))


@bp.route("/kiosks/<int:kiosk_id>/delete", methods=["POST"])
@admin_required
def kiosk_delete(kiosk_id):
    kiosk = db.session.get(Kiosk, kiosk_id) or abort(404)
    db.session.delete(kiosk)
    db.session.commit()
    flash("Device removed.", "ok")
    return redirect(url_for("admin.kiosks"))


# ---------------- bookings overview ----------------

@bp.route("/bookings")
@admin_required
def bookings():
    q = Booking.query.order_by(Booking.date.desc(), Booking.start_min)
    room_id = request.args.get("room_id", type=int)
    if room_id:
        q = q.filter(Booking.room_id == room_id)
    return render_template(
        "admin/bookings.html",
        bookings=q.limit(300).all(),
        rooms=Room.query.order_by(Room.name).all(),
        room_id=room_id,
    )


@bp.route("/bookings/<int:booking_id>/delete", methods=["POST"])
@admin_required
def booking_delete(booking_id):
    booking = db.session.get(Booking, booking_id) or abort(404)
    if booking.is_over:
        flash("Cannot peel a past meeting.", "error")
    else:
        db.session.delete(booking)
        db.session.commit()
        flash("Note peeled off.", "ok")
    return redirect(request.referrer or url_for("admin.bookings"))
