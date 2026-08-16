import enum
import uuid
from datetime import datetime, timezone
from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class DipMethod(str, enum.Enum):
    dipstick = "dipstick"
    gauge = "gauge"
    sensor = "sensor"   # phase 2: a tank level probe reporting over MQTT


class TankDelivery(Base):
    """Diesel arriving into the yard's own storage tank.

    Without this the app can only see fuel that somebody chose to record
    as dispensed — diesel lost between the supplier's tanker and the
    nozzle is invisible, including loss by whoever operates the pump.
    Deliveries also carry the real invoice price, which is a better cost
    basis than a per-litre figure typed at fill time.
    """

    __tablename__ = "tank_deliveries"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    delivered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    liters: Mapped[float] = mapped_column(Numeric(10, 2))

    supplier: Mapped[str | None] = mapped_column(String(128), nullable=True)
    invoice_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    price_per_liter: Mapped[float | None] = mapped_column(Numeric(8, 3), nullable=True)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    @property
    def cost(self) -> float | None:
        if self.price_per_liter is None:
            return None
        return float(self.liters) * float(self.price_per_liter)


class TankDip(Base):
    """A measurement of what is actually in the storage tank.

    Two dips bracket a reconciliation window: whatever was in the tank,
    plus what arrived, minus what the pump recorded going out, should be
    what is in there now. The residual is loss at the yard rather than on
    the road — a blind spot no amount of per-truck analysis can reach.
    """

    __tablename__ = "tank_dips"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    liters: Mapped[float] = mapped_column(Numeric(10, 2))
    method: Mapped[DipMethod] = mapped_column(Enum(DipMethod), default=DipMethod.dipstick)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
