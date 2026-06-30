import os
import secrets

from flask import Flask, request, session, abort
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
login_manager = LoginManager()


def create_app(test_config=None):
    app = Flask(
        __name__,
        instance_relative_config=True,
        template_folder=os.path.join(os.path.dirname(os.path.dirname(__file__)), "templates"),
        static_folder=os.path.join(os.path.dirname(os.path.dirname(__file__)), "static"),
    )
    os.makedirs(app.instance_path, exist_ok=True)

    app.config.from_mapping(
        SQLALCHEMY_DATABASE_URI="sqlite:///" + os.path.join(app.instance_path, "roomboard.db"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        MAX_CONTENT_LENGTH=8 * 1024 * 1024,
        UPLOAD_FOLDER=os.path.join(app.static_folder, "uploads"),
    )
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or _persistent_secret(app.instance_path)
    if test_config:
        app.config.update(test_config)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"

    from app import models  # noqa: F401  (register models)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(models.User, int(user_id))

    from app.auth import bp as auth_bp
    from app.main import bp as main_bp
    from app.api import bp as api_bp
    from app.kiosk import bp as kiosk_bp
    from app.admin import bp as admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(kiosk_bp)
    app.register_blueprint(admin_bp)

    @app.before_request
    def csrf_protect():
        if request.method in ("POST", "PUT", "DELETE", "PATCH"):
            sent = (
                request.headers.get("X-CSRF")
                or request.form.get("csrf_token")
                or (request.is_json and (request.get_json(silent=True) or {}).get("csrf_token"))
            )
            if not sent or sent != session.get("csrf_token"):
                abort(400, description="CSRF token missing or invalid")

    @app.context_processor
    def inject_csrf():
        return {"csrf_token": _csrf_token}

    @app.after_request
    def add_header(response):
        if "text/html" in response.headers.get("Content-Type", ""):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    # Database migration: add acknowledged column to reschedule_request table if missing
    with app.app_context():
        try:
            db.session.execute(db.text("SELECT acknowledged FROM reschedule_request LIMIT 1"))
        except Exception:
            db.session.rollback()
            try:
                db.session.execute(db.text("ALTER TABLE reschedule_request ADD COLUMN acknowledged BOOLEAN DEFAULT 0"))
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                app.logger.error(f"Migration failed: {e}")

    # Database migration: add max_booking_hours column to room table if missing
    with app.app_context():
        try:
            db.session.execute(db.text("SELECT max_booking_hours FROM room LIMIT 1"))
        except Exception:
            db.session.rollback()
            try:
                db.session.execute(db.text("ALTER TABLE room ADD COLUMN max_booking_hours INTEGER DEFAULT 2"))
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                app.logger.error(f"Migration failed: {e}")

        # Force transition any existing NULL room configurations to 2-hour default
        try:
            db.session.execute(db.text("UPDATE room SET max_booking_hours = 2 WHERE max_booking_hours IS NULL"))
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Failed to update default max_booking_hours: {e}")

    # Database migration: add min_booking_hours column to room table if missing
    with app.app_context():
        try:
            db.session.execute(db.text("SELECT min_booking_hours FROM room LIMIT 1"))
        except Exception:
            db.session.rollback()
            try:
                db.session.execute(db.text("ALTER TABLE room ADD COLUMN min_booking_hours FLOAT DEFAULT 3.0"))
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                app.logger.error(f"Migration failed: {e}")

        # Force transition any existing NULL room configurations to 3.0-hour default
        try:
            db.session.execute(db.text("UPDATE room SET min_booking_hours = 3.0 WHERE min_booking_hours IS NULL"))
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Failed to update default min_booking_hours: {e}")

    # Database migration: add parent_id column to booking table if missing
    with app.app_context():
        try:
            db.session.execute(db.text("SELECT parent_id FROM booking LIMIT 1"))
        except Exception:
            db.session.rollback()
            try:
                db.session.execute(db.text("ALTER TABLE booking ADD COLUMN parent_id INTEGER DEFAULT NULL"))
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                app.logger.error(f"Migration failed: {e}")

    # Database migration: create slot_request table if missing
    with app.app_context():
        try:
            db.session.execute(db.text("SELECT 1 FROM slot_request LIMIT 1"))
        except Exception:
            db.session.rollback()
            try:
                db.session.execute(db.text("""
                    CREATE TABLE slot_request (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        booking_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        start_min INTEGER NOT NULL,
                        end_min INTEGER NOT NULL,
                        title VARCHAR(100) NOT NULL,
                        status VARCHAR(20) DEFAULT 'pending',
                        show_name BOOLEAN DEFAULT 0,
                        show_contact BOOLEAN DEFAULT 0,
                        acknowledged BOOLEAN DEFAULT 0,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY(booking_id) REFERENCES booking(id) ON DELETE CASCADE,
                        FOREIGN KEY(user_id) REFERENCES user(id) ON DELETE CASCADE
                    )
                """))
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                app.logger.error(f"Migration failed: {e}")

    # Database migration: add show_name and show_contact columns to slot_request table if missing
    with app.app_context():
        for col, col_type in [("show_name", "BOOLEAN DEFAULT 0"), ("show_contact", "BOOLEAN DEFAULT 0")]:
            try:
                db.session.execute(db.text(f"SELECT {col} FROM slot_request LIMIT 1"))
            except Exception:
                db.session.rollback()
                try:
                    db.session.execute(db.text(f"ALTER TABLE slot_request ADD COLUMN {col} {col_type}"))
                    db.session.commit()
                except Exception as e:
                    db.session.rollback()
                    app.logger.error(f"Migration failed adding {col} to slot_request: {e}")

    return app


def _csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def _persistent_secret(instance_path):
    path = os.path.join(instance_path, "secret_key")
    if os.path.exists(path):
        with open(path) as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(path, "w") as f:
        f.write(key)
    return key
