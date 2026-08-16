"""CSV exports.

The accountants live in a spreadsheet, and a monitoring app that can't
hand its numbers over is one that gets re-typed by hand — which is both
a waste and a place for errors to enter.
"""

import csv
import io
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics import _aware, build_segments, live_fills
from app.database import get_db
from app.deps import get_current_user
from app.models.fleet import Truck
from app.models.fuel import Anomaly, FuelFill, TruckBaseline
from app.models.tank import TankDelivery, TankDip

router = APIRouter(prefix="/export", tags=["export"], dependencies=[Depends(get_current_user)])


def _csv(rows: list[list], header: list[str], filename: str) -> StreamingResponse:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    buffer.seek(0)
    return StreamingResponse(
        # BOM so Excel opens UTF-8 correctly — without it Arabic driver
        # names and the ₪ sign arrive as mojibake on a default install.
        iter(["﻿" + buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _since(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


@router.get("/fills.csv")
async def export_fills(db: AsyncSession = Depends(get_db), days: int = Query(90, ge=1, le=730)):
    since = _since(days)
    trucks = list((await db.execute(select(Truck))).scalars())

    seg_by_fill = {}
    for truck in trucks:
        for seg in await build_segments(db, truck.id):
            seg_by_fill[seg.fill.id] = seg

    fills = [
        f
        for f in (
            await db.execute(live_fills().order_by(FuelFill.filled_at.desc()))
        ).scalars()
        if _aware(f.filled_at) >= since
    ]

    rows = []
    for f in fills:
        seg = seg_by_fill.get(f.id)
        rows.append([
            f.filled_at.strftime("%Y-%m-%d %H:%M"),
            f.truck.plate,
            f.truck.label or "",
            f.driver.full_name if f.driver else "",
            float(f.liters),
            f.odometer_km if f.odometer_km is not None else "",
            "yes" if f.is_full_tank else "no",
            float(f.price_per_liter) if f.price_per_liter is not None else "",
            round(f.cost, 2) if f.cost is not None else "",
            round(seg.distance_km, 1) if seg else "",
            round(seg.l_per_100km, 2) if seg else "",
            round(seg.logged_trip_km, 1) if seg else "",
            round(seg.unaccounted_km, 1) if seg else "",
            round(seg.idle_liters, 1) if seg else "",
            f.source.value,
            "yes" if f.odometer_photo_path else "no",
            f.revision,
            (f.notes or "").replace("\n", " "),
        ])

    return _csv(
        rows,
        [
            "Filled at", "Plate", "Truck", "Driver", "Litres", "Odometer km",
            "Full tank", "Price/L", "Cost", "Distance km", "L/100km",
            "Logged trip km", "Unaccounted km", "Idle litres", "Source",
            "Photo", "Revision", "Notes",
        ],
        f"fuelwatch-fills-{datetime.now():%Y%m%d}.csv",
    )


@router.get("/trucks.csv")
async def export_trucks(db: AsyncSession = Depends(get_db), days: int = Query(90, ge=1, le=730)):
    since = _since(days)
    trucks = list((await db.execute(select(Truck).order_by(Truck.plate))).scalars())
    baselines = {b.truck_id: b for b in (await db.execute(select(TruckBaseline))).scalars()}

    rows = []
    for truck in trucks:
        segments = [s for s in await build_segments(db, truck.id) if s.ended_at >= since]
        liters = sum(s.liters for s in segments)
        km = sum(s.distance_km for s in segments)
        cost = sum(
            s.liters * float(s.fill.price_per_liter)
            for s in segments
            if s.fill.price_per_liter is not None
        )
        baseline = baselines.get(truck.id)
        rows.append([
            truck.plate, truck.label or "", truck.make_model or "",
            float(truck.tank_capacity_l),
            round(float(baseline.median_l_per_100km), 2) if baseline else "",
            "learned" if baseline and baseline.is_learned else "learning",
            baseline.sample_count if baseline else 0,
            len(segments), round(liters, 1), round(km, 1),
            round(liters / km * 100, 2) if km else "",
            round(cost, 2),
            round(sum(max(s.unaccounted_km, 0.0) for s in segments), 1),
        ])

    return _csv(
        rows,
        [
            "Plate", "Truck", "Make/model", "Tank L", "Normal L/100km",
            "Baseline state", "Segments learned", "Fills", "Litres", "Distance km",
            "L/100km", "Cost", "Unaccounted km",
        ],
        f"fuelwatch-trucks-{datetime.now():%Y%m%d}.csv",
    )


@router.get("/anomalies.csv")
async def export_anomalies(
    db: AsyncSession = Depends(get_db), days: int = Query(90, ge=1, le=730)
):
    since = _since(days)
    rows = [
        [
            a.occurred_at.strftime("%Y-%m-%d"),
            a.kind.value,
            a.severity.value,
            a.status.value,
            a.truck.plate if a.truck else "yard tank",
            a.driver.full_name if a.driver else "",
            round(float(a.expected_value), 2) if a.expected_value is not None else "",
            round(float(a.actual_value), 2) if a.actual_value is not None else "",
            round(float(a.deviation_pct), 1) if a.deviation_pct is not None else "",
            round(float(a.excess_liters), 1) if a.excess_liters is not None else "",
            a.detail.replace("\n", " "),
            (a.resolution_note or "").replace("\n", " "),
            a.resolved_at.strftime("%Y-%m-%d") if a.resolved_at else "",
        ]
        for a in sorted(
            (
                a
                for a in (await db.execute(select(Anomaly))).scalars()
                if _aware(a.occurred_at) >= since
            ),
            key=lambda a: a.occurred_at,
            reverse=True,
        )
    ]

    return _csv(
        rows,
        [
            "Date", "Kind", "Severity", "Status", "Truck", "Driver",
            "Expected", "Actual", "Deviation %", "Excess L", "Detail",
            "Resolution", "Resolved on",
        ],
        f"fuelwatch-flags-{datetime.now():%Y%m%d}.csv",
    )


@router.get("/tank.csv")
async def export_tank(db: AsyncSession = Depends(get_db), days: int = Query(90, ge=1, le=730)):
    """One chronological ledger of everything that moved in the yard tank."""
    since = _since(days)
    rows: list[list] = []

    for d in (await db.execute(select(TankDelivery))).scalars():
        if _aware(d.delivered_at) < since:
            continue
        rows.append([
            d.delivered_at.strftime("%Y-%m-%d %H:%M"), "delivery", float(d.liters),
            d.supplier or "", d.invoice_no or "",
            float(d.price_per_liter) if d.price_per_liter is not None else "",
            round(d.cost, 2) if d.cost is not None else "",
            (d.notes or "").replace("\n", " "),
        ])
    for d in (await db.execute(select(TankDip))).scalars():
        if _aware(d.measured_at) < since:
            continue
        rows.append([
            d.measured_at.strftime("%Y-%m-%d %H:%M"), f"dip ({d.method.value})",
            float(d.liters), "", "", "", "", (d.notes or "").replace("\n", " "),
        ])

    rows.sort(key=lambda r: r[0], reverse=True)
    return _csv(
        rows,
        ["When", "Event", "Litres", "Supplier", "Invoice", "Price/L", "Cost", "Notes"],
        f"fuelwatch-tank-{datetime.now():%Y%m%d}.csv",
    )
