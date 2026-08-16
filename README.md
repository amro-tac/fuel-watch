# Fuel Watch

Monitors diesel dispensed from fuel pumps against the work the trucks
actually performed, and flags the fills the two don't agree on.

Phase 1 runs on manual entry: a operator logs each fill, a dispatcher
logs each trip. The schema and ingestion layer are built so an automated
pump feed and GPS trips drop in later as configuration, not a rewrite.

<img width="1442" height="902" alt="fuelscreenshot" src="https://github.com/user-attachments/assets/96210925-3682-4430-a7c3-fdf625df6503" />
<img width="1442" height="902" alt="fuel2screenshot" src="https://github.com/user-attachments/assets/f2099539-ea34-4f34-8b80-e07b24e22af6" />
<img width="1442" height="902" alt="fuel3screenshot" src="https://github.com/user-attachments/assets/503101a8-61d6-40a6-8884-1cc193fe22e5" />



```bash
docker compose up --build
```

Frontend on `http://localhost:8080`, API on the `backend` service.
For development, see [Running locally](#running-locally).

---

## How a flag is decided

With a fill-to-full policy, **the litres put into a truck today are the
litres it burned since the last time it was filled.** Divide by the
odometer distance over the same span and you have a consumption figure
for that segment. Three independent checks then run against it:

1. **Against the truck's own history.** Median and MAD, not mean and
   standard deviation — a mean baseline gets dragged upward by the very
   events it should catch, and with 10–30 samples one bad fill hides the
   next one. A truck is only ever compared with itself, so an old truck
   that drinks 38 L/100km is old, not suspicious.
2. **Against the work on record.** Odometer distance minus the summed
   distance of dispatched trips. Kilometres the odometer recorded that no
   trip explains are the phase-1 stand-in for a GPS trace, and the
   strongest signal available without hardware.
3. **Against the yard tank.** Opening dip + deliveries − recorded fills
   should equal the closing dip. Per-truck analysis can only ever audit
   diesel that somebody chose to record as dispensed; this catches loss
   between the supplier's tanker and the nozzle, including by whoever
   operates the pump. It is the one blind spot a driver-focused system
   cannot close on its own.

Plus rules that need no history: a fill larger than the tank, an odometer
that went backwards, a refill minutes after the last one, a reading
outside the physically plausible range.

**Idling is allowed for before anything is flagged.** Checkpoint queues,
loading bays and traffic are ordinary work here, and a truck held three
hours with the engine running burns real diesel that covers no ground.
Log the delay on the trip and the expected figure widens by
`IDLE_LITERS_PER_HOUR`. Without this the drivers flagged hardest would be
exactly the ones who had the worst days — which is how a monitoring tool
loses the yard's cooperation in its first month.

**Not every flag is an accusation.** Consumption creeping upward across
many segments is injectors, tyre pressure or a clogged filter, so it is
raised as a *workshop* job in its own category and never enters the
misuse queue. Bad odometer entries land in a *data* category. The review
screen keeps Fuel, Yard tank, Workshop and Data apart, because one
undifferentiated queue is how the whole thing starts getting ignored.

**A flag is a question for a human, not a verdict.** Each one is resolved
as *explained* or *confirmed loss*; confirming also removes that fill
from the truck's baseline, so a repeated loss can't slowly become the
truck's new normal.

### What the method cannot do

- **Partial fills aren't scored.** The litres-in-equals-litres-burned
  equality only holds between two full tanks. A partial fill is recorded
  and rule-checked but excluded from consumption maths rather than given
  a number known to be wrong.
- **A fill with no odometer reading can't be analysed at all.** It raises
  its own flag saying so.
- **The first ~5 segments per truck are provisional.** Until then the
  truck's nominal figure and a flat percentage threshold stand in, and
  the UI labels it *learning* rather than implying confidence the data
  doesn't support.
- **Manual entry is falsifiable.** Everything here assumes the litres and
  the odometer reading are honestly recorded. Odometer photos and the
  tank reconciliation narrow that gap; the phase-2 hardware closes it.
- **Dipstick tolerance is not loss.** A stick against a curved tank is
  never exact, and diesel expands about 0.08% per °C — a tank read cold
  in the morning and warm in the afternoon legitimately differs by over
  1% across a summer day. Variance inside the tolerance band is reported
  as *within tolerance* and excluded from the loss total rather than
  given a number it hasn't earned.

Expect false positives in the first month while baselines are still
learning. Treat that period as calibration.

---

## Integrity of the record

The whole point is that somebody answers for a number, and that falls
apart if the number can be quietly changed afterwards. A dispatcher who
could edit litres down and watch a flag evaporate would make the entire
system decorative.

- **Fills are never overwritten and never hard-deleted.** Every edit
  appends a revision holding the full state, who wrote it and why — the
  reason is required, not optional. Deletion is a soft flag: the row
  stays on record with who removed it, and the maths simply stops
  counting it. The history is on every row in the fills table.
- **Odometer photos.** The reading stays a typed number, but a photo of
  the dash makes it checkable after the fact — and the fact that the
  photo exists is most of the deterrent. `capture="environment"` opens
  the rear camera directly on a phone.
- **The verdict appears at the pump.** The attendant sees consumption
  against expected, and the reason for any flag, before the truck
  leaves. That is the one moment a mistyped odometer can still be
  corrected, and an over-consumption is a conversation with the driver
  still standing there rather than an argument next week.

---

## Alerts

Optional, and inert until configured: Telegram, a generic JSON webhook (a
WhatsApp Business relay, Slack, n8n — whatever the yard already runs) and
SMTP.

Only investigate-level flags interrupt anyone by default. A channel that
pings for everything gets muted within a week, at which point the urgent
ones are lost too. Everything else waits for the weekly digest — which
also sends on a quiet week, because "nothing to report" is information,
and a channel that only ever speaks up to accuse someone is one people
learn to dread.

---

## Phase 2: closing the trust gap

The sidebar shows a pump lamp: dark while fills are typed by hand, amber
once a controller is logging them. The app never lets you forget which
kind of number you're reading.

### Automated pump feed — implemented

Add the controller under **Pump device**, then feed it by whichever route
your unit supports. Every path lands in one ingestion service, so
idempotency, tag resolution and the audit trail behave identically:

| Path | Setup |
|---|---|
| **Export file (USB / software)** | None. Import the file in the UI. |
| **HTTP webhook** | Set `PUMP_INGEST_SECRET`; any bridge POSTs signed JSON to `/api/v1/pump/ingest`. |
| **Modbus RTU/TCP** | Set `MODBUS_*` including a register map from your manual. |
| **MQTT** | Set `MQTT_HOST` for a DIY controller. |

Three rules the ingestion hangs on:

- **Never lose litres.** A dispense whose tag matches no truck is still
  recorded, and queued under *Unrecognised tags* for someone to assign.
  Discarding it would mean diesel left the tank and the app pretended
  otherwise. Assigning it can teach the tag, so it matches itself next time.
- **Never double-count.** Idempotency is on (device, transaction number),
  not a content hash — two genuine 50 L fills a minute apart are not
  duplicates, but re-importing last week's export is normal operation.
- **The device row outlives the fill.** Transactions are stored verbatim
  and separately from the fills they produce, so a bad tag mapping can be
  corrected from data already on disk instead of re-reading the device.

`preview` parses a file and shows exactly what it would do — detected
column mapping, new vs duplicate vs unknown-tag counts, and the first
rows — **without writing anything**. Piusi's layout varies by model,
firmware and interface language, so the importer sniffs the delimiter
(`;` and decimal commas included) and matches columns against known
aliases in English and Italian. Check the mapping before committing: a
misread column would put invented litres into a record people are
answerable for.

`backend/samples/piusi-export-sample.csv` is written by the seed and
continues from the seeded odometers, so importing it produces eight
device-measured fills and no new flags.

**The odometer gap.** A fuel-management controller measures litres
perfectly and knows nothing about distance, and litres alone can't
produce a consumption figure. Some Piusi models prompt for a km reading
at the keypad — if yours does, map that column and it flows through. If
not, those fills appear under *Waiting on a kilometre reading* until
someone supplies it, at which point detection re-runs for that truck.
The queue exists so the analysis going dark is visible rather than
silent.

**Meter vs recorded.** The device's lifetime counter is the one number
this app cannot edit, so it anchors everything else. Set
`totalizer_offset_liters` once for litres dispensed before you installed
this. A positive gap means diesel passed the nozzle with no transaction
behind it; a negative one usually means a stale meter reading.

The hardware that makes any of it trustworthy:

| Part | Why |
|---|---|
| Pulse flow meter inline on the hose | Measures litres actually dispensed |
| RFID reader at the pump | Attributes every litre to a truck |
| **Solenoid valve** | Pump stays locked until a valid tag is presented |

The solenoid is the whole point. Without it, someone fills a jerrycan and
the data is fiction. With it, every litre that leaves the tank carries a
truck ID.

### GPS trips

Set `TRACCAR_URL` and `TRACCAR_TOKEN` and trips are pulled from Traccar's
reports API with `source="gps"`, replacing dispatcher-entered distances
with measured ones. `trucks.gps_device_id` is the join key.

### Tank level sensors

The strongest single upgrade after GPS. A capacitive level sensor
(Technoton DUT-E, Escort TD) in the *truck* tank detects a level drop
while the engine is off and the truck is parked — unambiguous siphoning
— and removes the fill-to-full requirement entirely.

On the *yard* tank the reconciliation already works from manual dips;
`TankDip.method` has a `sensor` value so a level probe reporting over
MQTT can replace the dipstick without touching the maths.

---

## Before you deploy

Tell the drivers in writing, in advance, what is recorded and why. Frame
it as fuel accounting. The deterrent effect of "every litre is logged to
a truck" does most of the work on its own, and it avoids a dispute where
someone claims they were secretly monitored.

---

## Running locally

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # then set a real SECRET_KEY
.venv/bin/python seed.py --reset
.venv/bin/uvicorn app.main:app --port 8020 --reload
```

```bash
cd frontend
npm install && npm run dev
```

The seed prints two logins — `admin@example.com` and
`dispatch@example.com` — with **randomly generated passwords, shown once**.
Pin them for local work with `SEED_ADMIN_PASSWORD=... python seed.py --reset`.
They're random by default so that a README can't hand a working login to
anyone who finds a seeded instance.

> **The demo data is entirely invented.** No name, plate, phone number or
> tag in `seed.py` belongs to a real person or vehicle. That matters more
> here than in most sample data: this app scores drivers on suspected
> fuel loss, so anyone mistaking a seeded row for a real employee would
> be reading a fabricated accusation against them.

The seed builds four trucks, 193 trips with realistic idle time, a
13-week tank ledger, and 90 days of ordinary work with four problems
planted in it — a siphoning-sized over-consumption, a stretch of
unexplained kilometres, a dispense larger than the tank, and 210 L that
left the yard tank without passing through the pump. A detector that only
finds the planted cases is useless; one that fires on the ordinary ones
is worse. It currently finds all four and nothing else.

## Tuning

Thresholds live in `backend/.env` (see `.env.example`). The ones worth
knowing:

| Setting | Default | What it controls |
|---|---|---|
| `Z_REVIEW` / `Z_INVESTIGATE` | 2.5 / 3.5 | Robust z against the truck's own spread. Lower to catch more, raise if the queue is noisy |
| `UNACCOUNTED_KM_ABS` / `_PCT` | 15 / 15 | Both floors must be exceeded, so short hops don't trip on rounding |
| `IDLE_LITERS_PER_HOUR` | 2.5 | Allowance applied to logged delays |
| `TANK_VARIANCE_ABS_L` / `_PCT` | 40 / 1.5 | Dipstick tolerance — see thermal expansion above |
| `DRIFT_PCT` | 8 | Recent vs older median before a workshop flag |

`ELEV_LITERS_PER_100M_CLIMB` is off by default. The learned per-truck
baseline already absorbs the average hilliness of that truck's usual
work; only turn it on with a constant fitted from your own data.

**A note on running this in public.** Documenting the thresholds also
documents how large a loss stays under them. They are configuration
rather than code, so if you deploy this somewhere real, set your own
values in `.env` — then a published repo describes the method without
publishing your live tripwires.

## Deploying it

The app assumes it is exposed unless told otherwise:

- **It will not start** on the placeholder `SECRET_KEY` unless
  `DEBUG=true`. That key is published in `.env.example`, so a deployment
  that kept it could have admin sessions forged by anyone who read this
  repo. A warning wasn't enough — in a container nobody sees it.
- **`/docs`, `/redoc` and `/openapi.json` only exist when `DEBUG=true`.**
  They enumerate every route, parameter and schema, which is a free map
  for anything scanning your host.
- **Login is throttled** — 8 failures in 5 minutes locks that address and
  that account out for 15. In-memory, so it covers a single worker;
  behind several, put a limiter at the proxy.
- **Tokens last 12 hours and are revocable.** They're held in
  `localStorage`, so an XSS would take one; `POST /auth/sign-out-everywhere`
  bumps a version stamped into every token and kills them all at once.
- **Serve it over HTTPS only.** A token crossing plain HTTP on yard wifi
  is readable by everyone on that network, and no amount of application
  code fixes that.

Accounts can only be created directly in the database — there is no
self-signup endpoint to find.

## Screens

| Route | For |
|---|---|
| `/` | Unexplained diesel, fleet trend, fill ledger, per-truck and per-driver tables |
| `/flags` | Review queue — Fuel / Yard tank / Workshop / Data |
| `/fills` | Every dispense, with photo, revision count and history |
| `/trips` | Dispatched work and logged idle time |
| `/tank` | Deliveries, dips and the reconciliation windows |
| `/fleet` | Trucks, drivers, routes, and what each route costs to run |
| `/drivers/:id` | A printable per-driver record |
| `/pump` | Full-screen kiosk for the attendant |

The driver record is deliberately a **document**, not a dashboard: the
point is a conversation where both people read the same page, rather
than a manager reciting numbers off a screen the driver can't see. It
compares a driver against the same trucks driven by everyone else, with
idling allowed for — not against a fleet average that mixes a van with a
26-tonne truck — and states that basis on the page.

Every table exports to CSV with a UTF-8 BOM, so Arabic names and the ₪
sign survive a default Excel install.

## Layout

```
backend/app/
  analytics.py          the whole method — segments, baselines, detection, tank
  notify.py, digest.py  alert transport and the weekly summary
  models/               fleet, routes, trips, fuel, tank, audit
  api/v1/               auth, fleet, routes, trips, fills, tank,
                        anomalies, dashboard, reports, export
frontend/src/
  components/LedgerStrip.tsx   the fill ledger (see below)
  components/TrendChart.tsx    weekly fleet consumption
  components/FillHistory.tsx   photo + revision trail for one fill
  pages/                Dashboard, Flags, Fills, Trips, Tank, Fleet,
                        Scorecard, Pump
```

Every bar in the fill ledger is drawn against **its own** expected value,
so the expected mark lands on the same vertical line in every row. A
90-litre run and a 300-litre run become directly comparable, and an
overshoot is a physical thing sticking out past a straight edge.

Bilingual English/Arabic with full RTL. Numbers stay in Latin digits in
both languages — they're read off machines that print them that way — and
values carrying units are Unicode-isolated so they don't reorder in RTL.
