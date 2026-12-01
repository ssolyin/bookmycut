# BookMyCut — Product Definition

## What it is

BookMyCut is an online booking page for small, independent barbershops (1–5 chairs).
A customer opens the shop's link, picks a barber and a day, sees the free 30-minute
slots and books one. The barber sees the day's appointments on the same page and
customers can cancel their own booking.

The business model is a flat subscription paid by the shop (≈ €15 per month per
shop). Customers never pay BookMyCut.

## Users

| User | What they do |
|---|---|
| **Customer** | Finds a free slot with their preferred barber, books it, cancels if plans change. |
| **Barber** | Checks the day's list between cuts; relies on it instead of a paper book. |
| **Shop owner** | Pays the subscription; cares that the chairs are full and no-shows are low. |

## Core entities

| Entity | Meaning | In the MVP |
|---|---|---|
| **Barbershop** | The tenant that pays for the service | Single shop, configured via ConfigMap |
| **Barber** | A person with a chair and working hours | List in configuration (`BARBERS`) |
| **Service** | Haircut, beard trim… with a duration | One service: 30-minute slot |
| **Customer** | Name + phone of the person booking | Stored on the appointment |
| **Appointment** | Barber + start time + customer | **The one database table** |

## What breaks if BookMyCut is down for one hour

A barbershop's income is the number of chairs that are occupied. A one-hour outage,
especially on a Friday evening or Saturday morning when most bookings happen:

- **Lost bookings → empty chairs.** Customers who cannot book go to the next shop on
  Google Maps. A 3-chair shop doing 2 cuts/hour/chair at €20 loses up to **€120 in
  that hour**, plus the customers who never come back.
- **Phones ring during cuts.** Customers call instead, so barbers stop cutting to
  answer, which slows down every appointment that *did* happen.
- **Double-booking risk.** Barbers fall back to paper or memory, and when the service
  comes back two people turn up for the same slot.
- **Trust in the product.** The shop pays a subscription precisely so this does not
  happen; one bad Saturday is a reason to cancel the subscription.

This is the argument for everything in the infrastructure: several replicas spread
across nodes, health checks that take broken pods out of rotation, an automated
pipeline so a bad build never reaches the shop, and a runbook for when it still fails.

## Operations implemented

| # | Operation | Endpoint |
|---|---|---|
| 1 | See free slots for a barber on a date | `GET /api/slots?barber=&date=` |
| 2 | Book an appointment (rejects double-booking with 409) | `POST /api/appointments` |
| 3 | Cancel an appointment | `DELETE /api/appointments/{id}` |

Supporting endpoints: `GET /api/appointments?date=` (barber's day view), `GET /healthz`
(liveness), `GET /readyz` (readiness, checks the database), `GET /` (booking page).

## Origin of the code

The application was written new for this course (SDT 316). All DevOps work
(Dockerfile, pipeline, Terraform, Kubernetes manifests) was also done in this course.
