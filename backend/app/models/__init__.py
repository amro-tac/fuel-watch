from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


# Import all models so Base.metadata is fully populated
from app.models.user import User                                   # noqa: E402,F401
from app.models.fleet import Truck, Driver                          # noqa: E402,F401
from app.models.route import Route                                  # noqa: E402,F401
from app.models.trip import Trip                                    # noqa: E402,F401
from app.models.fuel import FuelFill, TruckBaseline, Anomaly        # noqa: E402,F401
from app.models.tank import TankDelivery, TankDip                   # noqa: E402,F401
from app.models.audit import FillRevision                           # noqa: E402,F401
from app.models.pump import PumpDevice, PumpDispense                # noqa: E402,F401
