from datetime import date, timedelta

NEXT_WEEK = (date.today() + timedelta(days=7)).isoformat()


def booking(**overrides):
    body = {
        "barber": "Alex",
        "starts_at": f"{NEXT_WEEK}T10:00:00",
        "customer_name": "Jordan",
        "customer_phone": "+380 50 123 4567",
    }
    body.update(overrides)
    return body


def test_liveness_does_not_need_the_database(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert "X-Served-By" in r.headers


def test_readiness_checks_the_database(client):
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json()["status"] == "ready"


def test_all_slots_free_on_an_empty_day(client):
    r = client.get("/api/slots", params={"barber": "Alex", "date": NEXT_WEEK})
    assert r.status_code == 200
    slots = r.json()["slots"]
    assert len(slots) == 18  # 09:00–18:00 in 30-minute slots
    assert all(s["available"] for s in slots)


def test_booking_takes_the_slot(client):
    r = client.post("/api/appointments", json=booking())
    assert r.status_code == 201
    assert r.json()["id"] == 1

    slots = client.get("/api/slots", params={"barber": "Alex", "date": NEXT_WEEK}).json()["slots"]
    ten = next(s for s in slots if s["start"] == "10:00")
    assert ten["available"] is False


def test_double_booking_is_rejected(client):
    assert client.post("/api/appointments", json=booking()).status_code == 201
    r = client.post("/api/appointments", json=booking(customer_name="Someone else"))
    assert r.status_code == 409


def test_same_time_with_another_barber_is_fine(client):
    assert client.post("/api/appointments", json=booking()).status_code == 201
    assert client.post("/api/appointments", json=booking(barber="Sam")).status_code == 201


def test_cannot_book_outside_opening_hours(client):
    r = client.post("/api/appointments", json=booking(starts_at=f"{NEXT_WEEK}T20:00:00"))
    assert r.status_code == 422


def test_cannot_book_in_the_past(client):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    r = client.post("/api/appointments", json=booking(starts_at=f"{yesterday}T10:00:00"))
    assert r.status_code == 422


def test_unknown_barber_is_404(client):
    assert client.post("/api/appointments", json=booking(barber="Nobody")).status_code == 404


def test_cancel_frees_the_slot(client):
    appt_id = client.post("/api/appointments", json=booking()).json()["id"]
    assert client.delete(f"/api/appointments/{appt_id}").status_code == 204
    assert client.delete(f"/api/appointments/{appt_id}").status_code == 404
    assert client.post("/api/appointments", json=booking()).status_code == 201


def test_day_view_lists_bookings(client):
    client.post("/api/appointments", json=booking())
    client.post("/api/appointments", json=booking(barber="Sam", starts_at=f"{NEXT_WEEK}T09:00:00"))
    rows = client.get("/api/appointments", params={"date": NEXT_WEEK}).json()
    assert [a["barber"] for a in rows] == ["Sam", "Alex"]


def test_booking_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "BookMyCut" in r.text
