from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.deps import get_current_user, require_role
from app.models.fleet import Driver, Truck
from app.models.fuel import TruckBaseline
from app.models.user import UserRole

router = APIRouter(tags=["fleet"], dependencies=[Depends(get_current_user)])

can_edit = require_role(UserRole.manager)


# ── Trucks ───────────────────────────────────────────────────────

class TruckIn(BaseModel):
    plate: str
    label: str | None = None
    make_model: str | None = None
    tank_capacity_l: float = 200
    nominal_l_per_100km: float = 30
    pump_tag_code: str | None = None
    gps_device_id: str | None = None
    is_active: bool = True
    notes: str | None = None


class TruckOut(TruckIn):
    id: str
    # Straight from the baseline table — null until the truck has fills.
    baseline_l_per_100km: float | None = None
    baseline_is_learned: bool = False
    baseline_samples: int = 0

    @classmethod
    def build(cls, t: Truck, b: TruckBaseline | None) -> "TruckOut":
        return cls(
            id=str(t.id), plate=t.plate, label=t.label, make_model=t.make_model,
            tank_capacity_l=float(t.tank_capacity_l),
            nominal_l_per_100km=float(t.nominal_l_per_100km),
            pump_tag_code=t.pump_tag_code, gps_device_id=t.gps_device_id,
            is_active=t.is_active, notes=t.notes,
            baseline_l_per_100km=float(b.median_l_per_100km) if b else None,
            baseline_is_learned=b.is_learned if b else False,
            baseline_samples=b.sample_count if b else 0,
        )


@router.get("/trucks", response_model=list[TruckOut])
async def list_trucks(db: AsyncSession = Depends(get_db)):
    trucks = list((await db.execute(select(Truck).order_by(Truck.plate))).scalars())
    baselines = {
        b.truck_id: b for b in (await db.execute(select(TruckBaseline))).scalars()
    }
    return [TruckOut.build(t, baselines.get(t.id)) for t in trucks]


@router.post("/trucks", response_model=TruckOut, dependencies=[Depends(can_edit)])
async def create_truck(payload: TruckIn, db: AsyncSession = Depends(get_db)):
    existing = (
        await db.execute(select(Truck).where(Truck.plate == payload.plate))
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="A truck with that plate already exists")
    truck = Truck(**payload.model_dump())
    db.add(truck)
    await db.commit()
    return TruckOut.build(truck, None)


@router.put("/trucks/{truck_id}", response_model=TruckOut, dependencies=[Depends(can_edit)])
async def update_truck(truck_id: UUID, payload: TruckIn, db: AsyncSession = Depends(get_db)):
    truck = (await db.execute(select(Truck).where(Truck.id == truck_id))).scalar_one_or_none()
    if not truck:
        raise HTTPException(status_code=404, detail="Truck not found")
    for field, value in payload.model_dump().items():
        setattr(truck, field, value)
    await db.commit()
    baseline = (
        await db.execute(select(TruckBaseline).where(TruckBaseline.truck_id == truck_id))
    ).scalar_one_or_none()
    return TruckOut.build(truck, baseline)


# ── Drivers ──────────────────────────────────────────────────────

class DriverIn(BaseModel):
    full_name: str
    phone: str | None = None
    license_no: str | None = None
    pump_tag_code: str | None = None
    hired_on: date | None = None
    is_active: bool = True


class DriverOut(DriverIn):
    id: str

    @classmethod
    def build(cls, d: Driver) -> "DriverOut":
        return cls(
            id=str(d.id), full_name=d.full_name, phone=d.phone, license_no=d.license_no,
            pump_tag_code=d.pump_tag_code, hired_on=d.hired_on, is_active=d.is_active,
        )


@router.get("/drivers", response_model=list[DriverOut])
async def list_drivers(db: AsyncSession = Depends(get_db)):
    drivers = (await db.execute(select(Driver).order_by(Driver.full_name))).scalars()
    return [DriverOut.build(d) for d in drivers]


@router.post("/drivers", response_model=DriverOut, dependencies=[Depends(can_edit)])
async def create_driver(payload: DriverIn, db: AsyncSession = Depends(get_db)):
    driver = Driver(**payload.model_dump())
    db.add(driver)
    await db.commit()
    return DriverOut.build(driver)


@router.put("/drivers/{driver_id}", response_model=DriverOut, dependencies=[Depends(can_edit)])
async def update_driver(driver_id: UUID, payload: DriverIn, db: AsyncSession = Depends(get_db)):
    driver = (
        await db.execute(select(Driver).where(Driver.id == driver_id))
    ).scalar_one_or_none()
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    for field, value in payload.model_dump().items():
        setattr(driver, field, value)
    await db.commit()
    return DriverOut.build(driver)
