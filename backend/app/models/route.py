import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class Route(Base):
    """A named journey with an agreed distance — "Nablus → Ramallah, 52 km".

    Routes are what make manual entry useful: a trip logged against a
    route contributes its distance to the expected-kilometres total, so
    odometer movement that no route explains stands out.

    `elevation_gain_m` is carried because West Bank routes are hilly and
    a climb costs real diesel; the analytics engine uses it as a
    correction so hill routes aren't permanently flagged.
    """

    __tablename__ = "routes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name_en: Mapped[str] = mapped_column(String(128))
    name_ar: Mapped[str | None] = mapped_column(String(128), nullable=True)

    origin: Mapped[str] = mapped_column(String(128))
    destination: Mapped[str] = mapped_column(String(128))

    distance_km: Mapped[float] = mapped_column(Numeric(8, 2))
    elevation_gain_m: Mapped[int] = mapped_column(Integer, default=0)
    typical_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    is_round_trip: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    @property
    def effective_km(self) -> float:
        """Distance actually driven — doubled when the route returns."""
        return float(self.distance_km) * (2 if self.is_round_trip else 1)
