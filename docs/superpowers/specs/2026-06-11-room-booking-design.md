# ROOM/BOARD — Conference Room Booking Web App — Design

Date: 2026-06-11
Status: Approved by user (chat, 2026-06-11)

## Purpose

Turn the `room-board.html` prototype (sticky-note conference room wall) into a real
multi-user booking system: Flask + SQLite backend, Azure AD (Entra ID) and local
login, locations → rooms → timeline slot booking with privacy-controlled sticky
notes, in-app reschedule requests, and an admin panel that manages Raspberry Pi
kiosk companion displays.

## Stack

- **Backend:** Flask, Flask-SQLAlchemy (SQLite), Flask-Login, MSAL (Azure AD
  OAuth), `qrcode` + Pillow (server-side QR PNGs).
- **Frontend:** Server-rendered Jinja templates + vanilla JS, preserving the
  room-board.html visual language (paper grid, taped sticky notes, handwriting
  composer). No build step — light enough for Raspberry Pi Chromium kiosks.
- **Layout:**
  - `run.py` — entrypoint; creates DB, seeds `admin`/`admin` + demo data on first run.
  - `app/__init__.py` — app factory.
  - `app/models.py` — all models.
  - `app/auth.py` — local + Azure AD login routes.
  - `app/routes.py` — user-facing pages + booking/reschedule JSON API.
  - `app/kiosk.py` — kiosk display routes (token/IP auth).
  - `app/admin.py` — admin panel.
  - `templates/`, `static/` (CSS, JS, uploaded room images in `static/uploads/`).

## Authentication

- Login page: local username/password form, plus a **"Sign in with Microsoft"**
  button rendered only when Azure AD is configured.
- **Azure AD:** MSAL authorization-code flow. Admin configures tenant ID, client
  ID, client secret, and enabled flag in the admin panel; stored in the
  `Setting` key-value table (secret never re-displayed). AD users are
  auto-provisioned on first login with role `user`, marked `auth_source='azure'`.
- **Local users:** created by admins; passwords hashed (werkzeug). Roles:
  `admin`, `user`.
- **Profile:** every user has display name, email, company, department, phone —
  used as defaults on the booking composer.

## Data model

| Model | Fields (essentials) |
|---|---|
| `User` | username, email, password_hash (nullable for AD), auth_source local/azure, role, name, company, department, phone |
| `Setting` | key, value — Azure AD config, misc app settings |
| `Location` | name, address/notes |
| `Room` | location_id, name, capacity, subtitle, description, amenities (JSON list), image filename, open_min/close_min (day window), slot_minutes (snap, default 30), **advance_days** (how far ahead bookable), active |
| `Booking` | room_id, user_id, date, start_min, end_min, title (reason), company + department snapshot, color, **show_name**, **show_contact**, created_at |
| `RescheduleRequest` | booking_id, requester_id, proposed_date/start_min/end_min, message, status pending/accepted/declined, created_at |
| `Kiosk` | name, token (urlsafe random), pinned_ip (optional), orientation portrait/landscape, location_id, rooms (ordered JSON: `[{room_id, direction}]`, 1–4 entries), active |

## Booking flow

1. Login → location picker (skipped if only one location).
2. Room wall: cards with image (uploaded or duotone SVG fallback), capacity,
   amenities, live FREE/BUSY status — straight from the prototype.
3. Board view: date strip (today + N days, N = room.advance_days), hour ruler,
   click timeline → ghost slot → sticky-note composer (reason, duration chips,
   color swatches, privacy toggles).
4. Note content: always shows time, **company, department, reason**. Optional,
   per booking: owner's **name** and a **phone QR code** (`tel:` payload PNG
   served at `/qr/booking/<id>`, 404 unless `show_contact`).
5. Server validation (authoritative): inside room hours, snapped to
   slot_minutes, no overlap, date within `[today, today+advance_days]`, not in
   the past. Errors return JSON and shake the composer (prototype `flunk()`).

## Note permissions & reschedule

- Peel-off ✕ (delete) and edit: owner or admin only. Others never get the control,
  and the API enforces it (403).
- Other users see **"request reschedule"** on hover: dialog with proposed
  date/time + message → creates `RescheduleRequest`.
- Owner sees pending requests (badge in "My bookings"); accept moves the booking
  (re-validated for conflicts) and declines siblings; decline just closes it.
- Privacy: if `show_contact` is off, the requester sees no phone/QR anywhere —
  the in-app request is the only channel. If on, the QR is also shown in the
  request dialog for direct contact.

## Kiosk companion devices (Raspberry Pi)

- Admin registers a device → gets `/kiosk/<token>` to point Chromium at
  (`chromium-browser --kiosk http://server/kiosk/<token>`).
- Optional **pinned IP**: unauthenticated requests to `/` from that IP redirect
  to the device's kiosk page — covers the "just open the website" case while
  the token URL survives DHCP changes.
- Kiosk page: login-free, full-screen wall for the device's 1–4 rooms; each room
  column has name + **direction label** (e.g. "← down the hall"), today's
  sticky notes, clock header. Orientation portrait/landscape via CSS rotation.
  Polls a JSON endpoint every 30 s and re-renders; reloads page hourly for
  resilience.
- Admin config screen has a **live scaled preview** of layout, orientation and
  direction labels with sample notes.

## Admin panel

Tabs: **Locations** (CRUD), **Rooms** (CRUD, all attributes, image upload,
advance_days, hours), **Users** (create local users, set roles/profile, deactivate),
**Azure AD** (tenant/client/secret, enable toggle), **Kiosks** (CRUD, preview,
copyable URL, regenerate token), **Bookings** (overview, admin delete).

## Error handling

- All booking/reschedule mutations return structured JSON errors; UI surfaces
  them inline. CSRF token on session-authenticated POSTs. Uploads restricted to
  image extensions, stored with random names.

## Testing

Pytest + Flask test client: auth (local login, role gates), booking rules
(overlap, hours, advance window, snapping), permissions (non-owner delete → 403),
privacy (QR endpoint 404 when contact hidden; phone never in any response unless
shown), reschedule lifecycle (request → accept moves booking / declines on
conflict), kiosk access (valid token, bad token 404, pinned-IP redirect).
