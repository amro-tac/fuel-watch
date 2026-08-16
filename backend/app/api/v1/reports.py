"""Route economics and the per-driver scorecard.

Both answer questions a fuel ledger alone can't: what a run actually
costs to operate, and how one driver compares with the yard over a
period — the latter framed as a document someone can be shown, not a
verdict delivered about them.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics import _aware, build_segments
from app.config import settings
from app.database import get_db
from app.deps import get_current_user
from app.models.fleet import Driver, Truck
from app.models.fuel import Anomaly, AnomalySeverity, AnomalyStatus, TruckBaseline
from app.models.route import Route
from app.models.trip import Trip

router = APIRouter(tags=["reports"], dependencies=[Depends(get_current_user)])


# ── Route economics ──────────────────────────────────────────────

class RouteCostRow(BaseModel):
    route_id: str
    name_en: str
    name_ar: str | None
    distance_km: float
    trips: int
    total_km: float
    liters: float
    cost: float
    cost_per_km: float | None
    cost_per_trip: float | None
    delay_hours: float


class RouteCostOut(BaseModel):
    currency: str
    period_days: int
    rows: list[RouteCostRow]


@router.get("/reports/routes", response_model=RouteCostOut)
async def route_costs(db: AsyncSession = Depends(get_db), days: int = Query(90, ge=7, le=365)):
    """Fuel cost per route.

    A trip has no litres of its own — diesel is measured between fills,
    not per journey. So each segment's litres and cost are shared out
    across the trips inside it in proportion to their distance. That is
    an allocation, not a measurement, and it's only fair because every
    trip in a segment ran on the same tank.
    """
    since = datetime.now(timezone.utc) - timedelta(days=days)
    routes = {r.id: r for r in (await db.execute(select(Route))).scalars()}
    trucks = list((await db.execute(select(Truck))).scalars())
    trips = list((await db.execute(select(Trip))).scalars())

    acc: dict[UUID, dict] = defaultdict(
        lambda: {"trips": 0, "km": 0.0, "liters": 0.0, "cost": 0.0, "delay": 0.0}
    )

    for truck in trucks:
        for seg in await build_segments(db, truck.id):
            if seg.ended_at < since:
                continue
            window = [
                t
                for t in trips
                if t.truck_id == truck.id
                and seg.started_at < _aware(t.started_at) <= seg.ended_at
                and t.route_id is not None
            ]
            share_base = sum(float(t.distance_km) for t in window)
            if share_base <= 0:
                continue
            price = seg.fill.price_per_liter
            for t in window:
                share = float(t.distance_km) / share_base
                row = acc[t.route_id]
                row["trips"] += 1
                row["km"] += float(t.distance_km)
                row["liters"] += seg.liters * share
                row["delay"] += (t.delay_minutes or 0) / 60
                if price is not None:
                    row["cost"] += seg.liters * share * float(price)

    rows = []
    for route_id, v in acc.items():
        route = routes.get(route_id)
        if route is None:
            continue
        rows.append(RouteCostRow(
            route_id=str(route_id), name_en=route.name_en, name_ar=route.name_ar,
            distance_km=route.effective_km, trips=v["trips"],
            total_km=round(v["km"], 1), liters=round(v["liters"], 1),
            cost=round(v["cost"], 2),
            cost_per_km=round(v["cost"] / v["km"], 2) if v["km"] else None,
            cost_per_trip=round(v["cost"] / v["trips"], 2) if v["trips"] else None,
            delay_hours=round(v["delay"], 1),
        ))
    rows.sort(key=lambda r: -r.cost)
    return RouteCostOut(currency=settings.CURRENCY, period_days=days, rows=rows)


# ── Driver scorecard ─────────────────────────────────────────────

class ScorecardFlag(BaseModel):
    kind: str
    severity: AnomalySeverity
    status: AnomalyStatus
    occurred_at: datetime
    truck_plate: str | None
    excess_liters: float | None
    detail: str
    resolution_note: str | None


class ScorecardMonth(BaseModel):
    month: str
    liters: float
    km: float
    l_per_100km: float | None


class ScorecardOut(BaseModel):
    driver_id: str
    full_name: str
    currency: str
    period_days: int
    generated_at: datetime

    fills: int
    liters: float
    km: float
    cost: float
    l_per_100km: float | None
    # The comparison that matters: this driver against the same trucks
    # driven by everyone else, not against a fleet-wide number that an
    # Isuzu box van and a 26-tonne MAN both dilute.
    peer_l_per_100km: float | None
    vs_peer_pct: float | None
    unaccounted_km: float
    delay_hours: float

    open_flags: int
    confirmed_flags: int
    cleared_flags: int
    excess_liters: float

    months: list[ScorecardMonth]
    flags: list[ScorecardFlag]


@router.get("/reports/drivers/{driver_id}/scorecard", response_model=ScorecardOut)
async def driver_scorecard(
    driver_id: UUID, db: AsyncSession = Depends(get_db), days: int = Query(90, ge=7, le=365)
):
    since = datetime.now(timezone.utc) - timedelta(days=days)

    driver = (
        await db.execute(select(Driver).where(Driver.id == driver_id))
    ).scalar_one_or_none()
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")

    trucks = list((await db.execute(select(Truck))).scalars())
    baselines = {b.truck_id: b for b in (await db.execute(select(TruckBaseline))).scalars()}
    trips = list((await db.execute(select(Trip))).scalars())

    liters = km = cost = unaccounted = delay_hours = 0.0
    fills = 0
    months: dict[str, dict] = defaultdict(lambda: {"liters": 0.0, "km": 0.0})
    # Weighted peer expectation: for every km this driver covered in a
    # given truck, what that truck normally takes.
    peer_expected_liters = 0.0

    for truck in trucks:
        baseline = baselines.get(truck.id)
        for seg in await build_segments(db, truck.id):
            if seg.ended_at < since or seg.fill.driver_id != driver_id:
                continue
            fills += 1
            liters += seg.liters
            km += seg.distance_km
            unaccounted += max(seg.unaccounted_km, 0.0)
            if seg.fill.price_per_liter is not None:
                cost += seg.liters * float(seg.fill.price_per_liter)
            if baseline:
                # Idle must be in the peer figure too. Comparing this
                # driver's raw litres against a moving-only expectation
                # would penalise exactly the person who spent longest in
                # a checkpoint queue — the fault the idle allowance
                # exists to prevent.
                peer_expected_liters += (
                    float(baseline.median_l_per_100km) * seg.distance_km / 100
                    + seg.idle_liters
                )

            bucket = months[seg.ended_at.strftime("%Y-%m")]
            bucket["liters"] += seg.liters
            bucket["km"] += seg.distance_km

            delay_hours += sum(
                (t.delay_minutes or 0)
                for t in trips
                if t.truck_id == truck.id
                and seg.started_at < _aware(t.started_at) <= seg.ended_at
            ) / 60

    anomalies = [
        a
        for a in (
            await db.execute(select(Anomaly).where(Anomaly.driver_id == driver_id))
        ).scalars()
        if _aware(a.occurred_at) >= since
    ]

    rate = liters / km * 100 if km else None
    peer_rate = peer_expected_liters / km * 100 if km else None

    return ScorecardOut(
        driver_id=str(driver_id), full_name=driver.full_name,
        currency=settings.CURRENCY, period_days=days,
        generated_at=datetime.now(timezone.utc),
        fills=fills, liters=round(liters, 1), km=round(km, 1), cost=round(cost, 2),
        l_per_100km=round(rate, 1) if rate else None,
        peer_l_per_100km=round(peer_rate, 1) if peer_rate else None,
        vs_peer_pct=(
            round((rate - peer_rate) / peer_rate * 100, 1)
            if rate and peer_rate
            else None
        ),
        unaccounted_km=round(unaccounted, 1),
        delay_hours=round(delay_hours, 1),
        open_flags=sum(1 for a in anomalies if a.status == AnomalyStatus.open),
        confirmed_flags=sum(1 for a in anomalies if a.status == AnomalyStatus.confirmed),
        cleared_flags=sum(1 for a in anomalies if a.status == AnomalyStatus.cleared),
        excess_liters=round(
            sum(
                float(a.excess_liters or 0)
                for a in anomalies
                if a.status != AnomalyStatus.cleared
            ),
            1,
        ),
        months=[
            ScorecardMonth(
                month=m,
                liters=round(v["liters"], 1),
                km=round(v["km"], 1),
                l_per_100km=round(v["liters"] / v["km"] * 100, 1) if v["km"] else None,
            )
            for m, v in sorted(months.items())
        ],
        flags=[
            ScorecardFlag(
                kind=a.kind.value, severity=a.severity, status=a.status,
                occurred_at=a.occurred_at,
                truck_plate=a.truck.plate if a.truck else None,
                excess_liters=float(a.excess_liters) if a.excess_liters else None,
                detail=a.detail, resolution_note=a.resolution_note,
            )
            for a in sorted(anomalies, key=lambda a: a.occurred_at, reverse=True)
        ],
    )
