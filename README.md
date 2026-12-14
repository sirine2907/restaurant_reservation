# Restaurant Reservations for Odoo

[![tests](https://github.com/sirine2907/restaurant_reservation/actions/workflows/tests.yml/badge.svg)](https://github.com/sirine2907/restaurant_reservation/actions/workflows/tests.yml)
![Odoo 17.0](https://img.shields.io/badge/Odoo-17.0-714B67)
![License: LGPL-3](https://img.shields.io/badge/License-LGPL--3-blue)

Odoo 17 application to manage **restaurant table reservations**: tables and areas, a booking workflow,
**no double booking**, automatic table assignment, confirmation e-mail and PDF, no-show detection and
reporting. Fully translated into French.

![Calendar](docs/screenshots/calendar.png)

| Reservations by status | Tables (free / occupied) |
|---|---|
| ![Kanban](docs/screenshots/kanban.png) | ![Tables](docs/screenshots/tables.png) |
| **Reservation form with workflow and chatter** | **List view** |
| ![Form](docs/screenshots/form.png) | ![List](docs/screenshots/list.png) |

## Features

- **Tables** by area (inside, terrace, private room) with capacity and a live *occupied now* indicator.
- **Reservation workflow**: Draft → Confirmed → Seated → Done, plus Cancelled and No-show.
- **Business rules**
  - a table cannot be booked twice on overlapping time slots (draft, confirmed and seated bookings block the slot)
  - the party must fit the table capacity
  - at least one guest, positive duration (SQL constraints)
- **Automatic table assignment** on confirmation: the *smallest* free table that fits the party.
- **Confirmation e-mail** (mail template, sent in the customer's language) and **printable confirmation**
  (QWeb PDF report).
- **Cancellation wizard** with a reason, written to the chatter.
- **Scheduled action** that marks confirmed reservations as *No-show* 30 minutes after the arrival time.
- **Views**: calendar (coloured by table), kanban by status, list with multi-edit, pivot and graph analysis.
- **Security**: *User* and *Manager* groups, multi-company record rules.
- **Translations**: French (`i18n/fr.po`).
- **Demo data**: tables, customers and a week of reservations.

## Data model

```mermaid
erDiagram
    RESTAURANT_TABLE ||--o{ RESTAURANT_RESERVATION : "is booked by"
    RES_PARTNER ||--o{ RESTAURANT_RESERVATION : "books"
    RES_USERS ||--o{ RESTAURANT_RESERVATION : "is responsible for"
    RESTAURANT_TABLE {
        char name
        int capacity
        selection area
        bool is_occupied "computed, searchable"
    }
    RESTAURANT_RESERVATION {
        char name "RES/2026/0001"
        datetime date_start
        float duration
        datetime date_end "computed, stored"
        int guest_count
        selection state
        text cancel_reason
    }
```

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Confirmed: Confirm (assigns a table if needed, sends e-mail)
    Confirmed --> Seated: Guests arrived
    Seated --> Done: Close
    Draft --> Cancelled: Cancel wizard
    Confirmed --> Cancelled: Cancel wizard
    Confirmed --> NoShow: cron, 30 min late
    Cancelled --> Draft: Reset (availability checked again)
    NoShow --> Draft: Reset
```

## Technical highlights

- `@api.constrains` overlap check using a single domain (`date_start < other.end AND date_end > other.start`),
  reused by the table-assignment algorithm (`_overlap_domain`).
- Stored computed `date_end`, non-stored computed + **custom `search` method** for `is_occupied`,
  `_read_group` for counters (no N+1 queries).
- `group_expand` to always show the workflow columns in kanban.
- `ir.sequence`, `mail.template` with QWeb, `ir.actions.report`, `ir.cron`, transient wizard.
- `mail.thread` / `mail.activity.mixin` with field tracking.

## Installation

```bash
git clone https://github.com/sirine2907/restaurant_reservation.git
cd restaurant_reservation
docker compose up -d   # Odoo 17 + PostgreSQL on http://localhost:8069
```

Create a database (tick *Demo data* to get sample reservations), then install **Restaurant Reservations** from
Apps (after *Update Apps List* in developer mode).

## Tests

16 tests: reference and end date, SQL constraints, capacity, overlapping and back-to-back bookings, cancellation
freeing the table, reset to draft re-checking availability, smallest-table assignment, no table available, full
workflow and invalid transitions, confirmation e-mail, cancel wizard, no-show cron (with `freezegun`), access
rights, report rendering.

```bash
odoo -d test_db -i restaurant_reservation --test-enable --test-tags /restaurant_reservation --stop-after-init
```

They also run on every push with GitHub Actions.

## Project structure

```
restaurant_reservation/
├── models/            # restaurant.table, restaurant.reservation
├── wizard/            # cancellation wizard
├── views/             # calendar, kanban, list, form, pivot, graph, search, menus
├── report/            # QWeb PDF confirmation
├── data/              # sequence, mail template, cron
├── security/          # groups, record rules, access rights
├── demo/              # tables, customers, reservations
├── i18n/              # French translation
└── tests/
```

## Roadmap

- Online booking form on the Odoo website
- SMS reminder the day before
- Link with Point of Sale floors and tables

## En bref (FR)

Application Odoo 17 de réservation de tables pour restaurants : workflow complet, interdiction des doubles
réservations, attribution automatique de la plus petite table libre, e-mail et PDF de confirmation, détection des
absents, analyses, groupes de sécurité, traduction française et tests automatisés.

---

Author: **Sirine Ayadi** · License: LGPL-3
