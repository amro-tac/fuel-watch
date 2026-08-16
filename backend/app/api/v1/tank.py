from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import notify
from app.analytics import _aware, live_fills, recompute_tank
from app.config import settings
from app.database import get_db
from app.deps import get_current_user, require_role
from app.models.tank import DipMethod, TankDelivery, TankDip
from app.models.user import User, UserRole

router = APIRouter(prefix="/tank", tags=["tank"], dependencies=[Depends(get_current_user)])

can_edit = require_role(UserRole.manager)


class DeliveryIn(BaseModel):
    delivered_at: datetime
    liters: float = Field(gt=0)
    supplier: str | None = None
    invoice_no: str | None = None
    price_per_liter: float | None = Field(default=None, ge=0)
    notes: str | None = None


class DeliveryOut(DeliveryIn):
    id: str
    cost: float | None


class DipIn(BaseModel):
    measured_at: datetime
    liters: float = Field(ge=0)
    method: DipMethod = DipMethod.dipstick
    notes: str | None = None


class DipOut(DipIn):
    id: str


class WindowOut(BaseModel):
    """One reconciliation window, bracketed by two dips."""

    opened_at: datetime
    closed_at: datetime
    opening_liters: float
    delivered_liters: float
    dispensed_liters: float
    expected_closing: float
    actual_closing: float
    variance_liters: float
    variance_pct: float
    is_shortfall: bool
    # True only past the tolerance band. A dipstick against a curved tank
    # is never exact, and a few litres either way is measurement, not
    # loss — calling it loss would put a number on nothing.
    is_flagged: bool


class TankOut(BaseModel):
    currency: str
    period_days: int
    current_level: float | None
    last_dip_at: datetime | None
    delivered_liters: float
    delivered_cost: float
    dispensed_liters: float
    # Loss inside the yard: the part of the shortfall no truck explains.
    unreconciled_liters: float
    unreconciled_cost: float
    windows: list[WindowOut]
    deliveries: list[DeliveryOut]
    dips: list[DipOut]


def _delivery_out(d: TankDelivery) -> DeliveryOut:
    return DeliveryOut(
        id=str(d.id), delivered_at=d.delivered_at, liters=float(d.liters),
        supplier=d.supplier, invoice_no=d.invoice_no,
        price_per_liter=float(d.price_per_liter) if d.price_per_liter is not None else None,
        notes=d.notes, cost=d.cost,
    )


def _dip_out(d: TankDip) -> DipOut:
    return DipOut(
        id=str(d.id), measured_at=d.measured_at, liters=float(d.liters),
        method=d.method, notes=d.notes,
    )


@router.get("", response_model=TankOut)
async def tank_overview(db: AsyncSession = Depends(get_db), days: int = Query(90, ge=7, le=365)):
    since = datetime.now(timezone.utc) - timedelta(days=days)

    all_deliveries = list(
        (
            await db.execute(select(TankDelivery).order_by(TankDelivery.delivered_at.desc()))
        ).scalars()
    )
    deliveries = [d for d in all_deliveries if _aware(d.delivered_at) >= since]
    all_dips = list(
        (await db.execute(select(TankDip).order_by(TankDip.measured_at))).scalars()
    )
    dips = [d for d in all_dips if _aware(d.measured_at) >= since]
    fills = list((await db.execute(live_fills())).scalars())

    windows: list[WindowOut] = []
    unreconciled = 0.0
    for prev, curr in zip(all_dips, all_dips[1:]):
        start, end = _aware(prev.measured_at), _aware(curr.measured_at)
        if end < since:
            continue
        delivered = sum(
            float(d.liters) for d in all_deliveries if start < _aware(d.delivered_at) <= end
        )
        dispensed = sum(
            float(f.liters) for f in fills if start < _aware(f.filled_at) <= end
        )
        expected = float(prev.liters) + delivered - dispensed
        actual = float(curr.liters)
        variance = actual - expected
        throughput = max(delivered, dispensed, 1.0)
        variance_pct = abs(variance) / throughput * 100
        flagged = (
            abs(variance) >= settings.TANK_VARIANCE_ABS_L
            and variance_pct >= settings.TANK_VARIANCE_PCT
        )
        windows.append(WindowOut(
            opened_at=start, closed_at=end,
            opening_liters=float(prev.liters),
            delivered_liters=delivered, dispensed_liters=dispensed,
            expected_closing=round(expected, 1), actual_closing=actual,
            variance_liters=round(variance, 1),
            variance_pct=round(variance_pct, 2),
            is_shortfall=variance < 0,
            is_flagged=flagged,
        ))
        if variance < 0 and flagged:
            unreconciled += -variance

    # Price the loss from what the diesel actually cost to buy.
    priced = [d for d in deliveries if d.price_per_liter is not None]
    avg_price = (
        sum(float(d.price_per_liter) for d in priced) / len(priced) if priced else 0.0
    )

    return TankOut(
        currency=settings.CURRENCY,
        period_days=days,
        current_level=float(all_dips[-1].liters) if all_dips else None,
        last_dip_at=all_dips[-1].measured_at if all_dips else None,
        delivered_liters=round(sum(float(d.liters) for d in deliveries), 1),
        delivered_cost=round(sum(d.cost or 0 for d in deliveries), 2),
        dispensed_liters=round(
            sum(float(f.liters) for f in fills if _aware(f.filled_at) >= since), 1
        ),
        unreconciled_liters=round(unreconciled, 1),
        unreconciled_cost=round(unreconciled * avg_price, 2),
        windows=list(reversed(windows)),
        deliveries=[_delivery_out(d) for d in deliveries],
        dips=[_dip_out(d) for d in reversed(dips)],
    )


@router.post("/deliveries", response_model=DeliveryOut, dependencies=[Depends(can_edit)])
async def create_delivery(
    payload: DeliveryIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = TankDelivery(**payload.model_dump(), recorded_by_id=user.id)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    raised = await recompute_tank(db)
    await notify.alert_new_flags(raised)
    return _delivery_out(row)


@router.delete("/deliveries/{delivery_id}", dependencies=[Depends(can_edit)])
async def delete_delivery(delivery_id: UUID, db: AsyncSession = Depends(get_db)):
    row = (
        await db.execute(select(TankDelivery).where(TankDelivery.id == delivery_id))
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Delivery not found")
    await db.delete(row)
    await db.commit()
    await recompute_tank(db)
    return {"status": "deleted"}


@router.post("/dips", response_model=DipOut, dependencies=[Depends(can_edit)])
async def create_dip(
    payload: DipIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = TankDip(**payload.model_dump(), recorded_by_id=user.id)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    raised = await recompute_tank(db)
    await notify.alert_new_flags(raised)
    return _dip_out(row)


@router.delete("/dips/{dip_id}", dependencies=[Depends(can_edit)])
async def delete_dip(dip_id: UUID, db: AsyncSession = Depends(get_db)):
    row = (await db.execute(select(TankDip).where(TankDip.id == dip_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Dip not found")
    await db.delete(row)
    await db.commit()
    await recompute_tank(db)
    return {"status": "deleted"}
