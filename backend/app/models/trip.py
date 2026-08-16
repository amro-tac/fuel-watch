import enum
import uuid
from datetime import datetime, timezone
from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base


class TripSource(str, enum.Enum):
    manual = "manual"   # dispatcher logged it
    gps = "gps"         # imported from a tracker (phase 2)


class Trip(Base):
    """One journey a truck was dispatched on.

    Trips are the "work done" side of the ledger. Their summed distance
    is what the odometer is checked against — kilometres the odometer
    recorded but no trip explains are the phase-1 stand-in for the GPS
    route trace, and the strongest signal available without hardware.
    """

    __tablename__ = "trips"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    truck_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trucks.id"), index=True)
    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("drivers.id"), index=True)
    route_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("routes.id"), nullable=True, index=True
    )

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Copied from the route at creation so later edits to a route don't
    # silently rewrite history; overridable for ad-hoc journeys.
    distance_km: Mapped[float] = mapped_column(Numeric(8, 2))
    elevation_gain_m: Mapped[int] = mapped_column(Numeric(8, 0), default=0)

    # Time the engine ran without covering ground — checkpoints, loading
    # bays, queues. Idling burns real diesel, and a driver held up for
    # three hours must not read as a driver who siphoned. Logged here so
    # the expected-consumption figure can allow for it.
    delay_minutes: Mapped[int] = mapped_column(Integer, default=0)
    delay_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)

    cargo_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[TripSource] = mapped_column(Enum(TripSource), default=TripSource.manual)
    external_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)  # Traccar trip id

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    truck = relationship("Truck", lazy="joined")
    driver = relationship("Driver", lazy="joined")
    route = relationship("Route", lazy="joined")
