def test_register_requires_fields(client):
    resp = client.post("/api/register", json={"name": "Test"})
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "Campuri lipsa"


def test_register_invalid_department(client):
    payload = {
        "name": "Tester",
        "email": "tester@example.com",
        "password": "secret",
        "department": "Unknown",
    }
    resp = client.post("/api/register", json=payload)
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "Departament invalid"


def test_leave_invalid_interval(client):
    payload = {
        "user_id": 1,
        "start": "2024-10-02",
        "end": "2024-10-01",
        "type": "normal",
        "reason": "Concediu de odihnă",
    }
    resp = client.post("/api/leave", json=payload)
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "Interval de concediu invalid"


def test_healthz(client):
    resp = client.get("/api/healthz")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ok"
