from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.deps import get_current_user, require_role
from app.models.fuel import (
    DATA_QUALITY_KINDS, MAINTENANCE_KINDS,
    Anomaly, AnomalyKind, AnomalySeverity, AnomalyStatus, FuelFill,
)
from app.models.user import User, UserRole

router = APIRouter(
    prefix="/anomalies", tags=["anomalies"], dependencies=[Depends(get_current_user)]
)

can_edit = require_role(UserRole.manager)


def category_of(kind: AnomalyKind) -> str:
    if kind in MAINTENANCE_KINDS:
        return "maintenance"
    if kind in DATA_QUALITY_KINDS:
        return "data"
    if kind == AnomalyKind.tank_shortfall:
        return "yard"
    return "misuse"


class AnomalyOut(BaseModel):
    id: str
    kind: AnomalyKind
    severity: AnomalySeverity
    status: AnomalyStatus
    # Which list this belongs in. A drifting truck is a workshop job, a
    # bad odometer entry is a data problem, and neither is an accusation
    # — mixing them into one queue is how a monitoring tool gets a
    # reputation for crying wolf.
    category: str
    truck_id: str | None
    truck_plate: str | None
    driver_id: str | None
    driver_name: str | None
    fill_id: str | None
    occurred_at: datetime
    expected_value: float | None
    actual_value: float | None
    deviation_pct: float | None
    z_score: float | None
    excess_liters: float | None
    detail: str
    resolution_note: str | None
    resolved_at: datetime | None

    @classmethod
    def build(cls, a: Anomaly) -> "AnomalyOut":
        return cls(
            id=str(a.id), kind=a.kind, severity=a.severity, status=a.status,
            category=category_of(a.kind),
            truck_id=str(a.truck_id) if a.truck_id else None,
            truck_plate=a.truck.plate if a.truck else None,
            driver_id=str(a.driver_id) if a.driver_id else None,
            driver_name=a.driver.full_name if a.driver else None,
            fill_id=str(a.fill_id) if a.fill_id else None,
            occurred_at=a.occurred_at,
            expected_value=float(a.expected_value) if a.expected_value is not None else None,
            actual_value=float(a.actual_value) if a.actual_value is not None else None,
            deviation_pct=float(a.deviation_pct) if a.deviation_pct is not None else None,
            z_score=float(a.z_score) if a.z_score is not None else None,
            excess_liters=float(a.excess_liters) if a.excess_liters is not None else None,
            detail=a.detail, resolution_note=a.resolution_note, resolved_at=a.resolved_at,
        )


class ResolveIn(BaseModel):
    # `confirmed` also removes the fill from the truck's baseline, so a
    # repeated loss can't slowly become that truck's "normal".
    status: AnomalyStatus
    resolution_note: str | None = None


class ContextOut(BaseModel):
    """Everything a manager needs to judge a flag without leaving the row."""

    anomaly: AnomalyOut
    liters: float | None
    odometer_km: int | None
    prev_odometer_km: int | None
    distance_km: float | None
    filled_at: datetime | None


@router.get("", response_model=list[AnomalyOut])
async def list_anomalies(
    db: AsyncSession = Depends(get_db),
    status_filter: AnomalyStatus | None = Query(default=None, alias="status"),
    category: str | None = None,
    truck_id: UUID | None = None,
    limit: int = Query(200, le=1000),
):
    stmt = select(Anomaly).order_by(Anomaly.occurred_at.desc()).limit(limit)
    if status_filter:
        stmt = stmt.where(Anomaly.status == status_filter)
    if truck_id:
        stmt = stmt.where(Anomaly.truck_id == truck_id)
    rows = list((await db.execute(stmt)).scalars())
    if category:
        rows = [a for a in rows if category_of(a.kind) == category]
    # Worst first — a manager's morning should start at the top of the list.
    rows.sort(
        key=lambda a: (
            a.severity != AnomalySeverity.investigate,
            -(float(a.excess_liters) if a.excess_liters else 0),
        )
    )
    return [AnomalyOut.build(a) for a in rows]


@router.get("/{anomaly_id}/context", response_model=ContextOut)
async def anomaly_context(anomaly_id: UUID, db: AsyncSession = Depends(get_db)):
    anomaly = (
        await db.execute(select(Anomaly).where(Anomaly.id == anomaly_id))
    ).scalar_one_or_none()
    if not anomaly:
        raise HTTPException(status_code=404, detail="Anomaly not found")

    out = ContextOut(
        anomaly=AnomalyOut.build(anomaly),
        liters=None, odometer_km=None, prev_odometer_km=None,
        distance_km=None, filled_at=None,
    )
    if anomaly.fill_id:
        fill = (
            await db.execute(select(FuelFill).where(FuelFill.id == anomaly.fill_id))
        ).scalar_one_or_none()
        if fill:
            out.liters = float(fill.liters)
            out.odometer_km = fill.odometer_km
            out.filled_at = fill.filled_at
            prev = (
                await db.execute(
                    select(FuelFill)
                    .where(
                        FuelFill.truck_id == fill.truck_id,
                        FuelFill.filled_at < fill.filled_at,
                    )
                    .order_by(FuelFill.filled_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            if prev:
                out.prev_odometer_km = prev.odometer_km
                if prev.odometer_km is not None and fill.odometer_km is not None:
                    out.distance_km = float(fill.odometer_km - prev.odometer_km)
    return out


@router.post("/{anomaly_id}/resolve", response_model=AnomalyOut, dependencies=[Depends(can_edit)])
async def resolve(
    anomaly_id: UUID,
    payload: ResolveIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    anomaly = (
        await db.execute(select(Anomaly).where(Anomaly.id == anomaly_id))
    ).scalar_one_or_none()
    if not anomaly:
        raise HTTPException(status_code=404, detail="Anomaly not found")

    anomaly.status = payload.status
    anomaly.resolution_note = payload.resolution_note
    if payload.status == AnomalyStatus.open:
        anomaly.resolved_at = None
        anomaly.resolved_by_id = None
    else:
        anomaly.resolved_at = datetime.now(timezone.utc)
        anomaly.resolved_by_id = user.id
    await db.commit()

    if payload.status == AnomalyStatus.confirmed and anomaly.truck_id is not None:
        # Confirming changes which segments teach the baseline, so the
        # truck's normal has to be re-derived.
        from app.analytics import recompute_truck
        await recompute_truck(db, anomaly.truck_id)
        anomaly = (
            await db.execute(select(Anomaly).where(Anomaly.id == anomaly_id))
        ).scalar_one_or_none()
        if anomaly is None:
            raise HTTPException(
                status_code=409,
                detail="The corrected data no longer produces this flag",
            )

    return AnomalyOut.build(anomaly)
