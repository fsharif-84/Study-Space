import os
import sys
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from database import get_db  # noqa: E402
from models import ResourceService, UserService  # noqa: E402

TODAY = date.today()
TOMORROW = (TODAY + timedelta(days=1)).isoformat()

ROOM_ID, EQUIPMENT_ID, INACTIVE_ID = 1, 2, 3


@pytest.fixture
def app(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": "test", "CSRF_ENABLED": False,
                      "DATABASE": str(tmp_path / "test.db")})
    with app.app_context():
        db = get_db()
        UserService.register(db, "Admin User", "admin@test.ca", "Admin123!", role="admin")
        UserService.register(db, "Sam Student", "sam@test.ca", "Student123!")
        UserService.register(db, "Ria Student", "ria@test.ca", "Student123!")
        ResourceService.create(db, {"name": "Group Room A", "kind": "room", "location": "Library",
                                    "capacity": 6, "description": "Whiteboard"})
        ResourceService.create(db, {"name": "Portable Projector", "kind": "equipment", "location": "AV desk",
                                    "capacity": 1, "description": "HDMI"})
        ResourceService.create(db, {"name": "Quiet Pod", "kind": "room", "location": "Library",
                                    "capacity": 1, "description": "", "is_active": False})
    return app


def login(client, email, password):
    return client.post("/login", data={"email": email, "password": password})


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def student(app):
    c = app.test_client()
    assert login(c, "sam@test.ca", "Student123!").status_code == 302
    return c


@pytest.fixture
def other_student(app):
    c = app.test_client()
    assert login(c, "ria@test.ca", "Student123!").status_code == 302
    return c


@pytest.fixture
def admin(app):
    c = app.test_client()
    assert login(c, "admin@test.ca", "Admin123!").status_code == 302
    return c


def book(client, resource_id=ROOM_ID, day=TOMORROW, start="10:00", end="11:00", purpose="Study"):
    return client.post(f"/resources/{resource_id}/book",
                       data={"date": day, "start_time": start, "end_time": end, "purpose": purpose})


def bookings(app):
    with app.app_context():
        return [dict(r) for r in get_db().execute("SELECT * FROM bookings ORDER BY id")]
