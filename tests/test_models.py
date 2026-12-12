from datetime import date

import pytest

from models import Booking, BookingService, ValidationError

DAY = date(2026, 12, 14)


def test_parse_slot_accepts_valid_slot():
    assert BookingService.parse_slot("2026-12-15", "09:00", "10:30", today=DAY) == ("2026-12-15", "09:00", "10:30")


def test_parse_slot_allows_full_opening_hours_edges():
    assert BookingService.parse_slot("2026-12-15", "08:00", "09:00", today=DAY)
    assert BookingService.parse_slot("2026-12-15", "21:00", "22:00", today=DAY)


def test_parse_slot_rejects_start_time_already_passed_today():
    with pytest.raises(ValidationError):
        BookingService.parse_slot("2026-12-14", "09:00", "10:00", today=DAY, now="09:30")
    assert BookingService.parse_slot("2026-12-14", "10:00", "11:00", today=DAY, now="09:30")


def test_last_bookable_day():
    assert BookingService.parse_slot("2027-01-13", "10:00", "11:00", today=DAY)
    with pytest.raises(ValidationError):
        BookingService.parse_slot("2027-01-14", "10:00", "11:00", today=DAY)


def make(start, end, status="confirmed"):
    return Booking(1, 1, 1, "2026-12-15", start, end, "", status)


@pytest.mark.parametrize("start, end, expected", [
    ("09:00", "10:00", False),  #ends when booking starts
    ("11:00", "12:00", False),  #starts when booking ends
    ("09:30", "10:30", True),
    ("10:30", "11:30", True),
    ("10:15", "10:45", True),
    ("09:00", "12:00", True),
])
def test_overlap_rule(start, end, expected):
    assert make("10:00", "11:00").overlaps(start, end) is expected


def test_cancelled_booking_never_overlaps():
    assert make("10:00", "11:00", "cancelled").overlaps("10:00", "11:00") is False


def test_timeline_position():
    b = make("15:00", "18:30")
    assert b.timeline_left == 50.0 and b.timeline_width == 25.0
