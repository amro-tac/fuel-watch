"""The weekly summary.

Urgent flags interrupt people; everything else waits for this. It exists
so that a quiet week still produces a message — "nothing to report" is
itself information, and a channel that only ever speaks up to accuse
someone is one people learn to dread.
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app import notify
from app.analytics import _aware, build_segments
from app.config import settings
from app.database import AsyncSessionLocal
from app.models.fleet import Truck
from app.models.fuel import Anomaly, AnomalySeverity, AnomalyStatus

log = logging.getLogger("fuelwatch.digest")


async def compose_and_send(days: int = 7) -> str:
    since = datetime.now(timezone.utc) - timedelta(days=days)

    async with AsyncSessionLocal() as db:
        anomalies = [
            a
            for a in (await db.execute(select(Anomaly))).scalars()
            if _aware(a.occurred_at) >= since
        ]
        trucks = list((await db.execute(select(Truck))).scalars())

        liters = km = 0.0
        for truck in trucks:
            for seg in await build_segments(db, truck.id):
                if seg.ended_at >= since:
                    liters += seg.liters
                    km += seg.distance_km

        open_flags = [a for a in anomalies if a.status == AnomalyStatus.open]
        investigate = [a for a in open_flags if a.severity == AnomalySeverity.investigate]
        unexplained = sum(float(a.excess_liters or 0) for a in open_flags)

        rate = f"{liters / km * 100:.1f}" if km else "—"
        body = (
            f"Last {days} days: {liters:,.0f} L over {km:,.0f} km ({rate} L/100km).\n"
            f"{len(open_flags)} open flag(s), {len(investigate)} needing investigation.\n"
        )
        if unexplained:
            body += f"Unexplained diesel: {unexplained:,.0f} L.\n"
        if open_flags:
            body += "\n" + notify._lines(sorted(
                open_flags,
                key=lambda a: -(float(a.excess_liters or 0)),
            )[:10])
        else:
            body += "\nEverything on record reconciles. Nothing to review."

        await notify.send("Fuel Watch — weekly summary", body, open_flags)
        return body


async def digest_loop() -> None:
    """Fires once in the configured hour on the configured weekday.

    Checks every 30 minutes rather than sleeping a week, so a restart
    can't swallow the run. `sent_for` keeps it to one send per date.
    """
    if not settings.DIGEST_ENABLED:
        return
    sent_for: str | None = None
    while True:
        now = datetime.now()
        today = now.date().isoformat()
        if (
            now.weekday() == settings.DIGEST_WEEKDAY
            and now.hour == settings.DIGEST_HOUR
            and sent_for != today
        ):
            try:
                await compose_and_send()
                sent_for = today
            except Exception as exc:  # a broken digest must not kill the loop
                log.warning("digest failed: %s", exc)
        await asyncio.sleep(1800)
