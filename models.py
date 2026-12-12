from __future__ import annotations

import re
import sqlite3
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta

from werkzeug.security import check_password_hash, generate_password_hash

OPEN_TIME = "08:00"
CLOSE_TIME = "22:00"
MIN_BOOKING_MINUTES = 30
MAX_BOOKING_MINUTES = 240
MAX_DAYS_AHEAD = 30
MAX_ACTIVE_BOOKINGS = 5
ACTIVE_STATUSES = ("pending", "confirmed")
KINDS = ("room", "equipment")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

class StudySpaceError(Exception):
    status_code = 400


class ValidationError(StudySpaceError):
    status_code = 400


class PermissionDenied(StudySpaceError):
    status_code = 403


class NotFound(StudySpaceError):
    status_code = 404


class ConflictError(StudySpaceError):
    status_code = 409


def to_minutes(hhmm: str) -> int:
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)


DAY_MINUTES = to_minutes(CLOSE_TIME) - to_minutes(OPEN_TIME)

@dataclass
class User:
    id: int
    name: str
    email: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @classmethod
    def from_row(cls, row) -> "User":
        return cls(row["id"], row["name"], row["email"], row["role"])


@dataclass
class Resource:
    id: int
    name: str
    kind: str
    location: str
    capacity: int
    description: str
    is_active: bool

    @property
    def requires_approval(self) -> bool:
        return self.kind == "equipment"

    def to_dict(self) -> dict:
        data = asdict(self)
        data["requires_approval"] = self.requires_approval
        return data

    @classmethod
    def from_row(cls, row) -> "Resource":
        return cls(row["id"], row["name"], row["kind"], row["location"],
                   row["capacity"], row["description"], bool(row["is_active"]))


@dataclass
class Booking:
    id: int
    user_id: int
    resource_id: int
    booking_date: str
    start_time: str
    end_time: str
    purpose: str
    status: str
    resource_name: str = ""
    resource_kind: str = ""
    user_name: str = ""
    user_email: str = ""

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    def overlaps(self, start: str, end: str) -> bool:
        """Two slots overlap when each one starts before the other ends."""
        return self.is_active and self.start_time < end and start < self.end_time

    @property
    def timeline_left(self) -> float:
        return round(100 * (to_minutes(self.start_time) - to_minutes(OPEN_TIME)) / DAY_MINUTES, 2)

    @property
    def timeline_width(self) -> float:
        return round(100 * (to_minutes(self.end_time) - to_minutes(self.start_time)) / DAY_MINUTES, 2)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_row(cls, row) -> "Booking":
        keys = row.keys()
        extra = {k: row[k] for k in ("resource_name", "resource_kind", "user_name", "user_email") if k in keys}
        return cls(row["id"], row["user_id"], row["resource_id"], row["booking_date"],
                   row["start_time"], row["end_time"], row["purpose"], row["status"], **extra)

class UserService:
    @staticmethod
    def register(db, name, email, password, confirm=None, role="student") -> User:
        name = (name or "").strip()
        email = (email or "").strip().lower()
        password = password or ""
        errors = []
        if not 2 <= len(name) <= 80:
            errors.append("Name must be 2 to 80 characters.")
        if not EMAIL_RE.match(email):
            errors.append("Enter a valid email address.")
        if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
            errors.append("Password must be at least 8 characters and include a letter and a number.")
        if confirm is not None and password != confirm:
            errors.append("Passwords do not match.")
        if role not in ("student", "admin"):
            errors.append("Invalid role.")
        if errors:
            raise ValidationError(" ".join(errors))
        try:
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
                (name, email, generate_password_hash(password), role),
            )
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            raise ValidationError("An account with that email already exists.")
        return User(cur.lastrowid, name, email, role)

    @staticmethod
    def authenticate(db, email, password):
        row = db.execute("SELECT * FROM users WHERE email = ?", ((email or "").strip().lower(),)).fetchone()
        if row is None or not check_password_hash(row["password_hash"], password or ""):
            return None
        return User.from_row(row)

    @staticmethod
    def get(db, user_id):
        if user_id is None:
            return None
        row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return User.from_row(row) if row else None

    @staticmethod
    def count_students(db) -> int:
        return db.execute("SELECT COUNT(*) FROM users WHERE role = 'student'").fetchone()[0]


