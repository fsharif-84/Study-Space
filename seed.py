from datetime import date, timedelta

from app import create_app
from database import get_db, reset_db
from models import BookingService, ResourceService, UserService

DEMO_PASSWORDS = {
    "admin@studyspace.com": "Admin123!",
    "student@studyspace.com": "Student123!",
    "faizan@studyspace.com": "Faizan123!",
}

DEMO_RESOURCES = [
    {"name": "Library Group Room A", "kind": "room", "location": "Library, 2nd floor", "capacity": 6,
     "description": "Whiteboard, wall display with HDMI, seats 6."},
    {"name": "Library Group Room B", "kind": "room", "location": "Library, 2nd floor", "capacity": 4,
     "description": "Small group room with whiteboard."},
    {"name": "Quiet Study Pod 1", "kind": "room", "location": "Library, 1st floor", "capacity": 1,
     "description": "Single-person silent pod with desk lamp and outlet."},
    {"name": "Collaboration Lab", "kind": "room", "location": "Science building, room 210", "capacity": 12,
     "description": "Large table, two displays, ideal for project teams."},
    {"name": "Presentation Practice Room", "kind": "room", "location": "Student centre, lower level",
     "capacity": 8, "description": "Projector, podium and rows of seats for rehearsing talks."},
    {"name": "Portable Projector", "kind": "equipment", "location": "AV Services desk", "capacity": 1,
     "description": "1080p projector with HDMI and USB-C adapters."},
    {"name": "VR Headset Kit", "kind": "equipment", "location": "XR Lab", "capacity": 1,
     "description": "Standalone VR headset with controllers and charging cable."},
    {"name": "Raspberry Pi 4 Kit", "kind": "equipment", "location": "IT Help Desk", "capacity": 1,
     "description": "Pi 4 (4 GB), case, power supply, 32 GB microSD."},
    {"name": "DSLR Camera Kit", "kind": "equipment", "location": "AV Services desk", "capacity": 1,
     "description": "Camera body, 18-55 mm lens, tripod, two batteries."},
    {"name": "Arduino Starter Kit", "kind": "equipment", "location": "IT Help Desk", "capacity": 1,
     "description": "Uno board, breadboard, sensors. Currently under repair.", "is_active": False},
]


def seed(app):
    with app.app_context():
        db = get_db()
        reset_db()
        admin = UserService.register(db, "StudySpace Admin", "admin@studyspace.com", "Admin123!", role="admin")
        student = UserService.register(db, "Demo Student", "student@studyspace.com", "Student123!")
        faizan = UserService.register(db, "Faizan", "faizan@studyspace.com", "Faizan123!")
        for item in DEMO_RESOURCES:
            ResourceService.create(db, item)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        later = (date.today() + timedelta(days=3)).isoformat()
        BookingService.create(db, student, 1, tomorrow, "10:00", "12:00", "COSC-3506 group study")
        BookingService.create(db, faizan, 1, tomorrow, "13:00", "14:30", "Linear algebra review")
        BookingService.create(db, faizan, 4, later, "15:00", "17:00", "Capstone team meeting")
        BookingService.create(db, student, 6, later, "09:00", "11:00", "Class presentation")  # pending
        BookingService.create(db, faizan, 7, tomorrow, "16:00", "18:00", "XR assignment testing")  # pending
        print("Seeded demo data:")
        for email, password in DEMO_PASSWORDS.items():
            print(f"  {email:28s} password: {password}")
        return admin


if __name__ == "__main__":
    seed(create_app())
