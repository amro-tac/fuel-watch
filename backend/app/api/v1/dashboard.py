from collections import defaultdict
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics import _aware, build_segments, recompute_all
from app.api.v1.anomalies import category_of
from app.config import settings
from app.database import get_db
from app.deps import get_current_user, require_role
from app.models.fleet import Driver, Truck
from app.models.fuel import Anomaly, AnomalySeverity, AnomalyStatus, TruckBaseline
from app.models.user import UserRole

router = APIRouter(prefix="/dashboard", tags=["dashboard"], dependencies=[Depends(get_current_user)])


class TruckRow(BaseModel):
    id: str
    plate: str
    label: str | None
    baseline_l_per_100km: float | None
    baseline_is_learned: bool
    latest_l_per_100km: float | None
    deviation_pct: float | None
    fills: int
    liters: float
    cost: float
    km: float
    unaccounted_km: float
    open_flags: int


class DriverRow(BaseModel):
    id: str
    full_name: str
    fills: int
    liters: float
    km: float
    l_per_100km: float | None
    unaccounted_km: float
    excess_liters: float
    open_flags: int


class TrendPoint(BaseModel):
    week_start: str
    l_per_100km: float
    liters: float
    km: float


class DashboardOut(BaseModel):
    currency: str
    period_days: int
    # Whether the automated feeds are live. Drives the pump lamp in the
    # sidebar — the app is honest about which numbers are machine-measured.
    pump_feed_live: bool
    gps_live: bool

    # The hero figure: litres the trip record can't explain.
    unexplained_liters: float
    unexplained_cost: float

    total_liters: float
    total_cost: float
    total_km: float
    fleet_l_per_100km: float | None
    prev_fleet_l_per_100km: float | None

    open_review: int
    open_investigate: int
    # Kept out of the misuse counts above so a workshop job or a typo
    # never inflates the number that reads as "someone took diesel".
    open_maintenance: int
    open_data: int
    open_yard: int
    tank_shortfall_liters: float

    trend: list[TrendPoint]
    trucks: list[TruckRow]
    drivers: list[DriverRow]


def _excess_by_fill(anomalies: list[Anomaly]) -> dict[UUID, float]:
    """Worst excess per fill.

    One fill can trip both over-consumption and unaccounted-distance for
    the same underlying diesel; summing them would double-count the loss,
    so the larger of the two stands for it.
    """
    worst: dict[UUID, float] = {}
    for a in anomalies:
        if a.fill_id is None or a.excess_liters is None:
            continue
        if a.status == AnomalyStatus.cleared:
            continue  # a human checked it and it was innocent
        excess = float(a.excess_liters)
        if excess > worst.get(a.fill_id, 0):
            worst[a.fill_id] = excess
    return worst


