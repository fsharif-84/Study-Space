from datetime import timedelta

import pytest

from conftest import EQUIPMENT_ID, INACTIVE_ID, ROOM_ID, TODAY, TOMORROW, book, bookings


def test_room_booking_is_confirmed_immediately(student, app):
    r = book(student)
    assert r.status_code == 302 and r.headers["Location"].endswith("/my-bookings")
    rows = bookings(app)
    assert len(rows) == 1 and rows[0]["status"] == "confirmed"


def test_equipment_booking_waits_for_approval(student, app):
    assert book(student, EQUIPMENT_ID).status_code == 302
    assert bookings(app)[0]["status"] == "pending"


@pytest.mark.parametrize("start, end", [("10:30", "11:30"), ("09:00", "10:30"), ("10:15", "10:45"), ("09:00", "12:00")])
def test_overlapping_booking_is_rejected(student, other_student, app, start, end):
    assert book(student, start="10:00", end="11:00").status_code == 302
    r = book(other_student, start=start, end=end)
    assert r.status_code == 409 and b"overlaps an existing booking" in r.data
    assert len(bookings(app)) == 1


def test_pending_equipment_request_also_blocks_the_slot(student, other_student):
    book(student, EQUIPMENT_ID)
    assert book(other_student, EQUIPMENT_ID).status_code == 409


def test_back_to_back_bookings_are_allowed(student, other_student, app):
    assert book(student, start="10:00", end="11:00").status_code == 302
    assert book(other_student, start="11:00", end="12:00").status_code == 302
    assert book(other_student, start="09:00", end="10:00").status_code == 302
    assert len(bookings(app)) == 3


def test_same_time_on_different_resource_is_allowed(student):
    assert book(student, ROOM_ID).status_code == 302
    assert book(student, EQUIPMENT_ID).status_code == 302


def test_cancelled_booking_frees_the_slot(student, other_student, app):
    book(student)
    booking_id = bookings(app)[0]["id"]
    assert student.post(f"/bookings/{booking_id}/cancel").status_code == 302
    assert bookings(app)[0]["status"] == "cancelled"
    assert book(other_student).status_code == 302


@pytest.mark.parametrize("day, start, end, message", [
    ((TODAY - timedelta(days=1)).isoformat(), "10:00", "11:00", b"in the past"),
    ((TODAY + timedelta(days=31)).isoformat(), "10:00", "11:00", b"at most 30 days ahead"),
    ("2026-13-45", "10:00", "11:00", b"valid date"),
    (TOMORROW, "11:00", "10:00", b"End time must be after"),
    (TOMORROW, "07:00", "08:30", b"between 08:00 and 22:00"),
    (TOMORROW, "21:00", "22:30", b"between 08:00 and 22:00"),
    (TOMORROW, "10:00", "15:00", b"at most 4 hours"),
    (TOMORROW, "10:00", "10:15", b"at least 30 minutes"),
    (TOMORROW, "ten", "11:00", b"HH:MM"),
])
def test_invalid_slots_are_rejected(student, app, day, start, end, message):
    r = book(student, day=day, start=start, end=end)
    assert r.status_code == 400 and message in r.data
    assert bookings(app) == []


def test_purpose_length_limit(student):
    assert book(student, purpose="x" * 201).status_code == 400


def test_student_booking_limit(student, app):
    for hour in range(8, 18, 2):
        assert book(student, start=f"{hour:02d}:00", end=f"{hour + 1:02d}:00").status_code == 302
    r = book(student, start="19:00", end="20:00")
    assert r.status_code == 400 and b"upcoming bookings" in r.data


def test_cannot_cancel_someone_elses_booking(student, other_student, app):
    book(student)
    booking_id = bookings(app)[0]["id"]
    assert other_student.post(f"/bookings/{booking_id}/cancel").status_code == 403
    assert bookings(app)[0]["status"] == "confirmed"


def test_cancelling_twice_shows_message(student, app):
    book(student)
    booking_id = bookings(app)[0]["id"]
    student.post(f"/bookings/{booking_id}/cancel")
    r = student.post(f"/bookings/{booking_id}/cancel", follow_redirects=True)
    assert r.status_code == 200 and b"already cancelled" in r.data


def test_cancel_missing_booking_is_404(student):
    assert student.post("/bookings/999/cancel").status_code == 404


def test_inactive_and_missing_resources_are_hidden_from_students(student):
    assert student.get(f"/resources/{INACTIVE_ID}").status_code == 404
    assert book(student, INACTIVE_ID).status_code == 404
    assert student.get("/resources/999").status_code == 404


def test_my_bookings_lists_upcoming(student):
    book(student, purpose="Exam prep")
    r = student.get("/my-bookings")
    assert r.status_code == 200 and b"Group Room A" in r.data and b"Exam prep" in r.data


def test_detail_page_shows_booked_slot(student, other_student):
    book(student, start="13:00", end="14:30")
    r = other_student.get(f"/resources/{ROOM_ID}?date={TOMORROW}")
    assert r.status_code == 200 and b"13:00" in r.data and b"14:30" in r.data


def test_catalog_search_and_filter(student):
    r = student.get("/resources?q=projector")
    assert b"Portable Projector" in r.data and b"Group Room A" not in r.data
    r = student.get("/resources?kind=room")
    assert b"Group Room A" in r.data and b"Portable Projector" not in r.data
    assert b"Quiet Pod" not in student.get("/resources").data  # inactive


def test_catalog_empty_search(student):
    r = student.get("/resources?q=zzzz")
    assert r.status_code == 200 and b"No resources match" in r.data
