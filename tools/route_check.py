import os
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from seed import seed

TOMORROW = (date.today() + timedelta(days=1)).isoformat()
results = []


def check(label, response, expected):
    ok = response.status_code == expected
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {response.status_code} (expected {expected})  {label}")
    return response


def main():
    snap_dir = sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == "--snapshots" else None
    tmp = tempfile.mkdtemp()
    app = create_app({"DATABASE": os.path.join(tmp, "check.db"), "CSRF_ENABLED": False, "SECRET_KEY": "check"})
    seed(app)
    anon, student, other, admin = (app.test_client() for _ in range(4))

    def snap(name, client, path):
        if snap_dir:
            os.makedirs(snap_dir, exist_ok=True)
            html = client.get(path).get_data(as_text=True)
            with open(os.path.join(snap_dir, name + ".html"), "w") as fh:
                fh.write(html)

    check("GET  /login (anonymous)", anon.get("/login"), 200)
    check("GET  /register (anonymous)", anon.get("/register"), 200)
    snap("login", anon, "/login")
    check("GET  /resources (anonymous -> login)", anon.get("/resources"), 302)
    check("GET  /api/resources (anonymous)", anon.get("/api/resources"), 401)
    check("POST /register new student", anon.post("/register", data={
        "name": "Route Check", "email": "route@check.ca", "password": "Check1234", "confirm_password": "Check1234"}), 302)
    check("POST /login wrong password", other.post("/login", data={"email": "alex@studyspace.local", "password": "nope12345"}), 401)
    check("POST /login student", student.post("/login", data={"email": "student@studyspace.local", "password": "Student123!"}), 302)
    check("POST /login second student", other.post("/login", data={"email": "alex@studyspace.local", "password": "Student123!"}), 302)
    check("POST /login admin", admin.post("/login", data={"email": "admin@studyspace.local", "password": "Admin123!"}), 302)

    for path in ["/resources", "/resources?q=library", "/resources?kind=equipment", "/resources/1",
                 f"/resources/1?date={TOMORROW}", "/resources/6", "/my-bookings"]:
        check(f"GET  {path} (student)", student.get(path), 200)
    snap("catalog", student, "/resources")
    snap("resource_detail", student, f"/resources/1?date={TOMORROW}")
    form = {"date": TOMORROW, "start_time": "15:00", "end_time": "16:00", "purpose": "Route check"}
    check("POST /resources/1/book (new slot)", student.post("/resources/1/book", data=form), 302)
    conflict = {**form, "start_time": "15:30", "end_time": "16:30"}
    check("POST /resources/1/book (overlap -> conflict)", other.post("/resources/1/book", data=conflict), 409)
    check("POST /resources/1/book (end before start)", other.post("/resources/1/book", data={**form, "end_time": "14:00"}), 400)
    check("GET  /resources/10 (inactive, student)", student.get("/resources/10"), 404)
    check("POST /bookings/1/cancel (someone else's)", other.post("/bookings/1/cancel"), 403)
    check("POST /bookings/1/cancel (own)", student.post("/bookings/1/cancel"), 302)
    snap("my_bookings", student, "/my-bookings")
    check("GET  /admin (student)", student.get("/admin"), 403)

    for path in ["/admin", "/admin/resources", "/admin/resources/new", "/admin/resources/1/edit",
                 "/admin/bookings", "/admin/bookings?status=pending", "/resources/10"]:
        check(f"GET  {path} (admin)", admin.get(path), 200)
    snap("admin_dashboard", admin, "/admin")
    snap("admin_bookings", admin, "/admin/bookings")
    new = {"name": "Podcast Booth", "kind": "room", "location": "Library basement", "capacity": "2",
           "description": "Two mics", "is_active": "on"}
    check("POST /admin/resources/new", admin.post("/admin/resources/new", data=new), 302)
    check("POST /admin/resources/new (invalid)", admin.post("/admin/resources/new", data={**new, "capacity": "0"}), 400)
    check("POST /admin/resources/2/edit", admin.post("/admin/resources/2/edit", data={**new, "name": "Library Group Room B"}), 302)
    check("POST /admin/resources/10/toggle", admin.post("/admin/resources/10/toggle"), 302)
    check("POST /admin/bookings/4/approve", admin.post("/admin/bookings/4/approve"), 302)
    check("POST /admin/bookings/5/cancel", admin.post("/admin/bookings/5/cancel"), 302)

    check("GET  /api/resources", student.get("/api/resources"), 200)
    check("GET  /api/resources/1", student.get(f"/api/resources/1?date={TOMORROW}"), 200)
    check("GET  /api/bookings (student)", student.get("/api/bookings"), 200)
    check("GET  /api/bookings (admin)", admin.get("/api/bookings"), 200)
    body = {"resource_id": 3, "date": TOMORROW, "start_time": "09:00", "end_time": "10:00"}
    check("POST /api/bookings", student.post("/api/bookings", json=body), 201)
    check("POST /api/bookings (overlap)", other.post("/api/bookings", json=body), 409)
    check("POST /api/bookings (bad input)", other.post("/api/bookings", json={**body, "date": "x"}), 400)
    check("GET  /no-such-page (custom 404)", student.get("/no-such-page"), 404)
    check("POST /logout", student.post("/logout"), 302)

    print(f"\n{sum(results)}/{len(results)} route checks passed; any 500 errors: {'no' if all(results) else 'see FAIL lines'}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
