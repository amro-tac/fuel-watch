import enum
import uuid
from datetime import datetime, timezone
from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base


class ChangeType(str, enum.Enum):
    created = "created"
    updated = "updated"
    deleted = "deleted"
    restored = "restored"


class FillRevision(Base):
    """Every state a fill has ever been in, append-only.

    The point of this app is that somebody has to answer for a number.
    That falls apart if the number can be quietly changed afterwards — a
    dispatcher could edit litres down and make a flag evaporate with no
    trace, and a confirmed flag may be what someone's job turns on. So
    fills are never overwritten in place and never hard-deleted: each
    edit appends a revision holding the full state and who wrote it.
    """

    __tablename__ = "fill_revisions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    fill_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fuel_fills.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)

    change_type: Mapped[ChangeType] = mapped_column(Enum(ChangeType))
    # Full field snapshot as JSON text — self-contained, so reading the
    # history never depends on the current schema still matching.
    snapshot: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True
    )
    changed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )

    changed_by = relationship("User", lazy="joined")
