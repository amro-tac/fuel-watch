"""Turning a device transaction into a recorded fill.

Every adapter — CSV import, webhook, Modbus poll, MQTT — normalises into
`DispenseEvent` and calls `ingest`. One path, so idempotency, tag
resolution and the audit trail can't drift between transports.

Three rules the whole thing hangs on:

* **Never lose litres.** A dispense with an unknown tag is still
  recorded and queued for a human. Dropping it would mean diesel left
  the tank and the app pretended otherwise — the exact failure the tank
  reconciliation exists to catch.
* **Never double-count.** Re-importing the same export file, or a bridge
  retrying a POST, is normal operation. Idempotency is on
  (device, device transaction number), not on a content hash, because
  two genuine 50 L fills a minute apart are not duplicates.
* **The device row outlives the fill.** Fills are derived; the dispense
  is evidence. Correcting a bad tag mapping re-derives fills from rows
  already on disk rather than needing the device read again.
"""

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import notify
from app.analytics import recompute_truck
from app.models.audit import ChangeType, FillRevision
from app.models.fleet import Driver, Truck
from app.models.fuel import FillSource, FuelFill
from app.models.pump import DispenseStatus, PumpDevice, PumpDispense

log = logging.getLogger("fuelwatch.pump")


@dataclass
class DispenseEvent:
    """One transaction, normalised out of whatever the device speaks."""

    external_ref: str
    dispensed_at: datetime
    liters: float
    tag_code: str | None = None
    user_code: str | None = None
    nozzle: str | None = None
    odometer_km: int | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class IngestResult:
    created: int = 0
    duplicates: int = 0
    unmatched: int = 0
    errors: list[str] = field(default_factory=list)
    dispense_ids: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.created + self.duplicates + self.unmatched


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


async def _resolve_tag(
    db: AsyncSession, tag_code: str | None, user_code: str | None
) -> tuple[Truck | None, Driver | None]:
    """Map whatever identity the device captured onto our records.

    Piusi installations vary: some issue one tag per vehicle, some one
    per driver, some both (vehicle tag + driver PIN). All three are
    supported by looking both codes up against both tables.
    """
    truck = driver = None
    for code in (c for c in (tag_code, user_code) if c):
        if truck is None:
            truck = (
                await db.execute(select(Truck).where(Truck.pump_tag_code == code))
            ).scalar_one_or_none()
        if driver is None:
            driver = (
                await db.execute(select(Driver).where(Driver.pump_tag_code == code))
            ).scalar_one_or_none()
    return truck, driver


async def ingest(
    db: AsyncSession,
    device: PumpDevice,
    events: list[DispenseEvent],
    *,
    import_batch: str | None = None,
    user_id: uuid.UUID | None = None,
) -> IngestResult:
    """Record dispenses and create fills for the ones we can attribute."""
    result = IngestResult()
    touched_trucks: set[uuid.UUID] = set()
    raised = []

    existing_refs = set(
        (
            await db.execute(
                select(PumpDispense.external_ref).where(
                    PumpDispense.device_id == device.id
                )
            )
        ).scalars()
    )

    for event in events:
        if event.external_ref in existing_refs:
            result.duplicates += 1
            continue
        if event.liters <= 0:
            # A zero-litre row is an aborted authorisation, not a fill.
            result.errors.append(f"{event.external_ref}: no litres dispensed")
            continue
        existing_refs.add(event.external_ref)

        dispense = PumpDispense(
            device_id=device.id,
            external_ref=event.external_ref,
            dispensed_at=_aware(event.dispensed_at),
            liters=event.liters,
            tag_code=event.tag_code,
            user_code=event.user_code,
            nozzle=event.nozzle,
            odometer_km=event.odometer_km,
            raw=json.dumps(event.raw, default=str, ensure_ascii=False),
            import_batch=import_batch,
        )

        truck, driver = await _resolve_tag(db, event.tag_code, event.user_code)
        if truck is None:
            # Litres are real even when the identity isn't recognised.
            # Queue it rather than discard it.
            dispense.status = DispenseStatus.unmatched
            dispense.note = (
                f"No truck carries tag {event.tag_code or event.user_code or '(none)'}"
            )
            db.add(dispense)
            result.unmatched += 1
            continue

        fill = FuelFill(
            truck_id=truck.id,
            # A vehicle-only tag leaves the driver unknown; fall back to
            # the device's user code slot rather than inventing one.
            driver_id=driver.id if driver else None,
            filled_at=_aware(event.dispensed_at),
            liters=event.liters,
            odometer_km=event.odometer_km,
            is_full_tank=True,
            source=FillSource.pump,
            pump_tag_code=event.tag_code,
            recorded_by_id=user_id,
            revision=1,
        )
        db.add(fill)
        await db.flush()

        db.add(FillRevision(
            fill_id=fill.id,
            revision=1,
            change_type=ChangeType.created,
            snapshot=json.dumps({
                "truck_id": str(fill.truck_id),
                "driver_id": str(fill.driver_id) if fill.driver_id else None,
                "filled_at": fill.filled_at.isoformat(),
                "liters": float(fill.liters),
                "odometer_km": fill.odometer_km,
                "source": "pump",
            }),
            reason=f"Pump device {device.name} transaction {event.external_ref}",
            changed_by_id=user_id,
        ))

        dispense.status = DispenseStatus.matched
        dispense.fill_id = fill.id
        db.add(dispense)
        touched_trucks.add(truck.id)
        result.created += 1
        result.dispense_ids.append(str(dispense.id))

    device.last_seen_at = datetime.now(timezone.utc)
    await db.commit()

    for truck_id in touched_trucks:
        raised.extend(await recompute_truck(db, truck_id))
    await notify.alert_new_flags(raised)

    log.info(
        "pump ingest device=%s created=%d duplicate=%d unmatched=%d",
        device.name, result.created, result.duplicates, result.unmatched,
    )
    return result


async def attach_truck(
    db: AsyncSession,
    dispense: PumpDispense,
    truck: Truck,
    driver: Driver | None,
    odometer_km: int | None,
    user_id: uuid.UUID | None,
) -> FuelFill:
    """Resolve an unmatched dispense by hand, creating the fill it owed."""
    fill = FuelFill(
        truck_id=truck.id,
        driver_id=driver.id if driver else None,
        filled_at=_aware(dispense.dispensed_at),
        liters=float(dispense.liters),
        odometer_km=odometer_km if odometer_km is not None else dispense.odometer_km,
        is_full_tank=True,
        source=FillSource.pump,
        pump_tag_code=dispense.tag_code,
        recorded_by_id=user_id,
        revision=1,
    )
    db.add(fill)
    await db.flush()

    db.add(FillRevision(
        fill_id=fill.id,
        revision=1,
        change_type=ChangeType.created,
        snapshot=json.dumps({
            "truck_id": str(fill.truck_id),
            "liters": float(fill.liters),
            "odometer_km": fill.odometer_km,
            "source": "pump",
        }),
        reason=(
            f"Unmatched pump transaction {dispense.external_ref} assigned to "
            f"{truck.plate} by hand"
        ),
        changed_by_id=user_id,
    ))

    dispense.status = DispenseStatus.matched
    dispense.fill_id = fill.id
    await db.commit()

    raised = await recompute_truck(db, truck.id)
    await notify.alert_new_flags(raised)
    return fill