class ResourceService:
    @staticmethod
    def search(db, q="", kind="", include_inactive=False) -> list[Resource]:
        sql = "SELECT * FROM resources WHERE 1 = 1"
        params: list = []
        if not include_inactive:
            sql += " AND is_active = 1"
        if kind in KINDS:
            sql += " AND kind = ?"
            params.append(kind)
        q = (q or "").strip()
        if q:
            like = f"%{q}%"
            sql += " AND (name LIKE ? OR location LIKE ? OR description LIKE ?)"
            params += [like, like, like]
        sql += " ORDER BY kind DESC, name"
        return [Resource.from_row(r) for r in db.execute(sql, params)]

    @staticmethod
    def get(db, resource_id) -> Resource:
        row = db.execute("SELECT * FROM resources WHERE id = ?", (resource_id,)).fetchone()
        if row is None:
            raise NotFound("Resource not found.")
        return Resource.from_row(row)

    @staticmethod
    def validate(data) -> dict:
        name = (data.get("name") or "").strip()
        kind = (data.get("kind") or "").strip()
        location = (data.get("location") or "").strip()
        description = (data.get("description") or "").strip()
        active = data.get("is_active", True)
        if isinstance(active, str):
            active = active.lower() in ("1", "on", "true", "yes")
        errors = []
        if not 2 <= len(name) <= 100:
            errors.append("Name must be 2 to 100 characters.")
        if kind not in KINDS:
            errors.append("Type must be 'room' or 'equipment'.")
        if not 2 <= len(location) <= 100:
            errors.append("Location must be 2 to 100 characters.")
        try:
            capacity = int(data.get("capacity") or 0)
        except (TypeError, ValueError):
            capacity = 0
        if not 1 <= capacity <= 500:
            errors.append("Capacity must be a whole number from 1 to 500.")
        if len(description) > 500:
            errors.append("Description must be 500 characters or fewer.")
        if errors:
            raise ValidationError(" ".join(errors))
        return {"name": name, "kind": kind, "location": location, "capacity": capacity,
                "description": description, "is_active": 1 if active else 0}

    @staticmethod
    def create(db, data) -> Resource:
        clean = ResourceService.validate(data)
        try:
            cur = db.execute(
                "INSERT INTO resources (name, kind, location, capacity, description, is_active)"
                " VALUES (:name, :kind, :location, :capacity, :description, :is_active)", clean)
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            raise ValidationError("A resource with that name already exists.")
        return ResourceService.get(db, cur.lastrowid)

    @staticmethod
    def update(db, resource_id, data) -> Resource:
        ResourceService.get(db, resource_id)  # raises NotFound
        clean = ResourceService.validate(data)
        clean["id"] = resource_id
        try:
            db.execute(
                "UPDATE resources SET name = :name, kind = :kind, location = :location, capacity = :capacity,"
                " description = :description, is_active = :is_active WHERE id = :id", clean)
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            raise ValidationError("A resource with that name already exists.")
        return ResourceService.get(db, resource_id)

    @staticmethod
    def toggle(db, resource_id) -> Resource:
        resource = ResourceService.get(db, resource_id)
        db.execute("UPDATE resources SET is_active = ? WHERE id = ?", (0 if resource.is_active else 1, resource_id))
        db.commit()
        return ResourceService.get(db, resource_id)

    @staticmethod
    def availability(db, resource_id, day: str) -> list[Booking]:
        rows = db.execute(
            "SELECT * FROM bookings WHERE resource_id = ? AND booking_date = ?"
            " AND status IN ('pending', 'confirmed') ORDER BY start_time", (resource_id, day))
        return [Booking.from_row(r) for r in rows]

    @staticmethod
    def utilization(db, start_day: date, days: int = 7) -> list[dict]:
        end_day = start_day + timedelta(days=days - 1)
        rows = db.execute(
            "SELECT * FROM resources ORDER BY name").fetchall()
        result = []
        for row in rows:
            bookings = db.execute(
                "SELECT start_time, end_time FROM bookings WHERE resource_id = ?"
                " AND status IN ('pending', 'confirmed') AND booking_date BETWEEN ? AND ?",
                (row["id"], start_day.isoformat(), end_day.isoformat())).fetchall()
            minutes = sum(to_minutes(b["end_time"]) - to_minutes(b["start_time"]) for b in bookings)
            result.append({
                "resource": Resource.from_row(row),
                "bookings": len(bookings),
                "hours": round(minutes / 60, 1),
                "percent": round(100 * minutes / (days * DAY_MINUTES), 1),
            })
        result.sort(key=lambda item: (-item["hours"], item["resource"].name))
        return result

    @staticmethod
    def dashboard_stats(db, today: date) -> dict:
        one = lambda sql, *p: db.execute(sql, p).fetchone()[0]  # noqa: E731
        return {
            "active_resources": one("SELECT COUNT(*) FROM resources WHERE is_active = 1"),
            "inactive_resources": one("SELECT COUNT(*) FROM resources WHERE is_active = 0"),
            "upcoming_bookings": one(
                "SELECT COUNT(*) FROM bookings WHERE status IN ('pending', 'confirmed') AND booking_date >= ?",
                today.isoformat()),
            "pending_approvals": one("SELECT COUNT(*) FROM bookings WHERE status = 'pending'"),
            "students": UserService.count_students(db),
        }


