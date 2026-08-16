import hashlib
import hmac
import json
import uuid as uuidlib
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics import _aware, live_fills
from app.config import settings
from app.database import get_db
from app.deps import get_current_user, require_role
from app.models.fleet import Driver, Truck
from app.models.fuel import FillSource, FuelFill
from app.models.pump import DispenseStatus, PumpConnection, PumpDevice, PumpDispense
from app.models.user import User, UserRole
from app.pump import csv_import
from app.pump.service import DispenseEvent, attach_truck, ingest

router = APIRouter(prefix="/pump", tags=["pump"])

can_edit = require_role(UserRole.manager)


# ── Devices ──────────────────────────────────────────────────────

class DeviceIn(BaseModel):
    name: str
    make_model: str | None = None
    serial_no: str | None = None
    connection: PumpConnection = PumpConnection.csv
    totalizer_offset_liters: float = 0
    is_active: bool = True
    notes: str | None = None


class DeviceOut(DeviceIn):
    id: str
    totalizer_liters: float | None
    totalizer_at: datetime | None
    last_seen_at: datetime | None
    dispenses: int = 0
    unmatched: int = 0

    @classmethod
    def build(cls, d: PumpDevice, dispenses: int = 0, unmatched: int = 0) -> "DeviceOut":
        return cls(
            id=str(d.id), name=d.name, make_model=d.make_model, serial_no=d.serial_no,
            connection=d.connection,
            totalizer_offset_liters=float(d.totalizer_offset_liters),
            is_active=d.is_active, notes=d.notes,
            totalizer_liters=(
                float(d.totalizer_liters) if d.totalizer_liters is not None else None
            ),
            totalizer_at=d.totalizer_at, last_seen_at=d.last_seen_at,
            dispenses=dispenses, unmatched=unmatched,
        )


@router.get("/devices", response_model=list[DeviceOut], dependencies=[Depends(get_current_user)])
async def list_devices(db: AsyncSession = Depends(get_db)):
    devices = list((await db.execute(select(PumpDevice).order_by(PumpDevice.name))).scalars())
    rows = list((await db.execute(select(PumpDispense))).scalars())
    out = []
    for d in devices:
        mine = [r for r in rows if r.device_id == d.id]
        out.append(DeviceOut.build(
            d,
            dispenses=len(mine),
            unmatched=sum(1 for r in mine if r.status == DispenseStatus.unmatched),
        ))
    return out


@router.post("/devices", response_model=DeviceOut, dependencies=[Depends(can_edit)])
async def create_device(payload: DeviceIn, db: AsyncSession = Depends(get_db)):
    device = PumpDevice(**payload.model_dump())
    db.add(device)
    await db.commit()
    await db.refresh(device)
    return DeviceOut.build(device)


@router.put("/devices/{device_id}", response_model=DeviceOut, dependencies=[Depends(can_edit)])
async def update_device(device_id: UUID, payload: DeviceIn, db: AsyncSession = Depends(get_db)):
    device = (
        await db.execute(select(PumpDevice).where(PumpDevice.id == device_id))
    ).scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    for k, v in payload.model_dump().items():
        setattr(device, k, v)
    await db.commit()
    return DeviceOut.build(device)


# ── CSV / USB export import ──────────────────────────────────────

class PreviewRow(BaseModel):
    external_ref: str
    dispensed_at: datetime
    liters: float
    tag_code: str | None
    user_code: str | None
    odometer_km: int | None
    # Resolved against our records at preview time, so an unrecognised
    # tag is visible before anything is written.
    truck_plate: str | None
    driver_name: str | None
    already_imported: bool


class PreviewOut(BaseModel):
    delimiter: str
    headers: list[str]
    mapping: dict[str, str]
    total_rows: int
    new_rows: int
    duplicate_rows: int
    unmatched_rows: int
    skipped: list[str]
    rows: list[PreviewRow]
    unknown_tags: list[str]


