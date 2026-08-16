import uuid
from datetime import date, datetime, timezone
from sqlalchemy import Boolean, Date, DateTime, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class Truck(Base):
    """A vehicle that draws from the yard pump.

    `nominal_l_per_100km` is the manufacturer/experience figure used to
    score fills until the truck has enough history for a learned
    baseline (see TruckBaseline). `tank_capacity_l` is what makes an
    over-capacity fill detectable — a fill larger than the tank means
    diesel went somewhere other than the truck.
    """

    __tablename__ = "trucks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    plate: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    label: Mapped[str | None] = mapped_column(String(64), nullable=True)  # yard nickname
    make_model: Mapped[str | None] = mapped_column(String(128), nullable=True)

    tank_capacity_l: Mapped[float] = mapped_column(Numeric(8, 2), default=200)
    nominal_l_per_100km: Mapped[float] = mapped_column(Numeric(6, 2), default=30)

    # Phase 2 hooks — populated when the pump controller and GPS land.
    # Nullable now so nothing about manual entry depends on them.
    pump_tag_code: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    gps_device_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    @property
    def display_name(self) -> str:
        return f"{self.plate} · {self.label}" if self.label else self.plate


class Driver(Base):
    __tablename__ = "drivers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    full_name: Mapped[str] = mapped_column(String(255), index=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    license_no: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Phase 2 hook — the RFID card presented at the pump.
    pump_tag_code: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    hired_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
