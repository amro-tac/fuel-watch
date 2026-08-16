"""Seed a demo yard: four trucks, five drivers, 90 days of real-looking history.

EVERY NAME, PLATE, PHONE NUMBER AND TAG BELOW IS INVENTED. They are not
staff, vehicles or contact details of any real company. This matters more
than it would in most demo data: the app scores drivers on suspected fuel
loss, so a reader who mistook these for real people would be reading
fabricated accusations against them. Surnames are placeholders, phone
numbers sit in an unassigned 0599-000-xxx block, and the logins use the
RFC 2606 reserved example.com domain.

Three problems are planted deliberately so the detector has something to
find on first run — a siphoning-sized over-consumption, a stretch of
unexplained kilometres, and a dispense larger than the tank it went into.
Everything else is ordinary work with ordinary scatter, which is the part
that matters: a detector that only fires on the planted cases is useless,
and one that fires on the ordinary ones is worse.

    python seed.py            # create if empty
    python seed.py --reset    # wipe and rebuild
"""

import asyncio
import os
import random
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SAMPLE_DIR = Path(__file__).resolve().parent / "samples"

from sqlalchemy import select

import json

from app.analytics import _aware, recompute_all
from app.core.security import hash_password
from app.database import AsyncSessionLocal, engine
from app.models import Base
from app.models.audit import ChangeType, FillRevision
from app.models.fleet import Driver, Truck
from app.models.fuel import FillSource, FuelFill
from app.models.route import Route
from app.models.pump import PumpConnection, PumpDevice
from app.models.tank import DipMethod, TankDelivery, TankDip
from app.models.trip import Trip, TripSource
from app.models.user import User, UserRole

random.seed(11)

DIESEL_PRICE = 7.40  # ₪/L

# name_en, name_ar, origin, destination, km, elevation gain (m), minutes, round trip
ROUTES = [
    ("Nablus → Ramallah", "نابلس ← رام الله", "Nablus", "Ramallah", 52, 380, 75, True),
    ("Nablus → Jenin", "نابلس ← جنين", "Nablus", "Jenin", 43, 220, 60, True),
    ("Nablus → Tulkarem", "نابلس ← طولكرم", "Nablus", "Tulkarem", 32, 140, 45, True),
    ("Nablus → Jericho", "نابلس ← أريحا", "Nablus", "Jericho", 68, 90, 90, True),
    ("Nablus → Hebron", "نابلس ← الخليل", "Nablus", "Hebron", 118, 620, 160, True),
    ("Ramallah → Jericho", "رام الله ← أريحا", "Ramallah", "Jericho", 45, 60, 55, True),
    ("City delivery round", "جولة توزيع داخل المدينة", "Nablus", "Nablus", 28, 180, 120, False),
]

# plate, label, make/model, tank L, nominal L/100km, true L/100km, start odometer
TRUCKS = [
    ("1234-567", "Blue Mercedes", "Mercedes Actros 1840", 300, 31, 30.5, 412_000),
    ("2244-118", "White Volvo", "Volvo FH 460", 320, 33, 32.8, 287_500),
    ("3390-742", "Isuzu box", "Isuzu NPR 75", 140, 19, 18.6, 156_200),
    ("4471-903", "Old MAN", "MAN TGS 26.400", 300, 36, 37.4, 638_900),
]

# Arabic given names are kept so the RTL interface has something real to
# render; the surnames are deliberately not names, so no row here can be
# read as an actual person.
DRIVERS = [
    ("Ayman Demo", "0599-000-101"),
    ("Khaled Demo", "0599-000-102"),
    ("Samir Demo", "0599-000-103"),
    ("Nidal Demo", "0599-000-104"),
    ("Rami Demo", "0599-000-105"),
]

# Ordinary reasons a truck sits with the engine running here.
DELAY_REASONS = ["Checkpoint queue", "Loading bay", "Traffic", "Customer wait"]

TANK_CAPACITY_L = 6_000
TANK_OPENING_L = 4_300


