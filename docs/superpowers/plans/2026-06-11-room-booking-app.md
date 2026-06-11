# ROOM/BOARD Booking App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Multi-user conference-room booking app with the room-board.html sticky-note UI, Flask + SQLite backend, local + Azure AD login, privacy-controlled notes with QR contact, reschedule requests, and admin-managed Raspberry Pi kiosk displays.

**Architecture:** Flask app factory with blueprints (`auth`, `main`, `api`, `kiosk`, `admin`); SQLAlchemy models on SQLite; server-rendered Jinja templates with vanilla JS adapted from `room-board.html` (repo root — the visual source of truth); JSON API for board interactions; kiosk pages authenticated by token URL or pinned IP, polling a JSON endpoint.

**Tech Stack:** Python 3.11+, Flask, Flask-SQLAlchemy, Flask-Login, MSAL, qrcode[pil], pytest.

Spec: `docs/superpowers/specs/2026-06-11-room-booking-design.md`

---

## File map

| Path | Responsibility |
|---|---|
| `requirements.txt`, `run.py`, `.gitignore` | Deps, entrypoint (create DB, seed, run) |
| `app/__init__.py` | App factory, extensions, blueprint registration, CSRF check |
| `app/models.py` | User, Setting, Location, Room, Booking, RescheduleRequest, Kiosk |
| `app/seed.py` | First-run seeding (admin user, demo location/rooms) |
| `app/auth.py` | `/login`, `/logout`, `/auth/azure`, `/auth/azure/callback` |
| `app/main.py` | Pages: locations, room wall, board, my-bookings, profile |
| `app/api.py` | JSON: bookings CRUD, reschedule requests, QR PNG |
| `app/kiosk.py` | `/kiosk/<token>`, kiosk JSON poll, pinned-IP redirect hook |
| `app/admin.py` | Admin CRUD: locations, rooms(+upload), users, AD settings, kiosks, bookings |
| `templates/base.html` | Top bar, paper background, flash area |
| `templates/login.html`, `locations.html`, `rooms.html`, `board.html`, `my_bookings.html`, `profile.html` | User pages |
| `templates/kiosk.html` | Full-screen kiosk wall |
| `templates/admin/*.html` | Admin tabs |
| `static/css/app.css` | Adapted room-board.html styles + new components |
| `static/js/board.js` | Board timeline, composer, notes, reschedule dialog |
| `static/js/kiosk.js` | Poll + render kiosk columns |
| `static/uploads/` | Room images (gitignored) |
| `tests/conftest.py`, `tests/test_*.py` | Pytest fixtures + suites |

## Conventions (all tasks)

- Times are minutes-since-midnight ints; dates are ISO `YYYY-MM-DD` strings client-side, `datetime.date` in DB.
- JSON errors: `{"error": "<human message>"}` with 4xx status.
- CSRF: session token injected as `<meta name="csrf">`, checked on all mutating API/admin POSTs via `X-CSRF` header or form field.
- After each task: run `python -m pytest -q`, expect all green, commit with message given.

---

### Task 1: Scaffold

**Files:** Create `requirements.txt`, `.gitignore`, `run.py`, `app/__init__.py`, `tests/conftest.py`, `tests/test_app.py`.

- [ ] Write `requirements.txt`: flask, flask-sqlalchemy, flask-login, msal, qrcode[pil], pytest
- [ ] `app/__init__.py`: `create_app(test_config=None)` factory — SQLite at `instance/roomboard.db`, secret key from env or random persisted file, registers blueprints (added by later tasks), `login_manager.user_loader`, before_request CSRF check for mutating methods exempting `/auth/*` login POST and kiosk GETs.
- [ ] `tests/conftest.py`: `app` fixture (in-memory SQLite, seeded), `client`, `login(client, username)` helper.
- [ ] Failing test `test_app.py::test_health` (GET `/` redirects anon → `/login`); run pytest (FAIL), implement, run (PASS).
- [ ] Commit `feat: scaffold flask app factory`.

### Task 2: Models + seed

**Files:** Create `app/models.py`, `app/seed.py`. Test: `tests/test_models.py`.

