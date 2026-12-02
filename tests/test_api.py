from datetime import date, timedelta

from app.main import registry

NEXT_WEEK = date.today() + timedelta(days=7)
SHOP = registry.shops["chub-kyiv"]  # Kyiv, Altegio, barbers Andrii and Taras, 10:00–20:00


def free_slot(shop=SHOP, barber="Andrii", day=NEXT_WEEK):
    """A slot the (mock) shop platform reports as free."""
    busy = registry.provider_for(shop).busy_slots(shop, barber, day)
    return next(s for s in shop.slot_times(day) if s not in busy)


def busy_slot(shop=SHOP, barber="Andrii", day=NEXT_WEEK):
    return min(registry.provider_for(shop).busy_slots(shop, barber, day))


def booking(**overrides):
    body = {
        "shop_id": SHOP.id,
        "barber": "Andrii",
        "starts_at": free_slot().isoformat(),
        "customer_name": "Jordan",
        "customer_phone": "+380 50 123 4567",
    }
    body.update(overrides)
    return body


# ---------------------------------------------------------------- health


def test_liveness_does_not_need_the_database(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert "X-Served-By" in r.headers


def test_readiness_checks_the_database(client):
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json()["status"] == "ready"


# ---------------------------------------------------------------- catalogue


def test_shops_from_every_provider_are_listed(client):
    shops = client.get("/api/shops").json()
    assert {s["provider"] for s in shops} == {"Altegio", "Booksy", "Easyweek"}
    assert "Kyiv" in client.get("/api/cities").json()


def test_shops_filter_by_city(client):
    shops = client.get("/api/shops", params={"city": "Kyiv"}).json()
    assert len(shops) == 2
    assert all(s["city"] == "Kyiv" for s in shops)


def test_mock_schedule_is_deterministic_and_partly_busy():
    slots = SHOP.slot_times(NEXT_WEEK)
    busy = registry.provider_for(SHOP).busy_slots(SHOP, "Andrii", NEXT_WEEK)
    assert 0 < len(busy) < len(slots)
    assert busy == registry.provider_for(SHOP).busy_slots(SHOP, "Andrii", NEXT_WEEK)


# ---------------------------------------------------------------- search


def test_search_merges_shops_and_sorts_by_time(client):
    r = client.get("/api/search", params={"city": "Kyiv", "date": NEXT_WEEK.isoformat()})
    assert r.status_code == 200
    results = r.json()["results"]
    assert {x["shop"]["id"] for x in results} == {"chub-kyiv", "oak-kyiv"}
    times = [x["starts_at"] for x in results]
    assert times == sorted(times)


def test_search_hides_slots_busy_in_the_shop_platform(client):
    busy = busy_slot()
    results = client.get(
        "/api/search", params={"city": "Kyiv", "date": NEXT_WEEK.isoformat()}
    ).json()["results"]
    assert not any(
        x["shop"]["id"] == SHOP.id
        and x["barber"] == "Andrii"
        and x["starts_at"] == busy.isoformat()
        for x in results
    )


def test_search_respects_after(client):
    results = client.get(
        "/api/search", params={"city": "Lviv", "date": NEXT_WEEK.isoformat(), "after": "15:00"}
    ).json()["results"]
    assert results and all(x["time"] >= "15:00" for x in results)


def test_search_unknown_city_is_404(client):
    r = client.get("/api/search", params={"city": "Atlantis", "date": NEXT_WEEK.isoformat()})
    assert r.status_code == 404


# ---------------------------------------------------------------- booking


def test_booking_is_forwarded_and_takes_the_slot(client):
    r = client.post("/api/bookings", json=booking())
    assert r.status_code == 201
    body = r.json()
    assert body["provider"] == "Altegio"
    assert body["provider_ref"].startswith("altegio-")

    slots = client.get(
        "/api/slots", params={"shop": SHOP.id, "barber": "Andrii", "date": NEXT_WEEK.isoformat()}
    ).json()["slots"]
    taken = next(s for s in slots if s["start"] == free_slot().strftime("%H:%M"))
    assert taken["available"] is False


def test_double_booking_is_rejected(client):
    assert client.post("/api/bookings", json=booking()).status_code == 201
    r = client.post("/api/bookings", json=booking(customer_name="Someone else"))
    assert r.status_code == 409


def test_slot_busy_in_the_shop_platform_is_rejected(client):
    r = client.post("/api/bookings", json=booking(starts_at=busy_slot().isoformat()))
    assert r.status_code == 409
    assert "shop's own system" in r.json()["detail"]


def test_cannot_book_outside_opening_hours(client):
    late = f"{NEXT_WEEK.isoformat()}T22:00:00"
    assert client.post("/api/bookings", json=booking(starts_at=late)).status_code == 422


def test_cannot_book_in_the_past(client):
    yesterday = date.today() - timedelta(days=1)
    r = client.post("/api/bookings", json=booking(starts_at=f"{yesterday.isoformat()}T12:00:00"))
    assert r.status_code == 422


def test_unknown_shop_or_barber_is_404(client):
    assert client.post("/api/bookings", json=booking(shop_id="nope")).status_code == 404
    assert client.post("/api/bookings", json=booking(barber="Nobody")).status_code == 404


def test_cancel_frees_the_slot(client):
    booking_id = client.post("/api/bookings", json=booking()).json()["id"]
    assert client.delete(f"/api/bookings/{booking_id}").status_code == 204
    assert client.delete(f"/api/bookings/{booking_id}").status_code == 404
    assert client.post("/api/bookings", json=booking()).status_code == 201


def test_operator_view_lists_bookings(client):
    client.post("/api/bookings", json=booking())
    rows = client.get("/api/bookings", params={"date": NEXT_WEEK.isoformat()}).json()
    assert len(rows) == 1 and rows[0]["shop_name"] == "Chub Barbershop"


def test_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "BookMyCut" in r.text
