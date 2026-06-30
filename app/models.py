import json
import secrets
from datetime import date, datetime, timezone


def _utcnow():
    return datetime.now(timezone.utc)

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app import db

NOTE_COLORS = ["#FFD60A", "#FF9AA8", "#9FE8B8", "#9BCBFF"]


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(120), unique=True, nullable=False, index=True)
    email = db.Column(db.String(200))
    password_hash = db.Column(db.String(300))  # null for azure users
    auth_source = db.Column(db.String(10), default="local")  # local | azure
    role = db.Column(db.String(10), default="user")  # user | admin
    name = db.Column(db.String(120), default="")
    company = db.Column(db.String(120), default="")
    department = db.Column(db.String(120), default="")
    phone = db.Column(db.String(40), default="")
    active = db.Column(db.Boolean, default=True)

    bookings = db.relationship("Booking", backref="user", lazy="dynamic")

    @property
    def is_active(self):  # flask-login
        return self.active

    @property
    def is_admin(self):
        return self.role == "admin"

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return bool(self.password_hash) and check_password_hash(self.password_hash, password)


class Setting(db.Model):
    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.Text, default="")

    @staticmethod
    def get(key, default=""):
        row = db.session.get(Setting, key)
        return row.value if row and row.value else default

    @staticmethod
    def set(key, value):
        row = db.session.get(Setting, key)
        if row is None:
            row = Setting(key=key)
            db.session.add(row)
        row.value = value or ""
        db.session.commit()


class Location(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    notes = db.Column(db.String(300), default="")

    rooms = db.relationship("Room", backref="location", lazy="dynamic")


class Room(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    location_id = db.Column(db.Integer, db.ForeignKey("location.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    capacity = db.Column(db.Integer, default=4)
    subtitle = db.Column(db.String(200), default="")
    description = db.Column(db.Text, default="")
    amenities_json = db.Column(db.Text, default="[]")
    image = db.Column(db.String(200), default="")  # filename in static/uploads
    open_min = db.Column(db.Integer, default=8 * 60)
    close_min = db.Column(db.Integer, default=20 * 60)
    slot_minutes = db.Column(db.Integer, default=30)
    advance_days = db.Column(db.Integer, default=7)
    max_booking_hours = db.Column(db.Integer, default=2)
    min_booking_hours = db.Column(db.Float, default=3.0)
    active = db.Column(db.Boolean, default=True)

    bookings = db.relationship("Booking", backref="room", lazy="dynamic")

    @property
    def amenities(self):
        try:
            return json.loads(self.amenities_json or "[]")
        except ValueError:
            return []

    @amenities.setter
    def amenities(self, items):
        self.amenities_json = json.dumps([i for i in items if i])


class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey("room.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    start_min = db.Column(db.Integer, nullable=False)
    end_min = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(120), nullable=False)  # reason for booking
    company = db.Column(db.String(120), default="")  # snapshot at booking time
    department = db.Column(db.String(120), default="")
    color = db.Column(db.String(9), default=NOTE_COLORS[0])
    show_name = db.Column(db.Boolean, default=False)
    show_contact = db.Column(db.Boolean, default=False)
    parent_id = db.Column(db.Integer, db.ForeignKey("booking.id", ondelete="CASCADE"), nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow)

    requests = db.relationship(
        "RescheduleRequest", backref="booking", lazy="dynamic", cascade="all, delete-orphan"
    )

    @property
    def is_over(self):
        now = datetime.now()
        current_date = now.date()
        current_min = now.hour * 60 + now.minute
        if self.date < current_date:
            return True
        if self.date == current_date and self.end_min <= current_min:
            return True
        return False

    @property
    def is_live(self):
        now = datetime.now()
        current_date = now.date()
        current_min = now.hour * 60 + now.minute
        return self.date == current_date and (self.start_min <= current_min < self.end_min)

    @staticmethod
    def overlaps(room_id, on_date, start_min, end_min, exclude_id=None, parent_id=None):
        q = Booking.query.filter(
            Booking.room_id == room_id,
            Booking.date == on_date,
            Booking.start_min < end_min,
            Booking.end_min > start_min,
        )
        if exclude_id is not None:
            q = q.filter(Booking.id != exclude_id)
        if parent_id is not None:
            q = q.filter(Booking.id != parent_id)
        else:
            if exclude_id is not None:
                q = q.filter((Booking.parent_id != exclude_id) | (Booking.parent_id == None))
        return db.session.query(q.exists()).scalar()


class RescheduleRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.id"), nullable=False, index=True)
    requester_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    proposed_date = db.Column(db.Date, nullable=False)
    proposed_start_min = db.Column(db.Integer, nullable=False)
    proposed_end_min = db.Column(db.Integer, nullable=False)
    message = db.Column(db.String(300), default="")
    status = db.Column(db.String(10), default="pending")  # pending | accepted | declined
    acknowledged = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=_utcnow)

    requester = db.relationship("User", foreign_keys=[requester_id])


class SlotRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    start_min = db.Column(db.Integer, nullable=False)
    end_min = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(20), default="pending")  # pending | accepted | declined
    show_name = db.Column(db.Boolean, default=False)
    show_contact = db.Column(db.Boolean, default=False)
    acknowledged = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=_utcnow)

    booking = db.relationship("Booking", backref=db.backref("slot_requests", lazy="dynamic", cascade="all, delete-orphan"))
    user = db.relationship("User")


def _new_token():
    return secrets.token_urlsafe(16)


class Kiosk(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    token = db.Column(db.String(40), unique=True, nullable=False, default=_new_token, index=True)
    pinned_ip = db.Column(db.String(45), default="")
    orientation = db.Column(db.String(10), default="landscape")  # landscape | portrait
    location_id = db.Column(db.Integer, db.ForeignKey("location.id"))
    rooms_json = db.Column(db.Text, default="[]")  # [{"room_id": 1, "direction": "← hall"}]
    active = db.Column(db.Boolean, default=True)

    location = db.relationship("Location")

    @property
    def room_entries(self):
        try:
            entries = json.loads(self.rooms_json or "[]")
        except ValueError:
            return []
        out = []
        for e in entries[:4]:
            room = db.session.get(Room, e.get("room_id"))
            if room and room.active:
                out.append({"room": room, "direction": e.get("direction", "")})
        return out

    def regenerate_token(self):
        self.token = _new_token()


def today():
    return date.today()
