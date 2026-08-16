import enum
import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text, Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base


class FillSource(str, enum.Enum):
    manual = "manual"   # typed in by the pump attendant
    pump = "pump"       # published by the pump controller (phase 2)
    imported = "imported"


class FuelFill(Base):
    """One dispense from the yard pump into one truck.

    The tank-to-tank method reads this as: the litres added *now* are the
    litres burned since the previous fill. That equality only holds when
    both fills went to full, which is why `is_full_tank` gates the
    efficiency check — a partial fill still gets rule checks but is
    excluded from consumption maths rather than producing a wrong number.
    """

    __tablename__ = "fuel_fills"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    truck_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trucks.id"), index=True)
    # Nullable since the pump feed landed: a controller issued one tag
    # per vehicle knows which truck drew the diesel but not who was
    # holding the nozzle. Better an honest blank than a guessed name on
    # a record someone may be answerable for.
    driver_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("drivers.id"), nullable=True, index=True
    )

    filled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    liters: Mapped[float] = mapped_column(Numeric(8, 2))
    odometer_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_full_tank: Mapped[bool] = mapped_column(Boolean, default=True)

    price_per_liter: Mapped[float | None] = mapped_column(Numeric(8, 3), nullable=True)

    source: Mapped[FillSource] = mapped_column(Enum(FillSource), default=FillSource.manual)
    # Phase 2: whichever tag opened the pump valve for this dispense.
    pump_tag_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # A photo of the dash at the moment of filling. The odometer stays a
    # typed number, but a picture makes it checkable afterwards — and the
    # fact that the picture exists is most of the deterrent.
    odometer_photo_path: Mapped[str | None] = mapped_column(String(500), nullable=True)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    # Soft delete — see FillRevision. A removed fill stays on record with
    # who removed it; analytics simply stop counting it.
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    deleted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    revision: Mapped[int] = mapped_column(Integer, default=1)

    truck = relationship("Truck", lazy="joined")
    driver = relationship("Driver", lazy="joined")

    @property
    def cost(self) -> float | None:
        if self.price_per_liter is None:
            return None
        return float(self.liters) * float(self.price_per_liter)


class TruckBaseline(Base):
    """What "normal" means for one truck, learned from its own history.

    Median and MAD rather than mean and standard deviation: with 10–30
    samples a single siphoning event would drag a mean baseline up far
    enough to hide the next one. The median barely moves.
    """

    __tablename__ = "truck_baselines"

    truck_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("trucks.id"), primary_key=True
    )
    median_l_per_100km: Mapped[float] = mapped_column(Numeric(6, 2))
    mad: Mapped[float] = mapped_column(Numeric(6, 3))
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    # False while sample_count < MIN_BASELINE_SAMPLES — the app says so
    # in the UI rather than pretending an unlearned baseline is solid.
    is_learned: Mapped[bool] = mapped_column(Boolean, default=False)

    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    truck = relationship("Truck", lazy="joined")


class AnomalyKind(str, enum.Enum):
    over_consumption = "over_consumption"           # burned more than baseline
    unaccounted_distance = "unaccounted_distance"   # odometer moved, no trip explains it
    over_capacity_fill = "over_capacity_fill"       # more litres than the tank holds
    odometer_rollback = "odometer_rollback"         # odometer went backwards
    implausible_consumption = "implausible_consumption"  # outside physical range
    rapid_refill = "rapid_refill"                   # two fills minutes apart
    missing_odometer = "missing_odometer"           # can't be analysed at all
    tank_shortfall = "tank_shortfall"               # yard tank doesn't reconcile
    efficiency_drift = "efficiency_drift"           # truck slowly getting thirstier


# Not every flag is an accusation. A truck whose consumption creeps up
# over months is a mechanical fault, and presenting that as suspicion
# blames a driver for an injector. The UI reads this to decide whether a
# flag belongs in the misuse queue or the workshop list.
MAINTENANCE_KINDS = {AnomalyKind.efficiency_drift}
DATA_QUALITY_KINDS = {
    AnomalyKind.missing_odometer,
    AnomalyKind.implausible_consumption,
    AnomalyKind.odometer_rollback,
}


class AnomalySeverity(str, enum.Enum):
    review = "review"
    investigate = "investigate"


class AnomalyStatus(str, enum.Enum):
    open = "open"
    cleared = "cleared"        # checked, innocent — excluded from future baselines? no, kept
    confirmed = "confirmed"    # real misuse — excluded from baseline so it can't normalise


class Anomaly(Base):
    """A flag raised against a fill, awaiting a human decision.

    `fingerprint` is deterministic (kind + fill). Detection re-runs from
    scratch whenever data changes, and upserts on this key — so a
    re-run never duplicates a flag and never loses the decision someone
    already made about it.
    """

    __tablename__ = "anomalies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    fingerprint: Mapped[str] = mapped_column(String(128), unique=True, index=True)

    fill_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("fuel_fills.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # Null for yard-level flags (tank shortfall) that belong to no truck.
    truck_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("trucks.id"), nullable=True, index=True
    )
    driver_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("drivers.id"), nullable=True, index=True
    )

    kind: Mapped[AnomalyKind] = mapped_column(Enum(AnomalyKind), index=True)
    severity: Mapped[AnomalySeverity] = mapped_column(Enum(AnomalySeverity), index=True)
    status: Mapped[AnomalyStatus] = mapped_column(
        Enum(AnomalyStatus), default=AnomalyStatus.open, index=True
    )

    expected_value: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    actual_value: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    deviation_pct: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)
    z_score: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)
    # Litres that the trip record doesn't account for — the number that
    # actually costs money, and what the dashboard totals.
    excess_liters: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)

    detail: Mapped[str] = mapped_column(Text, default="")
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )

    truck = relationship("Truck", lazy="joined")
    driver = relationship("Driver", lazy="joined")