- [ ] Models per spec table. Key details:
  - `User.set_password/check_password` (werkzeug); `role` in {admin,user}; `auth_source` in {local,azure}; `active` bool.
  - `Room.amenities` JSON text column with property returning list; `open_min=480`, `close_min=1200`, `slot_minutes=30`, `advance_days=7` defaults.
  - `Booking.overlaps(room_id, date, start, end, exclude_id=None)` classmethod query.
  - `Kiosk.token = secrets.token_urlsafe(16)` default; `rooms_json` ordered `[{"room_id":1,"direction":"← down the hall"}]`, max 4 enforced in admin layer.
  - `Setting.get(key, default)/set(key, value)` helpers.
- [ ] `seed.py`: if no users → admin/admin (role admin), demo location "HQ — Floor 3", the four prototype rooms (greenhouse/fishbowl/library/attic with caps, subtitles, amenities).
- [ ] Tests: password hashing, overlap detection (touching edges don't overlap: `end==start` ok), Setting helpers. Red → green → commit `feat: data models and seeding`.

### Task 3: Auth

**Files:** Create `app/auth.py`. Test: `tests/test_auth.py`.

- [ ] `/login` GET (page) / POST (local auth, checks `active`, flash on fail). `/logout`.
- [ ] Azure AD: `azure_enabled()` reads Settings `azure_enabled/tenant_id/client_id/client_secret`. `/auth/azure` builds MSAL auth-code URL (state in session) → redirect; `/auth/azure/callback` exchanges code, reads `preferred_username`/`name` claims, auto-provisions `auth_source='azure'` user, logs in. MSAL calls wrapped so tests can monkeypatch `_msal_app()`.
- [ ] Tests: local login ok/bad/inactive; `/auth/azure` 404-or-redirect-to-login when not configured; callback provisions user (monkeypatched MSAL). Red → green → commit `feat: local and azure ad auth`.

### Task 4: Booking API

**Files:** Create `app/api.py`, `app/main.py` (pages: `/` locations→redirect if single, `/location/<id>` wall, `/room/<id>` board shell). Test: `tests/test_bookings.py`.

- [ ] `GET /api/room/<id>/bookings?date=` → list of public note dicts: id, start_min, end_min, title, company, department, color, `name` only if show_name, `has_contact` bool (never the phone), `mine` bool, `qr_url` only if show_contact.
- [ ] `POST /api/room/<id>/bookings` body `{date,start_min,end_min,title,color,show_name,show_contact}`. Validation order: room active → date parses & within `[today, today+advance_days]` → start/end snapped to `slot_minutes`, `start<end`, within `[open_min, close_min]` → not in past (date==today and end<=now → reject start<now) → no overlap. Snapshots user.company/department. 201 + note dict.
- [ ] `DELETE /api/bookings/<id>`: owner or admin else 403. `PUT /api/bookings/<id>`: owner/admin, same validation with `exclude_id`.
- [ ] Tests: create ok; each validation failure (past, outside hours, unsnapped, beyond advance_days, overlap); non-owner delete 403; admin delete 200; phone absent from GET payload. Red → green → commit `feat: booking api with validation`.

### Task 5: Reschedule + QR

**Files:** Modify `app/api.py`, `app/main.py` (`/my-bookings` page). Test: `tests/test_reschedule.py`.

- [ ] `POST /api/bookings/<id>/reschedule-request` `{proposed_date,start_min,end_min,message}` — any logged-in non-owner; owner gets 400 ("it's your booking").
- [ ] `GET /api/my/requests` (incoming pending for my bookings + my outgoing). `POST /api/requests/<id>/accept` (owner only; re-validate slot like Task 4 with exclude_id=booking; move booking; decline other pending requests on that booking) / `.../decline`.
- [ ] `GET /qr/booking/<id>.png` → `tel:<phone>` QR PNG; 404 if booking missing, `show_contact` false, or owner has no phone. Login or valid kiosk token required.
- [ ] Tests: request lifecycle, accept-with-conflict 409, owner-only accept 403, QR 404 when hidden / 200 PNG when shown. Red → green → commit `feat: reschedule requests and contact qr`.

### Task 6: Kiosk backend

**Files:** Create `app/kiosk.py`; modify `app/__init__.py` (before_request pinned-IP redirect). Test: `tests/test_kiosk.py`.

- [ ] `GET /kiosk/<token>` → kiosk page (404 bad/inactive token; no login).
- [ ] `GET /kiosk/<token>/data` → `{now, date, rooms:[{id,name,direction,cap,sub,bookings:[note dicts as Task 4, but no `mine`]}]}` for today.
- [ ] before_request hook: anon GET `/` + `request.remote_addr` matches an active kiosk's `pinned_ip` → redirect to its `/kiosk/<token>`.
- [ ] Tests: valid token 200 anon, bad 404, data shape, pinned-IP redirect (set `environ_base={'REMOTE_ADDR': ...}`), no redirect for logged-in users. Red → green → commit `feat: kiosk token and ip access`.

### Task 7: Admin backend

**Files:** Create `app/admin.py`. Test: `tests/test_admin.py`.

- [ ] `admin_required` decorator (403 for non-admins). Routes (form POSTs, redirect-with-flash):
  - `/admin` dashboard → tabs. Locations CRUD. Rooms CRUD: all attributes; image upload → validate ext {png,jpg,jpeg,webp}, save as `secrets.token_hex(8)+ext` in `static/uploads/`. Delete room blocked if future bookings exist (flash).
  - Users: create local user, edit profile/role/active, reset password. Cannot demote/deactivate yourself.
  - Settings: Azure AD form (secret write-only: blank input keeps old).
  - Kiosks: CRUD; orientation portrait|landscape; up to 4 room rows each with direction text; regenerate token; pinned IP optional.
  - Bookings: table with filters, admin delete.
- [ ] Tests: non-admin 403 on `/admin`; room create; user create; kiosk create caps rooms at 4; azure settings save keeps secret on blank. Red → green → commit `feat: admin panel backend`.

### Task 8: User frontend

**Files:** Create `templates/base.html`, `login.html`, `locations.html`, `rooms.html`, `board.html`, `my_bookings.html`, `profile.html`, `static/css/app.css`, `static/js/board.js`. Modify `app/main.py` to render them.

- [ ] Port `room-board.html` CSS into `app.css` (keep custom property names). Add: login card (sticky-note styled), date strip chips, privacy toggles, reschedule dialog, request badges.
- [ ] `board.html` + `board.js`: server injects room JSON + selected date; fetch bookings; render ruler/track/notes exactly like prototype (`makeNote`, `writeInto`, ghost, composer). Composer adds privacy checkboxes ("show my name", "show contact QR" — disabled with hint if profile has no phone) and posts to API; `flunk()` shows API error. Notes: ✕ only when `mine||admin`; others get ↺ reschedule button opening dialog; QR `<img>` on note when `qr_url`.
- [ ] Date strip: today + advance_days chips; changing date refetches.
- [ ] My-bookings page: my notes + incoming requests (accept/decline buttons) + outgoing status. Profile page: name/company/department/phone form.
- [ ] Manual check via `python run.py` (visual). Commit `feat: user-facing ui`.

### Task 9: Kiosk + admin UI

**Files:** Create `templates/kiosk.html`, `static/js/kiosk.js`, `templates/admin/*.html` (layout + tab per section).

- [ ] Kiosk: dark-chrome header (room/board logo, clock, date), N columns (1–4) each with room name + direction label + today's notes laid out vertically by time; `portrait` orientation = CSS `transform: rotate(90deg)` wrapper sized to viewport. Poll `/kiosk/<token>/data` every 30 s; `location.reload()` hourly.
- [ ] Admin kiosk form: live preview `<iframe>`-free — a scaled div mock rendering chosen orientation/rooms/directions with sample notes, updates on input change. Copyable kiosk URL + "open" link.
- [ ] Admin tabs styled to match paper aesthetic. Commit `feat: kiosk display and admin ui`.

### Task 10: Verify + finish

- [ ] `python -m pytest -q` all green.
- [ ] Manual run: login admin/admin → create user → book → privacy variants → reschedule round-trip → kiosk URL in second browser profile.
- [ ] `README.md`: setup, default creds (change them!), Azure AD app-registration steps (redirect URI `/auth/azure/callback`), Raspberry Pi kiosk setup snippet (chromium --kiosk autostart), config notes.
- [ ] Final commit `docs: readme` + summary.

---

## Self-review

- Spec coverage: every spec section maps to a task (auth→3, booking/privacy→4/5/8, reschedule→5/8, kiosk→6/9, admin→7/9, advance_days→2/4/8, images→7, tests→all). ✔
- No placeholders; route signatures, validation order, and payload shapes pinned. Visual code intentionally references `room-board.html` in-repo as the canonical source to port, not a TBD. ✔
- Type consistency: note dict shape defined in Task 4, reused by 5/6/8/9. ✔
