import json
import uuid as uuidlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import notify
from app.analytics import build_segments, recompute_truck
from app.config import settings
from app.database import get_db
from app.deps import get_current_user, require_role
from app.models.audit import ChangeType, FillRevision
from app.models.fleet import Truck
from app.models.fuel import Anomaly, AnomalySeverity, FillSource, FuelFill, TruckBaseline
from app.models.user import User, UserRole

router = APIRouter(prefix="/fills", tags=["fills"], dependencies=[Depends(get_current_user)])

can_edit = require_role(UserRole.manager)

UPLOAD_DIR = Path(__file__).resolve().parents[3] / "uploads" / "odometer"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic"}


class FillIn(BaseModel):
    truck_id: UUID
    driver_id: UUID
    filled_at: datetime
    liters: float = Field(gt=0)
    odometer_km: int | None = Field(default=None, ge=0)
    is_full_tank: bool = True
    price_per_liter: float | None = Field(default=None, ge=0)
    notes: str | None = None
    # Required when editing an existing fill — the audit trail is worth
    # nothing if every revision says "changed".
    reason: str | None = None


class FillOut(BaseModel):
    id: str
    truck_id: str
    truck_plate: str
    # Null on a pump-fed fill where the controller issues vehicle tags
    # only — the truck is known, the person holding the nozzle isn't.
    driver_id: str | None
    driver_name: str | None
    filled_at: datetime
    liters: float
    odometer_km: int | None
    is_full_tank: bool
    price_per_liter: float | None
    cost: float | None
    source: FillSource
    notes: str | None
    has_photo: bool = False
    revision: int = 1
    deleted_at: datetime | None = None

    # Reconciliation for the segment this fill closes — null on the first
    # fill for a truck, or when either end wasn't a full tank.
    distance_km: float | None = None
    l_per_100km: float | None = None
    expected_l_per_100km: float | None = None
    expected_liters: float | None = None
    deviation_pct: float | None = None
    logged_trip_km: float | None = None
    unaccounted_km: float | None = None
    idle_liters: float | None = None
    flag: AnomalySeverity | None = None
    # Why it was flagged, in the same words the review queue uses. The
    # attendant is the one person who can still fix a mistyped odometer
    # on the spot, and "needs checking" without a reason is unactionable.
    flag_details: list[str] = []


class RevisionOut(BaseModel):
    revision: int
    change_type: ChangeType
    changed_at: datetime
    changed_by: str | None
    reason: str | None
    snapshot: dict


def _snapshot(fill: FuelFill) -> dict:
    return {
        "truck_id": str(fill.truck_id),
        "driver_id": str(fill.driver_id) if fill.driver_id else None,
        "filled_at": fill.filled_at.isoformat() if fill.filled_at else None,
        "liters": float(fill.liters),
        "odometer_km": fill.odometer_km,
        "is_full_tank": fill.is_full_tank,
        "price_per_liter": (
            float(fill.price_per_liter) if fill.price_per_liter is not None else None
        ),
        "notes": fill.notes,
        "odometer_photo_path": fill.odometer_photo_path,
    }


def _record(
    db: AsyncSession, fill: FuelFill, change: ChangeType, user: User, reason: str | None
) -> None:
    """Append the fill's current state to its history. Never updates."""
    db.add(FillRevision(
        fill_id=fill.id,
        revision=fill.revision,
        change_type=change,
        snapshot=json.dumps(_snapshot(fill)),
        reason=reason,
        changed_by_id=user.id,
    ))


async def _decorate(db: AsyncSession, fills: list[FuelFill]) -> list[FillOut]:
    """Attach each fill's segment maths and its worst open flag.

    Segments are rebuilt per truck rather than stored, so this view can
    never drift from what the detector actually saw.
    """
    truck_ids = {f.truck_id for f in fills}

    seg_by_fill = {}
    for tid in truck_ids:
        for seg in await build_segments(db, tid):
            seg_by_fill[seg.fill.id] = seg

    baselines = {
        b.truck_id: b for b in (await db.execute(select(TruckBaseline))).scalars()
    }

    flags: dict[UUID, AnomalySeverity] = {}
    details: dict[UUID, list[str]] = {}
    for a in (await db.execute(select(Anomaly))).scalars():
        if a.fill_id is None:
            continue
        # investigate outranks review when a fill trips several rules.
        if a.severity == AnomalySeverity.investigate or a.fill_id not in flags:
            flags[a.fill_id] = a.severity
        details.setdefault(a.fill_id, []).append(a.detail)

    out: list[FillOut] = []
    for f in fills:
        seg = seg_by_fill.get(f.id)
        baseline = baselines.get(f.truck_id)
        median = float(baseline.median_l_per_100km) if baseline else None

        row = FillOut(
            id=str(f.id), truck_id=str(f.truck_id), truck_plate=f.truck.plate,
            driver_id=str(f.driver_id) if f.driver_id else None,
            driver_name=f.driver.full_name if f.driver else None,
            filled_at=f.filled_at, liters=float(f.liters), odometer_km=f.odometer_km,
            is_full_tank=f.is_full_tank,
            price_per_liter=float(f.price_per_liter) if f.price_per_liter is not None else None,
            cost=f.cost, source=f.source, notes=f.notes,
            has_photo=bool(f.odometer_photo_path), revision=f.revision,
            deleted_at=f.deleted_at,
            expected_l_per_100km=median, flag=flags.get(f.id),
            flag_details=details.get(f.id, []),
        )
        if seg is not None:
            row.distance_km = seg.distance_km
            row.l_per_100km = seg.l_per_100km
            row.logged_trip_km = seg.logged_trip_km
            row.unaccounted_km = seg.unaccounted_km
            row.idle_liters = seg.idle_liters
            if median:
                row.expected_liters = median * seg.distance_km / 100 + seg.idle_liters
                row.deviation_pct = (seg.adjusted_l_per_100km - median) / median * 100
        out.append(row)
    return out


