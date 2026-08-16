from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics import recompute_truck
from app.database import get_db
from app.deps import get_current_user, require_role
from app.models.route import Route
from app.models.trip import Trip, TripSource
from app.models.user import UserRole

router = APIRouter(prefix="/trips", tags=["trips"], dependencies=[Depends(get_current_user)])

can_edit = require_role(UserRole.manager)


class TripIn(BaseModel):
    truck_id: UUID
    driver_id: UUID
    route_id: UUID | None = None
    started_at: datetime
    ended_at: datetime | None = None
    # Omit to inherit the route's distance; set for an ad-hoc journey.
    distance_km: float | None = None
    # Engine-running time that covered no ground — checkpoints, loading,
    # queues. Widens the expected-fuel figure for this trip's segment.
    delay_minutes: int = 0
    delay_reason: str | None = None
    cargo_note: str | None = None


class TripOut(BaseModel):
    id: str
    truck_id: str
    truck_plate: str
    driver_id: str
    driver_name: str
    route_id: str | None
    route_name: str | None
    started_at: datetime
    ended_at: datetime | None
    distance_km: float
    delay_minutes: int
    delay_reason: str | None
    cargo_note: str | None
    source: TripSource

    @classmethod
    def build(cls, t: Trip) -> "TripOut":
        return cls(
            id=str(t.id), truck_id=str(t.truck_id), truck_plate=t.truck.plate,
            driver_id=str(t.driver_id), driver_name=t.driver.full_name,
            route_id=str(t.route_id) if t.route_id else None,
            route_name=t.route.name_en if t.route else None,
            started_at=t.started_at, ended_at=t.ended_at,
            distance_km=float(t.distance_km),
            delay_minutes=t.delay_minutes or 0, delay_reason=t.delay_reason,
            cargo_note=t.cargo_note, source=t.source,
        )


@router.get("", response_model=list[TripOut])
async def list_trips(
    db: AsyncSession = Depends(get_db),
    truck_id: UUID | None = None,
    limit: int = Query(200, le=1000),
):
    stmt = select(Trip).order_by(Trip.started_at.desc()).limit(limit)
    if truck_id:
        stmt = stmt.where(Trip.truck_id == truck_id)
    return [TripOut.build(t) for t in (await db.execute(stmt)).scalars()]


@router.post("", response_model=TripOut, dependencies=[Depends(can_edit)])
async def create_trip(payload: TripIn, db: AsyncSession = Depends(get_db)):
    distance = payload.distance_km
    elevation = 0
    if payload.route_id:
        route = (
            await db.execute(select(Route).where(Route.id == payload.route_id))
        ).scalar_one_or_none()
        if not route:
            raise HTTPException(status_code=404, detail="Route not found")
        # Snapshot the route's figures onto the trip so editing a route
        # later doesn't rewrite what past trips were measured against.
        if distance is None:
            distance = route.effective_km
        elevation = route.elevation_gain_m * (2 if route.is_round_trip else 1)

    if distance is None:
        raise HTTPException(
            status_code=422, detail="Pick a route or enter a distance for this trip"
        )

    trip = Trip(
        truck_id=payload.truck_id,
        driver_id=payload.driver_id,
        route_id=payload.route_id,
        started_at=payload.started_at,
        ended_at=payload.ended_at,
        distance_km=distance,
        elevation_gain_m=elevation,
        delay_minutes=payload.delay_minutes,
        delay_reason=payload.delay_reason,
        cargo_note=payload.cargo_note,
        source=TripSource.manual,
    )
    db.add(trip)
    await db.commit()
    await db.refresh(trip)

    # A new trip changes how much distance is accounted for, which can
    # clear or raise an unaccounted-distance flag.
    await recompute_truck(db, trip.truck_id)
    return TripOut.build(trip)


@router.delete("/{trip_id}", dependencies=[Depends(can_edit)])
async def delete_trip(trip_id: UUID, db: AsyncSession = Depends(get_db)):
    trip = (await db.execute(select(Trip).where(Trip.id == trip_id))).scalar_one_or_none()
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    truck_id = trip.truck_id
    await db.delete(trip)
    await db.commit()
    await recompute_truck(db, truck_id)
    return {"status": "deleted"}
