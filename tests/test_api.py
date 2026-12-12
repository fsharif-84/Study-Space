from conftest import EQUIPMENT_ID, INACTIVE_ID, ROOM_ID, TOMORROW, book


def post(client, **payload):
    body = {"resource_id": ROOM_ID, "date": TOMORROW, "start_time": "10:00", "end_time": "11:00"}
    body.update(payload)
    return client.post("/api/bookings", json=body)


def test_api_requires_login(client):
    for path in ("/api/resources", "/api/resources/1", "/api/bookings"):
        r = client.get(path)
        assert r.status_code == 401 and r.is_json
    assert client.post("/api/bookings", json={}).status_code == 401


def test_list_resources(student):
    data = student.get("/api/resources").get_json()
    names = [r["name"] for r in data["resources"]]
    assert data["count"] == 2 and "Quiet Pod" not in names


def test_filter_resources(student):
    data = student.get("/api/resources?kind=equipment").get_json()
    assert [r["name"] for r in data["resources"]] == ["Portable Projector"]
    assert data["resources"][0]["requires_approval"] is True


def test_admin_can_list_inactive(admin):
    assert admin.get("/api/resources?include_inactive=1").get_json()["count"] == 3


def test_resource_availability(student):
    book(student, start="14:00", end="15:00")
    data = student.get(f"/api/resources/{ROOM_ID}?date={TOMORROW}").get_json()
    assert data["date"] == TOMORROW
    assert data["booked_slots"] == [{"start_time": "14:00", "end_time": "15:00", "status": "confirmed"}]


def test_missing_resource_returns_json_404(student):
    r = student.get("/api/resources/999")
    assert r.status_code == 404 and r.is_json and "error" in r.get_json()
    assert student.get(f"/api/resources/{INACTIVE_ID}").status_code == 404


def test_create_booking_via_api(student):
    r = post(student, purpose="API test")
    assert r.status_code == 201
    assert r.get_json()["booking"]["status"] == "confirmed"


def test_api_conflict_returns_409(student, other_student):
    assert post(student).status_code == 201
    r = post(other_student, start_time="10:30", end_time="11:30")
    assert r.status_code == 409 and "overlaps" in r.get_json()["error"]


def test_api_validation_errors(student):
    assert post(student, resource_id="abc").status_code == 400
    assert post(student, end_time="09:00").status_code == 400
    assert post(student, resource_id=999).status_code == 404
    assert post(student, resource_id=INACTIVE_ID).status_code == 400
    r = student.post("/api/bookings", data="resource_id=1")
    assert r.status_code == 415


def test_students_only_see_their_own_bookings(student, other_student, admin):
    post(student)
    post(other_student, resource_id=EQUIPMENT_ID)
    assert student.get("/api/bookings").get_json()["count"] == 1
    assert other_student.get("/api/bookings").get_json()["count"] == 1
    assert admin.get("/api/bookings").get_json()["count"] == 2
    assert admin.get("/api/bookings?status=pending").get_json()["count"] == 1
