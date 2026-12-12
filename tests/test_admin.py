from conftest import EQUIPMENT_ID, ROOM_ID, book, bookings

NEW = {"name": "Collaboration Lab", "kind": "room", "location": "Science 210", "capacity": "12",
       "description": "Two displays", "is_active": "on"}


def test_admin_can_add_resource(admin, student):
    r = admin.post("/admin/resources/new", data=NEW)
    assert r.status_code == 302
    assert b"Collaboration Lab" in student.get("/resources").data


def test_new_resource_validation(admin):
    r = admin.post("/admin/resources/new", data={**NEW, "capacity": "0", "kind": "spaceship"})
    assert r.status_code == 400 and b"Capacity must be" in r.data and b"Type must be" in r.data


def test_duplicate_resource_name_rejected(admin):
    r = admin.post("/admin/resources/new", data={**NEW, "name": "Group Room A"})
    assert r.status_code == 400 and b"already exists" in r.data


def test_admin_can_edit_resource(admin):
    r = admin.post(f"/admin/resources/{ROOM_ID}/edit",
                   data={"name": "Group Room A+", "kind": "room", "location": "Library 2F",
                         "capacity": "8", "description": "Bigger", "is_active": "on"})
    assert r.status_code == 302
    assert b"Group Room A+" in admin.get("/admin/resources").data


def test_edit_form_loads_and_missing_resource_is_404(admin):
    assert admin.get(f"/admin/resources/{ROOM_ID}/edit").status_code == 200
    assert admin.get("/admin/resources/999/edit").status_code == 404
    assert admin.post("/admin/resources/999/toggle").status_code == 404


def test_deactivated_resource_disappears_and_cannot_be_booked(admin, student):
    assert admin.post(f"/admin/resources/{ROOM_ID}/toggle").status_code == 302
    assert b"Group Room A" not in student.get("/resources").data
    assert book(student, ROOM_ID).status_code == 404
    admin.post(f"/admin/resources/{ROOM_ID}/toggle")  # reactivate
    assert book(student, ROOM_ID).status_code == 302


def test_admin_approves_pending_request(admin, student, app):
    book(student, EQUIPMENT_ID)
    booking_id = bookings(app)[0]["id"]
    assert admin.post(f"/admin/bookings/{booking_id}/approve").status_code == 302
    assert bookings(app)[0]["status"] == "confirmed"
    r = admin.post(f"/admin/bookings/{booking_id}/approve", follow_redirects=True)
    assert b"Only pending requests" in r.data


def test_admin_can_cancel_any_booking(admin, student, app):
    book(student)
    booking_id = bookings(app)[0]["id"]
    assert admin.post(f"/admin/bookings/{booking_id}/cancel").status_code == 302
    assert bookings(app)[0]["status"] == "cancelled"
    assert admin.post("/admin/bookings/999/approve").status_code == 404


def test_dashboard_shows_stats_and_pending(admin, student):
    book(student, EQUIPMENT_ID)
    r = admin.get("/admin")
    assert r.status_code == 200
    assert b"Pending approvals" in r.data and b"Portable Projector" in r.data and b"Sam Student" in r.data


def test_reservation_filter(admin, student):
    book(student, ROOM_ID)
    book(student, EQUIPMENT_ID, start="12:00", end="13:00")
    pending = admin.get("/admin/bookings?status=pending").data
    assert b"Portable Projector" in pending and b"Group Room A" not in pending