BOOKING_SELECT = (
    "SELECT b.*, r.name AS resource_name, r.kind AS resource_kind,"
    " u.name AS user_name, u.email AS user_email"
    " FROM bookings b JOIN resources r ON r.id = b.resource_id JOIN users u ON u.id = b.user_id"
)


class BookingService:
    @staticmethod
    def parse_slot(date_str, start, end, today: date | None = None, now: str | None = None):
        today = today or date.today()
        try:
            day = date.fromisoformat((date_str or "").strip())
        except ValueError:
            raise ValidationError("Enter a valid date (YYYY-MM-DD).")
        start = (start or "").strip()
        end = (end or "").strip()
        if not TIME_RE.match(start) or not TIME_RE.match(end):
            raise ValidationError("Enter start and end times as HH:MM.")
        if start >= end:
            raise ValidationError("End time must be after start time.")
        if start < OPEN_TIME or end > CLOSE_TIME:
            raise ValidationError(f"Bookings must be between {OPEN_TIME} and {CLOSE_TIME}.")
        minutes = to_minutes(end) - to_minutes(start)
        if minutes < MIN_BOOKING_MINUTES:
            raise ValidationError(f"A booking must be at least {MIN_BOOKING_MINUTES} minutes long.")
        if minutes > MAX_BOOKING_MINUTES:
            raise ValidationError(f"A booking can be at most {MAX_BOOKING_MINUTES // 60} hours long.")
        if day < today:
            raise ValidationError("You cannot book a date in the past.")
        if day > today + timedelta(days=MAX_DAYS_AHEAD):
            raise ValidationError(f"Bookings can be made at most {MAX_DAYS_AHEAD} days ahead.")
        if day == today:
            now = now or datetime.now().strftime("%H:%M")
            if start <= now:
                raise ValidationError("That start time has already passed today.")
        return day.isoformat(), start, end

    @staticmethod
    def has_conflict(db, resource_id, day, start, end, exclude_id=None) -> bool:
        sql = ("SELECT 1 FROM bookings WHERE resource_id = ? AND booking_date = ?"
               " AND status IN ('pending', 'confirmed') AND start_time < ? AND end_time > ?")
        params = [resource_id, day, end, start]
        if exclude_id is not None:
            sql += " AND id != ?"
            params.append(exclude_id)
        return db.execute(sql + " LIMIT 1", params).fetchone() is not None

    @staticmethod
    def create(db, user: User, resource_id, date_str, start, end, purpose="") -> Booking:
        resource = ResourceService.get(db, resource_id)
        if not resource.is_active:
            raise ValidationError("This resource is not currently available for booking.")
        day, start, end = BookingService.parse_slot(date_str, start, end)
        purpose = (purpose or "").strip()
        if len(purpose) > 200:
            raise ValidationError("Purpose must be 200 characters or fewer.")
        status = "pending" if resource.requires_approval else "confirmed"
        try:
            # BEGIN IMMEDIATE takes the write lock first, so two requests cannot
            # both pass the conflict check and then insert overlapping bookings.
            db.execute("BEGIN IMMEDIATE")
            if not user.is_admin:
                active = db.execute(
                    "SELECT COUNT(*) FROM bookings WHERE user_id = ? AND status IN ('pending', 'confirmed')"
                    " AND booking_date >= ?", (user.id, date.today().isoformat())).fetchone()[0]
                if active >= MAX_ACTIVE_BOOKINGS:
                    raise ValidationError(
                        f"You already have {MAX_ACTIVE_BOOKINGS} upcoming bookings. Cancel one before booking again.")
            if BookingService.has_conflict(db, resource.id, day, start, end):
                raise ConflictError("That time overlaps an existing booking for this resource. Please choose another slot.")
            cur = db.execute(
                "INSERT INTO bookings (user_id, resource_id, booking_date, start_time, end_time, purpose, status)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)", (user.id, resource.id, day, start, end, purpose, status))
            db.commit()
        except Exception:
            db.rollback()
            raise
        return BookingService.get(db, cur.lastrowid)

    @staticmethod
    def get(db, booking_id) -> Booking:
        row = db.execute(BOOKING_SELECT + " WHERE b.id = ?", (booking_id,)).fetchone()
        if row is None:
            raise NotFound("Booking not found.")
        return Booking.from_row(row)

    @staticmethod
    def cancel(db, user: User, booking_id) -> Booking:
        booking = BookingService.get(db, booking_id)
        if not user.is_admin and booking.user_id != user.id:
            raise PermissionDenied("You can only cancel your own bookings.")
        if booking.status == "cancelled":
            raise ValidationError("This booking is already cancelled.")
        if not user.is_admin and booking.booking_date < date.today().isoformat():
            raise ValidationError("Past bookings cannot be cancelled.")
        db.execute("UPDATE bookings SET status = 'cancelled' WHERE id = ?", (booking_id,))
        db.commit()
        return BookingService.get(db, booking_id)

    @staticmethod
    def approve(db, booking_id) -> Booking:
        booking = BookingService.get(db, booking_id)
        if booking.status != "pending":
            raise ValidationError("Only pending requests can be approved.")
        db.execute("UPDATE bookings SET status = 'confirmed' WHERE id = ?", (booking_id,))
        db.commit()
        return BookingService.get(db, booking_id)

    @staticmethod
    def for_user(db, user_id) -> list[Booking]:
        rows = db.execute(BOOKING_SELECT + " WHERE b.user_id = ? ORDER BY b.booking_date, b.start_time", (user_id,))
        return [Booking.from_row(r) for r in rows]

    @staticmethod
    def list_all(db, status=None) -> list[Booking]:
        sql = BOOKING_SELECT
        params: list = []
        if status in ("pending", "confirmed", "cancelled"):
            sql += " WHERE b.status = ?"
            params.append(status)
        sql += " ORDER BY b.booking_date DESC, b.start_time"
        return [Booking.from_row(r) for r in db.execute(sql, params)]
