# BookMyCut — Product Definition

## What it is

BookMyCut puts **every free barber slot in a Ukrainian city on one page**, whichever
booking system each barbershop uses.

Ukrainian barbershops already take online bookings through platforms such as
**Altegio, Booksy or Easyweek**, each on its own website or app. A customer who just
wants "a haircut in Kyiv tonight after 18:00" has to open five sites. BookMyCut asks
each shop's platform for its free times, merges them, sorts them by time and price,
and books the chosen slot **back into the shop's own platform**. The shop keeps
working in the tool it already knows; BookMyCut is an extra sales channel.

**Business model:** a commission per booking made through BookMyCut (for example
40 ₴ per booking), paid by the shop. Shops pay nothing unless we bring them a customer.

## Users

| User | What they do |
|---|---|
| **Customer** | Picks a city, a day and a time; sees free slots from every shop; books in one click. |
| **Barbershop** | Connects its existing Altegio/Booksy/Easyweek account once; receives bookings in that system as usual. |
| **BookMyCut operator** | Watches bookings and integrations; handles cancellations and disputes. |

## Core entities

| Entity | Meaning | In the MVP |
|---|---|---|
| **Booking platform** (provider) | Altegio, Booksy, Easyweek: the shop's system of record | Mock adapters (`app/providers.py`) |
| **Barbershop** | A shop on one platform, in one city, with prices and hours | 6 fictional shops in 5 cities |
| **Barber** | A person whose calendar lives in the shop's platform | Part of the shop record |
| **Slot** | A 30-minute time with one barber; free or busy | Computed: platform busy times + our bookings |
| **Booking** | A slot booked through BookMyCut, with the platform's reference | **The one database table** (`bookings`) |

**Mock data, and why.** Real integrations need a partner token from each platform and
each shop's consent. That is a business-development step, not something to fake. The
adapters return a deterministic "busy" schedule per shop, barber and slot (so the data
is the same on every replica and after restarts), and "forward" a booking by returning
a platform reference. Replacing a mock with a real adapter means implementing the same
two methods (`busy_slots`, `forward_booking`) against the platform's API.

## What breaks if BookMyCut is down for one hour

- **Revenue stops.** Every booking that would have gone through BookMyCut in that hour
  is a lost commission, and on a Friday evening that is the busiest hour of the week.
- **Customers go back to the platforms** they used before, and many never return:
  an aggregator's only value is being the first place people check.
- **Shops lose trust.** They connected their calendars because we promised extra
  customers. Empty chairs during an outage are a reason to disconnect.
- **Stale data is worse than no data.** If the platform sync works but our database is
  unhealthy, we could show slots that are already gone. That is why a pod that cannot
  reach the database is taken out of traffic (readiness) rather than left answering.

The shops' own platforms keep working when we are down, so this is lost business for
BookMyCut, not a total outage for the shops. That difference is exactly why the
infrastructure focuses on keeping *our* service available: several replicas on several
nodes, health checks, and a pipeline that stops a broken build before it ships.

## Operations implemented

| # | Operation | Endpoint |
|---|---|---|
| 1 | Search free slots across all shops in a city, earliest first | `GET /api/search?city=&date=&after=` |
| 2 | Book a slot (forwarded to the shop's platform; 409 if taken) | `POST /api/bookings` |
| 3 | Cancel a booking | `DELETE /api/bookings/{id}` |

Supporting: `GET /api/cities`, `GET /api/shops`, `GET /api/slots` (one barber's day),
`GET /api/bookings?date=` (operator view), `GET /healthz`, `GET /readyz`, `GET /` (page).

## Roadmap (not built)

1. Real Altegio adapter via its partner API, then Booksy and Easyweek.
2. A sync worker that caches platform availability every few minutes, instead of
   asking per request.
3. Booking confirmations and reminders through Viber or Telegram.
4. A data-processing agreement with each shop (customer names and phones are personal
   data under Ukrainian law).

## Origin of the code

The application was written new for this course (SDT 316). All DevOps work
(Dockerfile, pipeline, Terraform, Kubernetes manifests) was also done in this course.