async def seed(reset: bool = False) -> None:
    async with engine.begin() as conn:
        if reset:
            await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        if (await db.execute(select(User).limit(1))).scalar_one_or_none():
            print("Database already has data — pass --reset to rebuild.")
            return

        # Random unless overridden. A password published in a public
        # README is a working login for anyone who seeds a reachable
        # instance and forgets to change it — printed once here instead.
        admin_pw = os.getenv("SEED_ADMIN_PASSWORD") or secrets.token_urlsafe(12)
        dispatch_pw = os.getenv("SEED_DISPATCH_PASSWORD") or secrets.token_urlsafe(12)

        db.add_all([
            User(
                email="admin@example.com", hashed_password=hash_password(admin_pw),
                full_name="Yard Admin", role=UserRole.admin,
            ),
            User(
                email="dispatch@example.com", hashed_password=hash_password(dispatch_pw),
                full_name="Dispatch Desk", role=UserRole.manager,
            ),
        ])

        routes = [
            Route(
                name_en=n_en, name_ar=n_ar, origin=o, destination=d, distance_km=km,
                elevation_gain_m=elev, typical_minutes=mins, is_round_trip=rt,
            )
            for n_en, n_ar, o, d, km, elev, mins, rt in ROUTES
        ]
        trucks = [
            Truck(
                plate=plate, label=label, make_model=model, tank_capacity_l=tank,
                nominal_l_per_100km=nominal,
                pump_tag_code=f"VEH-{plate.replace('-', '')}",
            )
            for plate, label, model, tank, nominal, _, _ in TRUCKS
        ]
        # Tags are pre-assigned so a sample device export matches on the
        # first import — the point of the demo is the feed working, not
        # a queue of unrecognised cards.
        drivers = [
            Driver(full_name=name, phone=phone, pump_tag_code=name.split()[0].upper())
            for name, phone in DRIVERS
        ]
        db.add_all(routes + trucks + drivers)
        await db.commit()

        now = datetime.now(timezone.utc).replace(hour=8, minute=0, second=0, microsecond=0)
        start = now - timedelta(days=90)

        for truck_idx, truck in enumerate(trucks):
            true_rate = TRUCKS[truck_idx][5]
            odometer = TRUCKS[truck_idx][6]
            driver = drivers[truck_idx % len(drivers)]

            # Opening fill — no segment closes on it, so it teaches nothing.
            when = start
            db.add(FuelFill(
                truck_id=truck.id, driver_id=driver.id, filled_at=when,
                liters=float(truck.tank_capacity_l) * 0.9, odometer_km=odometer,
                is_full_tank=True, price_per_liter=DIESEL_PRICE, source=FillSource.manual,
                notes="Opening reading",
            ))

            period = 0
            while when < now - timedelta(days=4):
                period += 1
                gap_days = random.choice([4, 5, 5, 6, 7])
                period_start = when
                when = when + timedelta(days=gap_days, hours=random.randint(0, 6))
                if when > now:
                    break

                # Dispatch 2–4 journeys in this period. Trips must start
                # strictly between the two fills — a trip that spills past
                # the closing fill lands in the next segment and shows up
                # as unexplained kilometres it didn't cause.
                period_km = 0.0
                period_delay_minutes = 0
                span_hours = (when - period_start).total_seconds() / 3600
                for _ in range(random.randint(2, 4)):
                    route = random.choice(routes)
                    trip_at = period_start + timedelta(
                        hours=random.uniform(2, max(span_hours - 4, 3))
                    )
                    km = route.effective_km
                    period_km += km
                    # About a third of runs sit somewhere with the engine
                    # on. That diesel is real and has to be allowed for.
                    delay = random.choice([0, 0, 0, 25, 40, 55, 90, 150])
                    db.add(Trip(
                        truck_id=truck.id, driver_id=driver.id, route_id=route.id,
                        started_at=trip_at,
                        ended_at=trip_at + timedelta(minutes=route.typical_minutes or 90),
                        distance_km=km,
                        elevation_gain_m=route.elevation_gain_m * (2 if route.is_round_trip else 1),
                        delay_minutes=delay,
                        delay_reason=random.choice(DELAY_REASONS) if delay else None,
                        source=TripSource.manual,
                    ))
                    period_delay_minutes += delay

                # Real consumption wobbles: load, weather, driving style.
                rate = true_rate * random.uniform(0.93, 1.08)
                # Idling burns fuel while covering no ground. Generated
                # here so the detector has to allow for it the same way
                # it will have to in the yard.
                idle_liters = period_delay_minutes / 60 * 2.5
                liters = period_km / 100 * rate + idle_liters
                odometer += int(period_km)

                # ── Planted problem 1: the old MAN loses ~70 L in one
                # period, six weeks back — the classic siphoning shape.
                if truck_idx == 3 and period == 6:
                    liters += 72
                    note = None
                # ── Planted problem 2: the Volvo's odometer moves 190 km
                # more than any dispatched trip explains.
                elif truck_idx == 1 and period == 9:
                    odometer += 190
                    liters += 190 / 100 * rate
                    note = None
                # ── Planted problem 3: 355 L into a 300 L tank.
                elif truck_idx == 0 and period == 12:
                    liters = 355
                    note = "Attendant noted 'topped up jerrycans too'"
                else:
                    note = None

                db.add(FuelFill(
                    truck_id=truck.id, driver_id=driver.id, filled_at=when,
                    liters=round(liters, 1), odometer_km=odometer, is_full_tank=True,
                    price_per_liter=DIESEL_PRICE, source=FillSource.manual, notes=note,
                ))

        await db.commit()

        # ── Yard tank ledger ────────────────────────────────────
        # Built from the fills that actually happened: weekly dips, a
        # delivery whenever the tank runs low, and one planted window
        # where 210 L left the yard without passing through the pump.
        all_fills = sorted(
            (await db.execute(select(FuelFill))).scalars(), key=lambda f: f.filled_at
        )
        level = float(TANK_OPENING_L)
        db.add(TankDip(
            measured_at=start, liters=level, method=DipMethod.dipstick,
            notes="Opening measurement",
        ))

        week = start
        drift = 0.0          # accumulated measurement slop, as in real life
        planted_week = 7     # the week the yard loses diesel it can't explain
        week_index = 0
        while week < now - timedelta(days=7):
            week_next = week + timedelta(days=7)
            week_index += 1

            dispensed = sum(
                float(f.liters)
                for f in all_fills
                if week < f.filled_at.replace(tzinfo=timezone.utc) <= week_next
            )

            delivered = 0.0
            if level - dispensed < 3_000:
                delivered = 3_000.0
                db.add(TankDelivery(
                    delivered_at=week + timedelta(days=1, hours=9),
                    liters=delivered, supplier="Al-Quds Petroleum",
                    invoice_no=f"INV-{2600 + week_index}",
                    price_per_liter=round(DIESEL_PRICE - 0.55, 3),
                ))

            level = level + delivered - dispensed
            # A dipstick read against a curved tank is never exact; small
            # slop keeps the demo honest and exercises the tolerance band.
            drift = random.uniform(-12, 12)
            if week_index == planted_week:
                drift -= 210

            # Dip timestamped exactly on the window boundary the fills
            # were counted over — an offset here would attribute a fill
            # to the wrong window and manufacture a shortfall that never
            # happened.
            db.add(TankDip(
                measured_at=week_next,
                liters=round(level + drift, 1),
                method=DipMethod.dipstick,
            ))
            level = level + drift
            week = week_next

        # ── Audit trail ─────────────────────────────────────────
        # Seeded fills get their opening revision, so the history panel
        # is populated rather than mysteriously empty on a fresh install.
        admin = (
            await db.execute(select(User).where(User.email == "admin@example.com"))
        ).scalar_one()
        for f in all_fills:
            db.add(FillRevision(
                fill_id=f.id, revision=1, change_type=ChangeType.created,
                snapshot=json.dumps({
                    "truck_id": str(f.truck_id), "driver_id": str(f.driver_id),
                    "filled_at": f.filled_at.isoformat(), "liters": float(f.liters),
                    "odometer_km": f.odometer_km, "is_full_tank": f.is_full_tank,
                    "price_per_liter": float(f.price_per_liter) if f.price_per_liter else None,
                    "notes": f.notes, "odometer_photo_path": None,
                }),
                reason="Seeded history", changed_by_id=admin.id, changed_at=f.filled_at,
            ))
        await db.commit()

        # ── The pump controller, and a sample export that continues from
        # where the seeded history left off. Written to disk rather than
        # imported, so the import flow itself is what you try.
        device = PumpDevice(
            name="Yard pump",
            make_model="Piusi MC Box",
            serial_no="MCB-0001",
            connection=PumpConnection.csv,
            notes="Demo device. Import samples/piusi-export-sample.csv to try the feed.",
        )
        db.add(device)
        await db.commit()

        last = {}
        for truck in trucks:
            row = (
                await db.execute(
                    select(FuelFill)
                    .where(FuelFill.truck_id == truck.id)
                    .order_by(FuelFill.filled_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            if row:
                last[truck.plate] = (row.odometer_km, _aware(row.filled_at))

        sample = SAMPLE_DIR / "piusi-export-sample.csv"
        sample.parent.mkdir(parents=True, exist_ok=True)
        lines = ["N.;Data Ora;Chiave;Utente;Erogato (L);Contakm;Erogatore"]
        ref = 5000
        by_km = {r.effective_km: r for r in routes}
        for idx, truck in enumerate(trucks):
            if truck.plate not in last:
                continue
            odo, when = last[truck.plate]
            true_rate = TRUCKS[idx][5]
            driver = drivers[idx % len(drivers)]
            for leg in (1, 2):
                ref += 1
                started = when
                when = when + timedelta(days=leg + 2, hours=random.randint(1, 8))
                route = random.choice([r for r in routes if r.effective_km in by_km])
                km = route.effective_km
                odo += int(km)
                delay = random.choice([0, 0, 30, 45])
                litres = km / 100 * true_rate * random.uniform(0.95, 1.06) + delay / 60 * 2.5
                lines.append(
                    f"{ref};{when.strftime('%d/%m/%Y %H:%M:%S')};"
                    f"{truck.pump_tag_code};{DRIVERS[idx % len(DRIVERS)][0].split()[0].upper()};"
                    f"{litres:.2f}".replace(".", ",") + f";{odo};1"
                )
                # The dispatch record for the same journey. Without it the
                # imported fill would flag as unexplained distance — which
                # is the detector working correctly, but it would make the
                # feed look like it manufactures suspicion.
                db.add(Trip(
                    truck_id=truck.id, driver_id=driver.id, route_id=route.id,
                    started_at=started + timedelta(hours=6),
                    ended_at=started + timedelta(hours=6, minutes=route.typical_minutes or 90),
                    distance_km=km,
                    elevation_gain_m=route.elevation_gain_m * (2 if route.is_round_trip else 1),
                    delay_minutes=delay,
                    delay_reason=random.choice(DELAY_REASONS) if delay else None,
                    source=TripSource.manual,
                ))
        await db.commit()
        # One card the yard doesn't know, so the unmatched queue has
        # something in it and the "never drop litres" behaviour is visible.
        ref += 1
        lines.append(
            f"{ref};{(now - timedelta(days=1)).strftime('%d/%m/%Y %H:%M:%S')};"
            "VEH-0000000;;38,50;;1"
        )
        sample.write_text("\n".join(lines) + "\n", encoding="utf-8")

        trucks_done = await recompute_all(db)
        fills = len(list((await db.execute(select(FuelFill.id))).scalars()))
        trips = len(list((await db.execute(select(Trip.id))).scalars()))
        dips = len(list((await db.execute(select(TankDip.id))).scalars()))
        deliveries = len(list((await db.execute(select(TankDelivery.id))).scalars()))
        print(
            f"Seeded {trucks_done} trucks, {len(drivers)} drivers, {len(routes)} routes, "
            f"{fills} fills, {trips} trips, {deliveries} tank deliveries, {dips} dips."
        )
        print("\n  Sign in as  admin@example.com      " + admin_pw)
        print("              dispatch@example.com   " + dispatch_pw)
        print("  (random each seed — set SEED_ADMIN_PASSWORD to pin it)\n")


if __name__ == "__main__":
    asyncio.run(seed(reset="--reset" in sys.argv))
