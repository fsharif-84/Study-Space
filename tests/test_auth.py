import pytest
from werkzeug.security import check_password_hash

from conftest import login
from database import get_db


def test_register_creates_student_with_hashed_password(client, app):
    r = client.post("/register", data={"name": "New Person", "email": "New@Test.ca",
                                       "password": "Secret123", "confirm_password": "Secret123"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/resources")
    with app.app_context():
        row = get_db().execute("SELECT * FROM users WHERE email = 'new@test.ca'").fetchone()
    assert row["role"] == "student"
    assert row["password_hash"] != "Secret123"
    assert check_password_hash(row["password_hash"], "Secret123")


def test_password_hashes_are_salted(app):
    with app.app_context():
        hashes = [r[0] for r in get_db().execute(
            "SELECT password_hash FROM users WHERE email IN ('sam@test.ca', 'ria@test.ca')")]
    assert len(hashes) == 2 and hashes[0] != hashes[1]  # its the same password with different hasg


def test_duplicate_email_rejected(client):
    r = client.post("/register", data={"name": "Sam Again", "email": "SAM@test.ca",
                                       "password": "Secret123", "confirm_password": "Secret123"})
    assert r.status_code == 400 and b"already exists" in r.data


@pytest.mark.parametrize("data, message", [
    ({"name": "A", "email": "a@test.ca", "password": "Secret123", "confirm_password": "Secret123"}, b"Name must"),
    ({"name": "Al", "email": "not-an-email", "password": "Secret123", "confirm_password": "Secret123"}, b"valid email"),
    ({"name": "Al", "email": "al@test.ca", "password": "short1", "confirm_password": "short1"}, b"at least 8"),
    ({"name": "Al", "email": "al@test.ca", "password": "longpassword", "confirm_password": "longpassword"}, b"at least 8"),
    ({"name": "Al", "email": "al@test.ca", "password": "Secret123", "confirm_password": "Secret999"}, b"do not match"),
])
def test_invalid_registration_rejected(client, data, message):
    r = client.post("/register", data=data)
    assert r.status_code == 400 and message in r.data


def test_student_login_goes_to_catalog(client):
    r = login(client, "sam@test.ca", "Student123!")
    assert r.status_code == 302 and r.headers["Location"].endswith("/resources")


def test_admin_login_goes_to_dashboard(client):
    r = login(client, "ADMIN@test.ca", "Admin123!")  # email is case-insensitive
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin")


def test_wrong_password_rejected(client):
    r = login(client, "sam@test.ca", "wrong-password1")
    assert r.status_code == 401 and b"Incorrect email or password" in r.data


def test_logout_ends_session(student):
    assert student.post("/logout").status_code == 302
    r = student.get("/resources")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


@pytest.mark.parametrize("path", ["/resources", "/resources/1", "/my-bookings", "/admin", "/admin/bookings"])
def test_pages_require_login(client, path):
    r = client.get(path)
    assert r.status_code == 302 and "/login" in r.headers["Location"]


@pytest.mark.parametrize("method, path", [
    ("get", "/admin"), ("get", "/admin/resources"), ("get", "/admin/resources/new"),
    ("get", "/admin/resources/1/edit"), ("get", "/admin/bookings"), ("post", "/admin/resources/1/toggle"),
])
def test_students_cannot_use_admin_pages(student, method, path):
    assert getattr(student, method)(path).status_code == 403


def test_login_next_parameter_cannot_redirect_off_site(client):
    r = client.post("/login?next=//evil.example.com", data={"email": "sam@test.ca", "password": "Student123!"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/resources")


def test_login_returns_to_requested_page(client):
    r = client.post("/login", data={"email": "sam@test.ca", "password": "Student123!", "next": "/my-bookings"})
    assert r.headers["Location"].endswith("/my-bookings")
