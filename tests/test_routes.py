import pytest

from app import create_app
from conftest import EQUIPMENT_ID, book, bookings


@pytest.mark.parametrize("path", ["/login", "/register"])
def test_public_pages(client, path):
    assert client.get(path).status_code == 200


def test_root_redirects(client, student, admin):
    assert client.get("/").headers["Location"].endswith("/login")
    assert student.get("/").headers["Location"].endswith("/resources")
    assert admin.get("/").headers["Location"].endswith("/admin")


@pytest.mark.parametrize("path", ["/resources", "/resources?q=room&kind=room", "/resources/1",
                                  "/resources/1?date=bad-date", "/resources/2", "/my-bookings"])
def test_student_pages_load(student, path):
    student_has_data = book(student, EQUIPMENT_ID)  #pending booking so tables are filled
    assert student_has_data.status_code in (302, 409)
    assert student.get(path).status_code == 200


@pytest.mark.parametrize("path", ["/admin", "/admin/resources", "/admin/resources/new", "/admin/resources/1/edit",
                                  "/admin/bookings", "/admin/bookings?status=pending",
                                  "/admin/bookings?status=confirmed", "/admin/bookings?status=cancelled",
                                  "/resources", "/resources/3"])
def test_admin_pages_load(admin, path):
    assert admin.get(path).status_code == 200


def test_logged_in_user_visiting_login_is_redirected(student):
    assert student.get("/login").status_code == 302
    assert student.get("/register").status_code == 302


def test_custom_404_page(student):
    r = student.get("/no-such-page")
    assert r.status_code == 404 and b"Page not found" in r.data


def test_wrong_method_is_405(student):
    assert student.get("/logout").status_code == 405


def test_csrf_token_required_when_enabled(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": "x", "DATABASE": str(tmp_path / "csrf.db")})
    c = app.test_client()
    c.post("/register", data={"name": "Csrf User", "email": "c@test.ca", "password": "Secret123",
                              "confirm_password": "Secret123"})
    r = c.post("/login", data={"email": "c@test.ca", "password": "Secret123"})
    assert r.status_code == 400 and b"security token" in r.data
    c.get("/login")
    with c.session_transaction() as s:
        token = s["csrf_token"]
    r = c.post("/register", data={"csrf_token": token, "name": "Csrf User", "email": "c@test.ca",
                                  "password": "Secret123", "confirm_password": "Secret123"})
    assert r.status_code == 302


def test_full_student_journey(student, admin, app):
    """Register-to-approval happy path across both roles."""
    assert book(student, EQUIPMENT_ID, start="15:00", end="16:00").status_code == 302
    booking_id = bookings(app)[0]["id"]
    assert b"Pending" in student.get("/my-bookings").data
    admin.post(f"/admin/bookings/{booking_id}/approve")
    assert b"Confirmed" in student.get("/my-bookings").data
