"""Booking-platform adapters.

BookMyCut does not own the barbershops' calendars. Each shop already uses a booking
platform (Altegio, Booksy, Easyweek...). The shop's platform stays the source of truth:
we read its busy times and forward bookings to it.

Real integrations need a partner token from each platform and the shop's consent, so
the adapters here are MOCKS. They produce a deterministic "busy" schedule per shop,
barber and slot, so the data looks like a real calendar and stays the same across
replicas and restarts. Swapping a mock for a real adapter means implementing the same
two methods against the platform's API.
"""

import hashlib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta


@dataclass(frozen=True)
class Shop:
    id: str
    name: str
    city: str
    address: str
    provider: str
    barbers: tuple[str, ...]
    open_hour: int
    close_hour: int
    price_uah: int
    slot_minutes: int = 30

    def slot_times(self, day: date) -> list[datetime]:
        start = datetime.combine(day, time(self.open_hour))
        end = datetime.combine(day, time(self.close_hour))
        step = timedelta(minutes=self.slot_minutes)
        slots = []
        while start + step <= end:
            slots.append(start)
            start += step
        return slots


# Fictional shops. Names and street numbers are invented for the demo.
CATALOG: tuple[Shop, ...] = (
    Shop(
        "chub-kyiv",
        "Chub Barbershop",
        "Kyiv",
        "Khreshchatyk St 12",
        "altegio",
        ("Andrii", "Taras"),
        10,
        20,
        600,
    ),
    Shop(
        "oak-kyiv",
        "Oak Barbers",
        "Kyiv",
        "Velyka Vasylkivska St 40",
        "easyweek",
        ("Vlad", "Roman"),
        9,
        18,
        700,
    ),
    Shop(
        "fade-lviv", "Fade Studio", "Lviv", "Rynok Sq 5", "booksy", ("Ostap", "Yurii"), 9, 19, 450
    ),
    Shop(
        "blade-kharkiv",
        "Blade & Beard",
        "Kharkiv",
        "Sumska St 30",
        "altegio",
        ("Dmytro", "Ihor", "Oleh"),
        9,
        21,
        500,
    ),
    Shop(
        "sea-odesa", "Sea Cut", "Odesa", "Derybasivska St 8", "easyweek", ("Maksym",), 11, 20, 550
    ),
    Shop(
        "sharp-dnipro",
        "Sharp Dnipro",
        "Dnipro",
        "Yavornytskoho Ave 50",
        "booksy",
        ("Serhii", "Bohdan"),
        10,
        19,
        400,
    ),
)

PROVIDER_LABELS = {"altegio": "Altegio", "booksy": "Booksy", "easyweek": "Easyweek"}


def _digest(*parts: str) -> bytes:
    return hashlib.sha256("|".join(parts).encode()).digest()


class MockProvider:
    """Stands in for one booking platform's API."""

    def __init__(self, name: str, busy_percent: int):
        self.name = name
        self.busy_percent = busy_percent

    def busy_slots(self, shop: Shop, barber: str, day: date) -> set[datetime]:
        """Slots already taken in the shop's own system (walk-ins, phone, their website)."""
        return {
            s
            for s in shop.slot_times(day)
            if _digest(shop.id, barber, s.isoformat())[0] % 100 < self.busy_percent
        }

    def forward_booking(self, shop: Shop, barber: str, starts_at: datetime) -> str:
        """Create the booking in the shop's platform; returns the platform's reference."""
        return f"{self.name}-{_digest(shop.id, barber, starts_at.isoformat()).hex()[:8]}"


class Registry:
    def __init__(self, enabled: tuple[str, ...], busy_percent: int):
        self.providers = {p: MockProvider(p, busy_percent) for p in enabled}
        self.shops = {s.id: s for s in CATALOG if s.provider in self.providers}

    def provider_for(self, shop: Shop) -> MockProvider:
        return self.providers[shop.provider]

    def cities(self) -> list[str]:
        return sorted({s.city for s in self.shops.values()})
