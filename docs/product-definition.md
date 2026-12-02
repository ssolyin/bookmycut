# BookMyCut — Product Definition

**Course:** SDT 316 — DevOps. The app was written new for this course.

## What it does, and for whom

BookMyCut shows **every free barber slot in a Ukrainian city on one page**, whichever
booking platform each barbershop uses (Altegio, Booksy, Easyweek). Today a customer who
wants "a haircut in Kyiv tonight after 18:00" has to check each shop's site separately.
BookMyCut asks each shop's platform for its free times, merges them earliest first, and
books the chosen slot **back into the shop's own platform**, which stays the source of truth.

| User | What they do |
|---|---|
| **Customer** | Picks city, day and time; sees free slots from every shop; books in one click. |
| **Barbershop** | Connects its existing platform once; gets bookings there as usual. Pays a commission per booking we bring. |
| **Operator** | Watches bookings and integrations; handles cancellations. |

## Core entities

**Booking platform** (Altegio, Booksy, Easyweek) · **Barbershop** (city, address, price,
hours, platform) · **Barber** · **Slot** (30 min with one barber, free or busy) ·
**Booking** (a slot booked through BookMyCut plus the platform's reference). Only
**Booking** is a database table; everything else comes from the platforms.

Real platform access needs partner agreements, so the platforms are **mock adapters over
six fictional shops**. They are deterministic, so every replica sees the same schedule.

## What breaks if it is down for an hour

- **Revenue stops.** Every booking we would have brought is a lost commission, and
  Friday evening is the busiest hour of the week.
- **Customers go back** to the individual platforms, and an aggregator only has value
  if it is the first place people check.
- **Shops disconnect.** They joined because we promised extra customers.
- **Stale data is worse than none.** Showing slots that are already gone sends customers
  to a full chair. A pod that cannot reach its database must stop serving.

The shops' own platforms keep working during our outage, so this is lost business for
BookMyCut rather than a full stop for the shops. That is the case for several replicas
across nodes, health checks that take broken pods out of traffic, and a pipeline that
stops a broken build before it ships.

## Operations implemented

| Operation | Endpoint |
|---|---|
| Search free slots across all shops in a city | `GET /api/search?city=&date=&after=` |
| Book a slot (forwarded to the platform; 409 if taken) | `POST /api/bookings` |
| Cancel a booking | `DELETE /api/bookings/{id}` |
