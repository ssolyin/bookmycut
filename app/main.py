"""BookMyCut API: free slots, book, cancel — plus health endpoints and the booking page."""

import logging
import socket
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import Database

settings = get_settings()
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
    log.info("started shop=%r barbers=%s", settings.shop_name, ",".join(settings.barbers))
    yield
    db.close()


app = FastAPI(title="BookMyCut", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def add_pod_header(request: Request, call_next):
    # Lets the failover demo show which replica answered each request.
    response = await call_next(request)
    response.headers["X-Served-By"] = POD_NAME
    return response


def _db(request: Request) -> Database:
    return request.app.state.db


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
        _db(request).ping()
    except Exception as exc:
        log.warning("not ready: %s", exc)
        return JSONResponse({"status": "unavailable", "pod": POD_NAME}, status_code=503)
    return {"status": "ready", "pod": POD_NAME}


# ---------------------------------------------------------------- booking


class AppointmentIn(BaseModel):
    barber: str
    starts_at: datetime
    customer_name: str = Field(min_length=1, max_length=80)
    customer_phone: str = Field(pattern=r"^\+?[0-9 ()-]{6,20}$")


class AppointmentOut(BaseModel):
    id: int
    barber: str
    starts_at: datetime
    customer_name: str
    customer_phone: str


def _slot_times(day: date) -> list[datetime]:
    start = datetime.combine(day, time(settings.open_hour))
    end = datetime.combine(day, time(settings.close_hour))
    step = timedelta(minutes=settings.slot_minutes)
    slots = []
    while start + step <= end:
        slots.append(start)
        start += step
    return slots


def _check_barber(barber: str) -> None:
    if barber not in settings.barbers:
        raise HTTPException(404, f"unknown barber {barber!r}")


@app.get("/api/config")
def shop_config():
    return {
        "shop_name": settings.shop_name,
        "barbers": list(settings.barbers),
        "open_hour": settings.open_hour,
        "close_hour": settings.close_hour,
        "slot_minutes": settings.slot_minutes,
    }


@app.get("/api/slots")
def free_slots(request: Request, barber: str, day: date = Query(alias="date")):
    _check_barber(barber)
    db = _db(request)
    db.ensure_schema()
    with db.pool.connection() as conn:
        rows = conn.execute(
            "SELECT starts_at FROM appointments WHERE barber = %s AND starts_at::date = %s",
            (barber, day),
        ).fetchall()
    booked = {r[0] for r in rows}
    now = datetime.now()
    return {
        "barber": barber,
        "date": day.isoformat(),
        "slots": [
            {"start": s.strftime("%H:%M"), "available": s not in booked and s > now}
            for s in _slot_times(day)
        ],
    }


@app.get("/api/appointments", response_model=list[AppointmentOut])
def list_appointments(request: Request, day: date = Query(alias="date"), barber: str | None = None):
    db = _db(request)
    db.ensure_schema()
    sql = (
        "SELECT id, barber, starts_at, customer_name, customer_phone FROM appointments "
        "WHERE starts_at::date = %s"
    )
    params: list = [day]
    if barber:
        sql += " AND barber = %s"
        params.append(barber)
    sql += " ORDER BY starts_at, barber"
    with db.pool.connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [
        AppointmentOut(
            id=r[0], barber=r[1], starts_at=r[2], customer_name=r[3], customer_phone=r[4]
        )
        for r in rows
    ]


@app.post("/api/appointments", response_model=AppointmentOut, status_code=201)
def book(request: Request, body: AppointmentIn):
    _check_barber(body.barber)
    starts_at = body.starts_at.replace(tzinfo=None, second=0, microsecond=0)
    if starts_at not in _slot_times(starts_at.date()):
        raise HTTPException(422, "start time is not a slot within opening hours")
    if starts_at <= datetime.now():
        raise HTTPException(422, "cannot book a slot in the past")

    db = _db(request)
    db.ensure_schema()
    try:
        with db.pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO appointments (barber, starts_at, customer_name, customer_phone) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (body.barber, starts_at, body.customer_name, body.customer_phone),
            ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "this slot is already booked") from None

    log.info("booked id=%s barber=%s at=%s", row[0], body.barber, starts_at.isoformat())
    return AppointmentOut(
        id=row[0],
        barber=body.barber,
        starts_at=starts_at,
        customer_name=body.customer_name,
        customer_phone=body.customer_phone,
    )


@app.delete("/api/appointments/{appointment_id}", status_code=204)
def cancel(request: Request, appointment_id: int):
    db = _db(request)
    db.ensure_schema()
    with db.pool.connection() as conn:
        deleted = conn.execute("DELETE FROM appointments WHERE id = %s", (appointment_id,)).rowcount
    if not deleted:
        raise HTTPException(404, "appointment not found")
    log.info("cancelled id=%s", appointment_id)
    return Response(status_code=204)


# ---------------------------------------------------------------- page


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")
