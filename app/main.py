"""BookMyCut API: one place to find and book a free barber slot across Ukrainian
barbershops, whatever booking platform each shop uses."""

import logging
import socket
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import Database
from app.providers import PROVIDER_LABELS, Registry, Shop

settings = get_settings()
registry = Registry(settings.providers, settings.mock_busy_percent)
POD_NAME = socket.gethostname()
STATIC_DIR = Path(__file__).parent / "static"

logging.basicConfig(
    level=settings.log_level.upper(),
    format="%(asctime)s %(levelname)s %(name)s pod=" + POD_NAME + " %(message)s",
)
log = logging.getLogger("bookmycut")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = Database(settings.conninfo)
    db.open()
    app.state.db = db
    try:
        db.ensure_schema()
    except Exception as exc:  # database may not be up yet; /readyz will retry
        log.warning("database not reachable at startup: %s", exc)
    log.info("started providers=%s shops=%d", ",".join(settings.providers), len(registry.shops))
    yield
    db.close()


app = FastAPI(title="BookMyCut", version="2.0.0", lifespan=lifespan)


@app.middleware("http")
async def add_pod_header(request: Request, call_next):
    # Lets the failover demo show which replica answered each request.
    response = await call_next(request)
    response.headers["X-Served-By"] = POD_NAME
    return response


def _db(request: Request) -> Database:
    db = request.app.state.db
    db.ensure_schema()
    return db


# ---------------------------------------------------------------- health


@app.get("/healthz")
def healthz():
    """Liveness: the process is up and serving HTTP. Deliberately does not touch
    the database, so a database outage does not make Kubernetes restart every pod."""
    return {"status": "ok", "pod": POD_NAME}


@app.get("/readyz")
def readyz(request: Request):
    """Readiness: only receive traffic when the database answers."""
    try:
        request.app.state.db.ping()
    except Exception as exc:
        log.warning("not ready: %s", exc)
        return JSONResponse({"status": "unavailable", "pod": POD_NAME}, status_code=503)
    return {"status": "ready", "pod": POD_NAME}


# ---------------------------------------------------------------- helpers


def _shop(shop_id: str) -> Shop:
    shop = registry.shops.get(shop_id)
    if not shop:
        raise HTTPException(404, f"unknown shop {shop_id!r}")
    return shop


def _our_bookings(db: Database, day: date, shop_ids: list[str]) -> set[tuple[str, str, datetime]]:
    with db.pool.connection() as conn:
        rows = conn.execute(
            "SELECT shop_id, barber, starts_at FROM bookings "
            "WHERE starts_at::date = %s AND shop_id = ANY(%s)",
            (day, shop_ids),
        ).fetchall()
    return {(r[0], r[1], r[2]) for r in rows}


def _free_slots(shop: Shop, barber: str, day: date, ours: set) -> list[tuple[datetime, bool]]:
    """Every slot of the day, marked free unless the shop's platform or BookMyCut has it."""
    busy = registry.provider_for(shop).busy_slots(shop, barber, day)
    now = datetime.now()
    return [
        (s, s > now and s not in busy and (shop.id, barber, s) not in ours)
        for s in shop.slot_times(day)
    ]


def _shop_json(shop: Shop) -> dict:
    return {
        "id": shop.id,
        "name": shop.name,
        "city": shop.city,
        "address": shop.address,
        "provider": PROVIDER_LABELS.get(shop.provider, shop.provider),
        "barbers": list(shop.barbers),
        "hours": f"{shop.open_hour:02d}:00–{shop.close_hour:02d}:00",
        "price_uah": shop.price_uah,
    }


# ---------------------------------------------------------------- catalogue


@app.get("/api/cities")
def cities():
    return registry.cities()


@app.get("/api/shops")
def shops(city: str | None = None):
    return [_shop_json(s) for s in registry.shops.values() if not city or s.city == city]


@app.get("/api/slots")
def shop_slots(request: Request, shop: str, barber: str, day: date = Query(alias="date")):
    """One barber's day at one shop."""
    s = _shop(shop)
    if barber not in s.barbers:
        raise HTTPException(404, f"unknown barber {barber!r} at {shop}")
    ours = _our_bookings(_db(request), day, [s.id])
    return {
        "shop": s.id,
        "barber": barber,
        "date": day.isoformat(),
        "slots": [
            {"start": t.strftime("%H:%M"), "available": free}
            for t, free in _free_slots(s, barber, day, ours)
        ],
    }


