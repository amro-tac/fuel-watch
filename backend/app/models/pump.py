import enum
import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text, Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base


class PumpConnection(str, enum.Enum):
    csv = "csv"          # USB-stick / software export, imported by hand or watched
    webhook = "webhook"  # anything that can POST JSON at us
    modbus = "modbus"    # RS-485 / TCP register polling
    mqtt = "mqtt"        # a DIY controller publishing to the broker


class PumpDevice(Base):
    """A physical fuel-management controller on the yard pump.

    Modelled as its own entity rather than assumed-singleton because a
    second pump, or a replacement unit after a failure, must not silently
    share transaction numbering with the first — device transaction
    counters restart from zero and would collide.
    """

    __tablename__ = "pump_devices"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(128))
    make_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    serial_no: Mapped[str | None] = mapped_column(String(64), nullable=True)

    connection: Mapped[PumpConnection] = mapped_column(
        Enum(PumpConnection), default=PumpConnection.csv
    )

    # The device's own lifetime counter, when it reports one. Compared
    # against the sum of recorded fills as a third reconciliation: the
    # meter itself is the least falsifiable number in the whole system.
    totalizer_liters: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    totalizer_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Litres already dispensed before this app started recording, so the
    # totalizer check doesn't report the device's whole history as missing.
    totalizer_offset_liters: Mapped[float] = mapped_column(Numeric(12, 2), default=0)

    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class DispenseStatus(str, enum.Enum):
    matched = "matched"        # became a fill
    unmatched = "unmatched"    # tag belongs to nobody we know
    duplicate = "duplicate"    # already seen; kept for the audit trail
    ignored = "ignored"        # a human decided it isn't a real fill


class PumpDispense(Base):
    """One transaction exactly as the device reported it.

    Stored verbatim and separately from the fill it produces. The device
    is the source of truth for litres, and if a mapping turns out to be
    wrong — a misread column, a tag assigned to the wrong truck — the
    fills can be rebuilt from these rows without going back to the
    device. Deleting a fill never deletes the evidence it came from.
    """

    __tablename__ = "pump_dispenses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pump_devices.id"), index=True)

    # The device's own transaction number. Unique per device, and the
    # whole basis of idempotency: re-importing the same export file, or
    # a bridge retrying a POST, must never double-count diesel.
    external_ref: Mapped[str] = mapped_column(String(128), index=True)

    dispensed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    liters: Mapped[float] = mapped_column(Numeric(10, 2))

    # Whatever identity the device captured. Kept as raw strings — the
    # device knows a tag code, not a truck.
    tag_code: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    user_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    nozzle: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Some Piusi models prompt for a km/hours reading at the keypad.
    odometer_km: Mapped[int | None] = mapped_column(Integer, nullable=True)

    status: Mapped[DispenseStatus] = mapped_column(
        Enum(DispenseStatus), default=DispenseStatus.unmatched, index=True
    )
    fill_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("fuel_fills.id"), nullable=True, index=True
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    # The original row/payload, verbatim. Costs almost nothing and is the
    # difference between "we can re-derive this" and "we have to go and
    # read the device again".
    raw: Mapped[str] = mapped_column(Text, default="")
    import_batch: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    device = relationship("PumpDevice", lazy="joined")
