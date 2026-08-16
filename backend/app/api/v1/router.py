from fastapi import APIRouter

from app.api.v1 import (
    anomalies, auth, dashboard, export, fills, fleet, pump, reports, routes, tank, trips,
)

router = APIRouter()
router.include_router(auth.router)
router.include_router(fleet.router)
router.include_router(routes.router)
router.include_router(trips.router)
router.include_router(fills.router)
router.include_router(tank.router)
router.include_router(pump.router)
router.include_router(anomalies.router)
router.include_router(dashboard.router)
router.include_router(reports.router)
router.include_router(export.router)
