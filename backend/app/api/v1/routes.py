from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.deps import get_current_user, require_role
from app.models.route import Route
from app.models.user import UserRole

router = APIRouter(prefix="/routes", tags=["routes"], dependencies=[Depends(get_current_user)])

can_edit = require_role(UserRole.manager)


class RouteIn(BaseModel):
    name_en: str
    name_ar: str | None = None
    origin: str
    destination: str
    distance_km: float
    elevation_gain_m: int = 0
    typical_minutes: int | None = None
    is_round_trip: bool = False
    is_active: bool = True
    notes: str | None = None


class RouteOut(RouteIn):
    id: str
    effective_km: float

    @classmethod
    def build(cls, r: Route) -> "RouteOut":
        return cls(
            id=str(r.id), name_en=r.name_en, name_ar=r.name_ar, origin=r.origin,
            destination=r.destination, distance_km=float(r.distance_km),
            elevation_gain_m=r.elevation_gain_m, typical_minutes=r.typical_minutes,
            is_round_trip=r.is_round_trip, is_active=r.is_active, notes=r.notes,
            effective_km=r.effective_km,
        )


@router.get("", response_model=list[RouteOut])
async def list_routes(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Route).order_by(Route.name_en))).scalars()
    return [RouteOut.build(r) for r in rows]


@router.post("", response_model=RouteOut, dependencies=[Depends(can_edit)])
async def create_route(payload: RouteIn, db: AsyncSession = Depends(get_db)):
    route = Route(**payload.model_dump())
    db.add(route)
    await db.commit()
    return RouteOut.build(route)


@router.put("/{route_id}", response_model=RouteOut, dependencies=[Depends(can_edit)])
async def update_route(route_id: UUID, payload: RouteIn, db: AsyncSession = Depends(get_db)):
    route = (await db.execute(select(Route).where(Route.id == route_id))).scalar_one_or_none()
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")
    for field, value in payload.model_dump().items():
        setattr(route, field, value)
    await db.commit()
    return RouteOut.build(route)