@app.get("/api/search")
def search(
    request: Request,
    city: str,
    day: date = Query(alias="date"),
    after: str = "00:00",
):
    """The aggregator itself: free slots in every shop of a city, earliest first."""
    shops_in_city = [s for s in registry.shops.values() if s.city == city]
    if not shops_in_city:
        raise HTTPException(404, f"no shops in {city!r}")
    try:
        after_t = datetime.strptime(after, "%H:%M").time()
    except ValueError:
        raise HTTPException(422, "after must be HH:MM") from None

    ours = _our_bookings(_db(request), day, [s.id for s in shops_in_city])
    results = []
    for shop in shops_in_city:
        for barber in shop.barbers:
            for t, free in _free_slots(shop, barber, day, ours):
                if free and t.time() >= after_t:
                    results.append(
                        {
                            "starts_at": t.isoformat(),
                            "time": t.strftime("%H:%M"),
                            "shop": _shop_json(shop),
                            "barber": barber,
                        }
                    )
    results.sort(key=lambda r: (r["starts_at"], r["shop"]["price_uah"]))
    return {"city": city, "date": day.isoformat(), "results": results[: settings.search_limit]}


# ---------------------------------------------------------------- booking


class BookingIn(BaseModel):
    shop_id: str
    barber: str
    starts_at: datetime
    customer_name: str = Field(min_length=1, max_length=80)
    customer_phone: str = Field(pattern=r"^\+?[0-9 ()-]{6,20}$")


class BookingOut(BaseModel):
    id: int
    shop_id: str
    shop_name: str
    barber: str
    starts_at: datetime
    customer_name: str
    provider: str
    provider_ref: str


@app.post("/api/bookings", response_model=BookingOut, status_code=201)
def book(request: Request, body: BookingIn):
    shop = _shop(body.shop_id)
    if body.barber not in shop.barbers:
        raise HTTPException(404, f"unknown barber {body.barber!r} at {shop.id}")
    starts_at = body.starts_at.replace(tzinfo=None, second=0, microsecond=0)
    if starts_at not in shop.slot_times(starts_at.date()):
        raise HTTPException(422, "start time is not a slot within the shop's hours")
    if starts_at <= datetime.now():
        raise HTTPException(422, "cannot book a slot in the past")

    provider = registry.provider_for(shop)
    if starts_at in provider.busy_slots(shop, body.barber, starts_at.date()):
        raise HTTPException(409, "this slot was already taken in the shop's own system")

    provider_ref = provider.forward_booking(shop, body.barber, starts_at)
    db = _db(request)
    try:
        with db.pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO bookings (shop_id, barber, starts_at, customer_name, "
                "customer_phone, provider_ref) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    shop.id,
                    body.barber,
                    starts_at,
                    body.customer_name,
                    body.customer_phone,
                    provider_ref,
                ),
            ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "this slot is already booked") from None

    log.info(
        "booked id=%s shop=%s barber=%s at=%s ref=%s",
        row[0],
        shop.id,
        body.barber,
        starts_at.isoformat(),
        provider_ref,
    )
    return BookingOut(
        id=row[0],
        shop_id=shop.id,
        shop_name=shop.name,
        barber=body.barber,
        starts_at=starts_at,
        customer_name=body.customer_name,
        provider=PROVIDER_LABELS.get(shop.provider, shop.provider),
        provider_ref=provider_ref,
    )


@app.get("/api/bookings", response_model=list[BookingOut])
def list_bookings(request: Request, day: date = Query(alias="date")):
    """Bookings made through BookMyCut on a day (operator view)."""
    with _db(request).pool.connection() as conn:
        rows = conn.execute(
            "SELECT id, shop_id, barber, starts_at, customer_name, provider_ref FROM bookings "
            "WHERE starts_at::date = %s ORDER BY starts_at, shop_id",
            (day,),
        ).fetchall()
    out = []
    for r in rows:
        shop = registry.shops.get(r[1])
        out.append(
            BookingOut(
                id=r[0],
                shop_id=r[1],
                shop_name=shop.name if shop else r[1],
                barber=r[2],
                starts_at=r[3],
                customer_name=r[4],
                provider=PROVIDER_LABELS.get(shop.provider, "") if shop else "",
                provider_ref=r[5],
            )
        )
    return out


@app.delete("/api/bookings/{booking_id}", status_code=204)
def cancel(request: Request, booking_id: int):
    with _db(request).pool.connection() as conn:
        deleted = conn.execute("DELETE FROM bookings WHERE id = %s", (booking_id,)).rowcount
    if not deleted:
        raise HTTPException(404, "booking not found")
    log.info("cancelled id=%s", booking_id)
    return Response(status_code=204)


# ---------------------------------------------------------------- page


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")