async def _preview(db: AsyncSession, device: PumpDevice, parsed) -> PreviewOut:
    existing = set(
        (
            await db.execute(
                select(PumpDispense.external_ref).where(PumpDispense.device_id == device.id)
            )
        ).scalars()
    )
    trucks = {t.pump_tag_code: t for t in (await db.execute(select(Truck))).scalars() if t.pump_tag_code}
    drivers = {d.pump_tag_code: d for d in (await db.execute(select(Driver))).scalars() if d.pump_tag_code}

    rows: list[PreviewRow] = []
    unknown: set[str] = set()
    new = dupes = unmatched = 0

    for e in parsed.events:
        truck = trucks.get(e.tag_code or "") or trucks.get(e.user_code or "")
        driver = drivers.get(e.tag_code or "") or drivers.get(e.user_code or "")
        seen = e.external_ref in existing
        if seen:
            dupes += 1
        elif truck is None:
            unmatched += 1
            if e.tag_code or e.user_code:
                unknown.add(e.tag_code or e.user_code or "")
        else:
            new += 1

        if len(rows) < 50:
            rows.append(PreviewRow(
                external_ref=e.external_ref, dispensed_at=e.dispensed_at, liters=e.liters,
                tag_code=e.tag_code, user_code=e.user_code, odometer_km=e.odometer_km,
                truck_plate=truck.plate if truck else None,
                driver_name=driver.full_name if driver else None,
                already_imported=seen,
            ))

    return PreviewOut(
        delimiter=parsed.delimiter, headers=parsed.headers, mapping=parsed.mapping,
        total_rows=len(parsed.events), new_rows=new, duplicate_rows=dupes,
        unmatched_rows=unmatched, skipped=parsed.skipped[:20], rows=rows,
        unknown_tags=sorted(t for t in unknown if t),
    )