@router.get("", response_model=list[FillOut])
async def list_fills(
    db: AsyncSession = Depends(get_db),
    truck_id: UUID | None = None,
    driver_id: UUID | None = None,
    include_deleted: bool = False,
    limit: int = Query(200, le=1000),
):
    stmt = select(FuelFill).order_by(FuelFill.filled_at.desc()).limit(limit)
    if not include_deleted:
        stmt = stmt.where(FuelFill.deleted_at.is_(None))
    if truck_id:
        stmt = stmt.where(FuelFill.truck_id == truck_id)
    if driver_id:
        stmt = stmt.where(FuelFill.driver_id == driver_id)
    fills = list((await db.execute(stmt)).scalars())
    return await _decorate(db, fills)


@router.post("", response_model=FillOut, dependencies=[Depends(can_edit)])
async def create_fill(
    payload: FillIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    truck = (
        await db.execute(select(Truck).where(Truck.id == payload.truck_id))
    ).scalar_one_or_none()
    if not truck:
        raise HTTPException(status_code=404, detail="Truck not found")

    fill = FuelFill(
        truck_id=payload.truck_id,
        driver_id=payload.driver_id,
        filled_at=payload.filled_at,
        liters=payload.liters,
        odometer_km=payload.odometer_km,
        is_full_tank=payload.is_full_tank,
        price_per_liter=payload.price_per_liter,
        notes=payload.notes,
        source=FillSource.manual,
        recorded_by_id=user.id,
        revision=1,
    )
    db.add(fill)
    await db.commit()
    await db.refresh(fill)

    _record(db, fill, ChangeType.created, user, payload.reason)
    await db.commit()

    raised = await recompute_truck(db, fill.truck_id)
    await notify.alert_new_flags(raised)
    return (await _decorate(db, [fill]))[0]


@router.put("/{fill_id}", response_model=FillOut, dependencies=[Depends(can_edit)])
async def update_fill(
    fill_id: UUID,
    payload: FillIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    fill = (
        await db.execute(select(FuelFill).where(FuelFill.id == fill_id))
    ).scalar_one_or_none()
    if not fill:
        raise HTTPException(status_code=404, detail="Fill not found")
    if fill.deleted_at is not None:
        raise HTTPException(status_code=409, detail="This fill was removed; restore it first")
    if not payload.reason:
        # Editing a recorded measurement is exactly the moment that needs
        # a reason attached, so it is required rather than optional here.
        raise HTTPException(
            status_code=422, detail="Say why this fill is being corrected"
        )

    fill.truck_id = payload.truck_id
    fill.driver_id = payload.driver_id
    fill.filled_at = payload.filled_at
    fill.liters = payload.liters
    fill.odometer_km = payload.odometer_km
    fill.is_full_tank = payload.is_full_tank
    fill.price_per_liter = payload.price_per_liter
    fill.notes = payload.notes
    fill.revision += 1
    _record(db, fill, ChangeType.updated, user, payload.reason)
    await db.commit()
    await db.refresh(fill)

    raised = await recompute_truck(db, fill.truck_id)
    await notify.alert_new_flags(raised)
    return (await _decorate(db, [fill]))[0]


@router.delete("/{fill_id}", dependencies=[Depends(can_edit)])
async def delete_fill(
    fill_id: UUID,
    reason: str | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Soft delete. The row stays, the maths stops counting it.

    Hard-deleting would let an inconvenient measurement disappear without
    trace, which is precisely what this app exists to prevent.
    """
    fill = (
        await db.execute(select(FuelFill).where(FuelFill.id == fill_id))
    ).scalar_one_or_none()
    if not fill:
        raise HTTPException(status_code=404, detail="Fill not found")

    fill.deleted_at = datetime.now(timezone.utc)
    fill.deleted_by_id = user.id
    fill.revision += 1
    _record(db, fill, ChangeType.deleted, user, reason)
    # Flags derived from a fill that no longer counts go with it.
    await db.execute(Anomaly.__table__.delete().where(Anomaly.fill_id == fill_id))
    await db.commit()

    await recompute_truck(db, fill.truck_id)
    return {"status": "deleted", "recoverable": True}


@router.post("/{fill_id}/restore", dependencies=[Depends(can_edit)])
async def restore_fill(
    fill_id: UUID,
    reason: str | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    fill = (
        await db.execute(select(FuelFill).where(FuelFill.id == fill_id))
    ).scalar_one_or_none()
    if not fill:
        raise HTTPException(status_code=404, detail="Fill not found")

    fill.deleted_at = None
    fill.deleted_by_id = None
    fill.revision += 1
    _record(db, fill, ChangeType.restored, user, reason)
    await db.commit()

    raised = await recompute_truck(db, fill.truck_id)
    await notify.alert_new_flags(raised)
    return {"status": "restored"}


class OdometerIn(BaseModel):
    odometer_km: int = Field(ge=0)
    note: str | None = None


@router.patch("/{fill_id}/odometer", response_model=FillOut, dependencies=[Depends(can_edit)])
async def set_odometer(
    fill_id: UUID,
    payload: OdometerIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Supply the kilometre reading a pump-fed fill arrived without.

    Kept separate from the full edit, which demands a reason for changing
    a recorded measurement. Filling in a blank isn't a correction — there
    was nothing there to correct — so it needs no justification, only the
    same revision trail as everything else.
    """
    fill = (
        await db.execute(select(FuelFill).where(FuelFill.id == fill_id))
    ).scalar_one_or_none()
    if not fill:
        raise HTTPException(status_code=404, detail="Fill not found")
    if fill.odometer_km is not None:
        raise HTTPException(
            status_code=409,
            detail="This fill already has an odometer reading; edit it instead",
        )

    fill.odometer_km = payload.odometer_km
    fill.revision += 1
    _record(db, fill, ChangeType.updated, user, payload.note or "Odometer supplied")
    await db.commit()
    await db.refresh(fill)

    # The reading is what makes consumption computable, so this is the
    # moment the fill actually becomes analysable.
    raised = await recompute_truck(db, fill.truck_id)
    await notify.alert_new_flags(raised)
    return (await _decorate(db, [fill]))[0]


@router.get("/{fill_id}/history", response_model=list[RevisionOut])
async def fill_history(fill_id: UUID, db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(FillRevision)
            .where(FillRevision.fill_id == fill_id)
            .order_by(FillRevision.revision)
        )
    ).scalars()
    return [
        RevisionOut(
            revision=r.revision,
            change_type=r.change_type,
            changed_at=r.changed_at,
            changed_by=(
                r.changed_by.full_name or r.changed_by.email if r.changed_by else None
            ),
            reason=r.reason,
            snapshot=json.loads(r.snapshot),
        )
        for r in rows
    ]


# ── Odometer photo ───────────────────────────────────────────────

@router.post("/{fill_id}/photo", response_model=FillOut, dependencies=[Depends(can_edit)])
async def upload_photo(
    fill_id: UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    fill = (
        await db.execute(select(FuelFill).where(FuelFill.id == fill_id))
    ).scalar_one_or_none()
    if not fill:
        raise HTTPException(status_code=404, detail="Fill not found")
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail="Photo must be a JPEG, PNG or WebP image")

    data = await file.read()
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(
            status_code=413, detail=f"Photo must be under {settings.MAX_UPLOAD_MB} MB"
        )

    suffix = Path(file.filename or "photo.jpg").suffix or ".jpg"
    path = UPLOAD_DIR / f"{fill_id}-{uuidlib.uuid4().hex[:8]}{suffix}"
    path.write_bytes(data)

    fill.odometer_photo_path = str(path)
    fill.revision += 1
    _record(db, fill, ChangeType.updated, user, "Odometer photo attached")
    await db.commit()
    await db.refresh(fill)
    return (await _decorate(db, [fill]))[0]


@router.get("/{fill_id}/photo")
async def get_photo(fill_id: UUID, db: AsyncSession = Depends(get_db)):
    fill = (
        await db.execute(select(FuelFill).where(FuelFill.id == fill_id))
    ).scalar_one_or_none()
    if not fill or not fill.odometer_photo_path:
        raise HTTPException(status_code=404, detail="No photo for this fill")
    path = Path(fill.odometer_photo_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Photo file is missing from disk")
    return FileResponse(path)
