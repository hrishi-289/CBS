from app import db
from app.models import Location, Room, User


def seed_if_empty():
    if User.query.count():
        return
    admin = User(
        username="admin",
        role="admin",
        name="Administrator",
        company="ROOM/BOARD",
        department="Facilities",
    )
    admin.set_password("admin")
    db.session.add(admin)

    loc = Location(name="HQ — Floor 3", notes="North wing wall")
    db.session.add(loc)
    db.session.flush()

    demo_rooms = [
        ("The Greenhouse", 12, "South corner · all glass", ["4K screen", "Whiteboard wall", "Too many plants"]),
        ("The Fishbowl", 4, "Mid-floor · zero privacy", ["Round table", "Jamboard", "Everyone sees you"]),
        ("The Library", 8, "East wing · whisper rules", ["Long oak desk", "Reading lamps", "Actual silence"]),
        ("The Attic", 6, "Top floor · slanted roof", ["Skylight", "Sofas", "Mind your head"]),
    ]
    for name, cap, sub, amen in demo_rooms:
        room = Room(location_id=loc.id, name=name, capacity=cap, subtitle=sub)
        room.amenities = amen
        db.session.add(room)

    db.session.commit()