@router.post("/devices/{device_id}/preview", response_model=PreviewOut, dependencies=[Depends(can_edit)])
async def preview_import(
    device_id: UUID,
    file: UploadFile = File(...),
    mapping: str | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Parse an export and show what it would do — writes nothing.

    Deliberately a separate step. A wrong column guess would put invented
    litres into a record people can be held to, so an unfamiliar file
    gets looked at before it is allowed to create anything.
    """
    device = (
        await db.execute(select(PumpDevice).where(PumpDevice.id == device_id))
    ).scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    override = json.loads(mapping) if mapping else None
    try:
        parsed = csv_import.parse(await file.read(), override)
    except csv_import.ParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return await _preview(db, device, parsed)


class ImportOut(BaseModel):
    batch: str
    created: int
    duplicates: int
    unmatched: int
    errors: list[str]


@router.post("/devices/{device_id}/import", response_model=ImportOut, dependencies=[Depends(can_edit)])
async def import_file(
    device_id: UUID,
    file: UploadFile = File(...),
    mapping: str | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    device = (
        await db.execute(select(PumpDevice).where(PumpDevice.id == device_id))
    ).scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    override = json.loads(mapping) if mapping else None
    try:
        parsed = csv_import.parse(await file.read(), override)
    except csv_import.ParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    batch = uuidlib.uuid4().hex[:12]
    result = await ingest(db, device, parsed.events, import_batch=batch, user_id=user.id)
    return ImportOut(
        batch=batch, created=result.created, duplicates=result.duplicates,
        unmatched=result.unmatched, errors=result.errors + parsed.skipped[:20],
    )


# ── Universal webhook ────────────────────────────────────────────

class WebhookDispense(BaseModel):
    external_ref: str
    dispensed_at: datetime
    liters: float = Field(gt=0)
    tag_code: str | None = None
    user_code: str | None = None
    nozzle: str | None = None
    odometer_km: int | None = None


class WebhookIn(BaseModel):
    device_serial: str
    dispenses: list[WebhookDispense]
    totalizer_liters: float | None = None


@router.post("/ingest", response_model=ImportOut)
async def webhook_ingest(
    request: Request,
    payload: WebhookIn,
    x_fuelwatch_signature: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Any bridge that can POST JSON can feed the pump ledger.

    Authenticated with an HMAC over the raw body rather than a bearer
    token, because the caller is a script on a gateway box, not a person
    with a session — and a shared secret in a config file is easier to
    rotate than a login someone has to remember.
    """
    if not settings.PUMP_INGEST_SECRET:
        raise HTTPException(
            status_code=503, detail="Set PUMP_INGEST_SECRET to enable webhook ingest"
        )

    body = await request.body()
    expected = hmac.new(
        settings.PUMP_INGEST_SECRET.encode(), body, hashlib.sha256
    ).hexdigest()
    if not x_fuelwatch_signature or not hmac.compare_digest(
        expected, x_fuelwatch_signature.strip().removeprefix("sha256=")
    ):
        raise HTTPException(status_code=401, detail="Bad signature")

    device = (
        await db.execute(
            select(PumpDevice).where(PumpDevice.serial_no == payload.device_serial)
        )
    ).scalar_one_or_none()
    if not device:
        raise HTTPException(
            status_code=404, detail=f"No device with serial {payload.device_serial}"
        )

    if payload.totalizer_liters is not None:
        device.totalizer_liters = payload.totalizer_liters
        device.totalizer_at = datetime.now(timezone.utc)

    events = [
        DispenseEvent(
            external_ref=d.external_ref, dispensed_at=d.dispensed_at, liters=d.liters,
            tag_code=d.tag_code, user_code=d.user_code, nozzle=d.nozzle,
            odometer_km=d.odometer_km, raw=d.model_dump(mode="json"),
        )
        for d in payload.dispenses
    ]
    result = await ingest(db, device, events, import_batch="webhook")
    return ImportOut(
        batch="webhook", created=result.created, duplicates=result.duplicates,
        unmatched=result.unmatched, errors=result.errors,
    )


# ── Dispense ledger and the unmatched queue ──────────────────────

class DispenseOut(BaseModel):
    id: str
    device_name: str
    external_ref: str
    dispensed_at: datetime
    liters: float
    tag_code: str | None
    user_code: str | None
    odometer_km: int | None
    status: DispenseStatus
    fill_id: str | None
    note: str | None

    @classmethod
    def build(cls, d: PumpDispense) -> "DispenseOut":
        return cls(
            id=str(d.id), device_name=d.device.name, external_ref=d.external_ref,
            dispensed_at=d.dispensed_at, liters=float(d.liters), tag_code=d.tag_code,
            user_code=d.user_code, odometer_km=d.odometer_km, status=d.status,
            fill_id=str(d.fill_id) if d.fill_id else None, note=d.note,
        )


@router.get("/dispenses", response_model=list[DispenseOut], dependencies=[Depends(get_current_user)])
async def list_dispenses(
    db: AsyncSession = Depends(get_db),
    status_filter: DispenseStatus | None = Query(default=None, alias="status"),
    limit: int = Query(200, le=1000),
):
    stmt = select(PumpDispense).order_by(PumpDispense.dispensed_at.desc()).limit(limit)
    if status_filter:
        stmt = stmt.where(PumpDispense.status == status_filter)
    return [DispenseOut.build(d) for d in (await db.execute(stmt)).scalars()]


class AssignIn(BaseModel):
    truck_id: UUID
    driver_id: UUID | None = None
    odometer_km: int | None = None
    # Optionally remember the tag so the next dispense matches itself.
    remember_tag: bool = True


@router.post("/dispenses/{dispense_id}/assign", dependencies=[Depends(can_edit)])
async def assign_dispense(
    dispense_id: UUID,
    payload: AssignIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    dispense = (
        await db.execute(select(PumpDispense).where(PumpDispense.id == dispense_id))
    ).scalar_one_or_none()
    if not dispense:
        raise HTTPException(status_code=404, detail="Dispense not found")
    if dispense.status == DispenseStatus.matched:
        raise HTTPException(status_code=409, detail="Already linked to a fill")

    truck = (
        await db.execute(select(Truck).where(Truck.id == payload.truck_id))
    ).scalar_one_or_none()
    if not truck:
        raise HTTPException(status_code=404, detail="Truck not found")
    driver = None
    if payload.driver_id:
        driver = (
            await db.execute(select(Driver).where(Driver.id == payload.driver_id))
        ).scalar_one_or_none()

    # Teaching the tag here is what stops the same unknown card landing in
    # the queue after every single import.
    if payload.remember_tag and dispense.tag_code and not truck.pump_tag_code:
        truck.pump_tag_code = dispense.tag_code

    fill = await attach_truck(db, dispense, truck, driver, payload.odometer_km, user.id)
    return {"status": "assigned", "fill_id": str(fill.id)}


@router.post("/dispenses/{dispense_id}/ignore", dependencies=[Depends(can_edit)])
async def ignore_dispense(
    dispense_id: UUID, reason: str | None = None, db: AsyncSession = Depends(get_db)
):
    dispense = (
        await db.execute(select(PumpDispense).where(PumpDispense.id == dispense_id))
    ).scalar_one_or_none()
    if not dispense:
        raise HTTPException(status_code=404, detail="Dispense not found")
    dispense.status = DispenseStatus.ignored
    dispense.note = reason or dispense.note
    await db.commit()
    return {"status": "ignored"}


# ── Totalizer reconciliation ─────────────────────────────────────

class TotalizerOut(BaseModel):
    device_name: str
    totalizer_liters: float | None
    totalizer_at: datetime | None
    accounted_liters: float
    unaccounted_liters: float | None
    is_reconciled: bool | None


@router.get("/devices/{device_id}/totalizer", response_model=TotalizerOut,
            dependencies=[Depends(get_current_user)])
async def totalizer(device_id: UUID, db: AsyncSession = Depends(get_db)):
    """The meter against everything we recorded from it.

    The device's own counter is the least falsifiable number in the
    system — it cannot be edited from this app at all. A gap here means
    diesel passed through the nozzle without a transaction behind it.
    """
    device = (
        await db.execute(select(PumpDevice).where(PumpDevice.id == device_id))
    ).scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    recorded = sum(
        float(d.liters)
        for d in (
            await db.execute(
                select(PumpDispense).where(
                    PumpDispense.device_id == device_id,
                    PumpDispense.status != DispenseStatus.duplicate,
                )
            )
        ).scalars()
    )
    accounted = recorded + float(device.totalizer_offset_liters)

    if device.totalizer_liters is None:
        return TotalizerOut(
            device_name=device.name, totalizer_liters=None,
            totalizer_at=device.totalizer_at, accounted_liters=round(recorded, 1),
            unaccounted_liters=None, is_reconciled=None,
        )

    gap = float(device.totalizer_liters) - accounted
    return TotalizerOut(
        device_name=device.name,
        totalizer_liters=float(device.totalizer_liters),
        totalizer_at=device.totalizer_at,
        accounted_liters=round(recorded, 1),
        unaccounted_liters=round(gap, 1),
        # Same tolerance as the tank: a meter is accurate, but rounding
        # across thousands of transactions still accumulates.
        is_reconciled=abs(gap) < settings.TANK_VARIANCE_ABS_L,
    )


# ── Odometer backfill ────────────────────────────────────────────

class PendingOdometerOut(BaseModel):
    fill_id: str
    truck_id: str
    truck_plate: str
    driver_name: str | None
    filled_at: datetime
    liters: float
    last_known_odometer: int | None


@router.get("/pending-odometer", response_model=list[PendingOdometerOut],
            dependencies=[Depends(get_current_user)])
async def pending_odometer(db: AsyncSession = Depends(get_db), days: int = Query(30, ge=1, le=365)):
    """Pump-fed fills still missing a kilometre reading.

    The controller measures litres perfectly and knows nothing about
    distance. Litres alone can't produce a consumption figure, so these
    are the fills holding the analysis back — the queue exists to make
    that visible rather than letting the checks quietly go dark.
    """
    since = datetime.now(timezone.utc) - timedelta(days=days)
    fills = [
        f
        for f in (await db.execute(live_fills().order_by(FuelFill.filled_at.desc()))).scalars()
        if f.odometer_km is None
        and f.source == FillSource.pump
        and _aware(f.filled_at) >= since
    ]

    out = []
    for f in fills:
        last = (
            await db.execute(
                live_fills()
                .where(
                    FuelFill.truck_id == f.truck_id,
                    FuelFill.odometer_km.isnot(None),
                    FuelFill.filled_at < f.filled_at,
                )
                .order_by(FuelFill.filled_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        out.append(PendingOdometerOut(
            fill_id=str(f.id), truck_id=str(f.truck_id), truck_plate=f.truck.plate,
            driver_name=f.driver.full_name if f.driver else None,
            filled_at=f.filled_at, liters=float(f.liters),
            last_known_odometer=last.odometer_km if last else None,
        ))
    return out