@router.get("", response_model=DashboardOut)
async def dashboard(db: AsyncSession = Depends(get_db), days: int = Query(90, ge=7, le=365)):
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    prev_since = since - timedelta(days=days)

    trucks = list((await db.execute(select(Truck))).scalars())
    drivers = {d.id: d for d in (await db.execute(select(Driver))).scalars()}
    baselines = {b.truck_id: b for b in (await db.execute(select(TruckBaseline))).scalars()}
    anomalies = list((await db.execute(select(Anomaly))).scalars())

    excess_by_fill = _excess_by_fill(anomalies)
    open_flags_by_truck: dict[UUID, int] = defaultdict(int)
    open_flags_by_driver: dict[UUID, int] = defaultdict(int)
    open_review = open_investigate = 0
    open_maintenance = open_data = open_yard = 0
    tank_shortfall_liters = 0.0
    for a in anomalies:
        if a.status != AnomalyStatus.open or _aware(a.occurred_at) < since:
            continue
        category = category_of(a.kind)
        if category == "maintenance":
            open_maintenance += 1
        elif category == "data":
            open_data += 1
        elif category == "yard":
            open_yard += 1
            tank_shortfall_liters += float(a.excess_liters or 0)
        else:
            if a.severity == AnomalySeverity.investigate:
                open_investigate += 1
            else:
                open_review += 1

        if a.truck_id:
            open_flags_by_truck[a.truck_id] += 1
        if a.driver_id:
            open_flags_by_driver[a.driver_id] += 1

    # Segments are the unit of analysis everywhere: they carry both the
    # litres and the distance those litres bought.
    truck_rows: list[TruckRow] = []
    driver_acc: dict[UUID, dict] = defaultdict(
        lambda: {"fills": 0, "liters": 0.0, "km": 0.0, "unaccounted": 0.0, "excess": 0.0}
    )
    week_acc: dict[str, dict] = defaultdict(lambda: {"liters": 0.0, "km": 0.0})

    total_liters = total_cost = total_km = 0.0
    prev_liters = prev_km = 0.0
    unexplained_liters = unexplained_cost = 0.0

    for truck in trucks:
        segments = await build_segments(db, truck.id)
        baseline = baselines.get(truck.id)

        t_liters = t_km = t_cost = t_unaccounted = 0.0
        t_fills = 0
        latest_rate: float | None = None

        for seg in segments:
            when = seg.ended_at
            if when < prev_since:
                continue
            if when < since:
                prev_liters += seg.liters
                prev_km += seg.distance_km
                continue

            t_fills += 1
            t_liters += seg.liters
            t_km += seg.distance_km
            t_unaccounted += max(seg.unaccounted_km, 0.0)
            price = seg.fill.price_per_liter
            if price is not None:
                t_cost += seg.liters * float(price)
            latest_rate = seg.l_per_100km

            week = (when - timedelta(days=when.weekday())).date().isoformat()
            week_acc[week]["liters"] += seg.liters
            week_acc[week]["km"] += seg.distance_km

            # A pump-fed fill may carry no driver; its litres still count
            # toward the truck and the fleet, just not toward a person.
            if seg.fill.driver_id is None:
                continue
            d = driver_acc[seg.fill.driver_id]
            d["fills"] += 1
            d["liters"] += seg.liters
            d["km"] += seg.distance_km
            d["unaccounted"] += max(seg.unaccounted_km, 0.0)

            excess = excess_by_fill.get(seg.fill.id, 0.0)
            if excess:
                d["excess"] += excess
                unexplained_liters += excess
                if price is not None:
                    unexplained_cost += excess * float(price)

        median = float(baseline.median_l_per_100km) if baseline else None
        truck_rows.append(TruckRow(
            id=str(truck.id), plate=truck.plate, label=truck.label,
            baseline_l_per_100km=median,
            baseline_is_learned=baseline.is_learned if baseline else False,
            latest_l_per_100km=latest_rate,
            deviation_pct=(
                (latest_rate - median) / median * 100
                if latest_rate is not None and median else None
            ),
            fills=t_fills, liters=round(t_liters, 1), cost=round(t_cost, 2),
            km=round(t_km, 1), unaccounted_km=round(t_unaccounted, 1),
            open_flags=open_flags_by_truck.get(truck.id, 0),
        ))
        total_liters += t_liters
        total_km += t_km
        total_cost += t_cost

    driver_rows = [
        DriverRow(
            id=str(did), full_name=drivers[did].full_name if did in drivers else "—",
            fills=v["fills"], liters=round(v["liters"], 1), km=round(v["km"], 1),
            l_per_100km=round(v["liters"] / v["km"] * 100, 1) if v["km"] else None,
            unaccounted_km=round(v["unaccounted"], 1),
            excess_liters=round(v["excess"], 1),
            open_flags=open_flags_by_driver.get(did, 0),
        )
        for did, v in driver_acc.items()
    ]
    driver_rows.sort(key=lambda r: (-r.excess_liters, -r.unaccounted_km))

    trend = [
        TrendPoint(
            week_start=week,
            l_per_100km=round(v["liters"] / v["km"] * 100, 2),
            liters=round(v["liters"], 1),
            km=round(v["km"], 1),
        )
        for week, v in sorted(week_acc.items())
        if v["km"] > 0
    ]

    truck_rows.sort(key=lambda r: (-r.open_flags, r.plate))

    return DashboardOut(
        currency=settings.CURRENCY,
        period_days=days,
        pump_feed_live=settings.pump_feed_enabled,
        gps_live=settings.gps_enabled,
        unexplained_liters=round(unexplained_liters, 1),
        unexplained_cost=round(unexplained_cost, 2),
        total_liters=round(total_liters, 1),
        total_cost=round(total_cost, 2),
        total_km=round(total_km, 1),
        fleet_l_per_100km=round(total_liters / total_km * 100, 2) if total_km else None,
        prev_fleet_l_per_100km=round(prev_liters / prev_km * 100, 2) if prev_km else None,
        open_review=open_review,
        open_investigate=open_investigate,
        open_maintenance=open_maintenance,
        open_data=open_data,
        open_yard=open_yard,
        tank_shortfall_liters=round(tank_shortfall_liters, 1),
        trend=trend,
        trucks=truck_rows,
        drivers=driver_rows,
    )


@router.post("/recompute", dependencies=[Depends(require_role(UserRole.manager))])
async def recompute(db: AsyncSession = Depends(get_db)):
    """Re-derive every baseline and flag. Safe to run any time — detection
    is a pure function of the fills and trips on record."""
    count = await recompute_all(db)
    return {"status": "ok", "trucks": count}
