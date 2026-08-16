"""Fuel reconciliation — turning fills and trips into answers.

The method, in one paragraph: with a fill-to-full policy, the litres put
into a truck today are exactly the litres it burned since the last time
it was filled. Divide that by the odometer distance over the same span
and you get a consumption figure for the segment. Compare it with what
*that truck* normally does, and with the kilometres its dispatched trips
actually account for. Two independent things then have to line up — the
diesel and the work — and misuse breaks the agreement between them.

Deliberate choices worth knowing about:

* **Median and MAD, not mean and standard deviation.** A baseline built
  from a mean would be dragged upward by the very events it is supposed
  to catch, and with 10–30 samples one bad fill is enough to hide the
  next one. The median barely moves.
* **A truck is compared to itself.** An old truck that drinks 38 L/100km
  is not suspicious, it's old. Only its own deviation matters.
* **Nothing is inferred from a partial fill.** If either end of a segment
  wasn't filled to full, the tank-to-tank equality doesn't hold, so the
  segment is skipped rather than scored with a number known to be wrong.
* **Detection is a pure function of the data.** It re-runs from scratch
  and upserts on a deterministic fingerprint, so correcting a typo
  silently corrects everything downstream of it.
"""

import statistics
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.fleet import Truck
from app.models.fuel import (
    Anomaly, AnomalyKind, AnomalySeverity, AnomalyStatus, FuelFill, TruckBaseline,
)
from app.models.tank import TankDelivery, TankDip
from app.models.trip import Trip

# 0.6745 rescales the MAD so a robust z lines up with an ordinary
# z-score on normally distributed data — thresholds stay interpretable.
MAD_TO_SIGMA = 0.6745


def _aware(dt: datetime | None) -> datetime | None:
    """SQLite drops tzinfo on the way out; put UTC back so arithmetic works."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


@dataclass
class Segment:
    """The span between two consecutive fills on one truck."""

    fill: FuelFill          # the fill that closes the segment
    prev_fill: FuelFill
    distance_km: float
    liters: float
    started_at: datetime
    ended_at: datetime
    logged_trip_km: float
    logged_elevation_m: float
    logged_delay_hours: float

    @property
    def l_per_100km(self) -> float:
        return self.liters / self.distance_km * 100

    @property
    def unaccounted_km(self) -> float:
        return self.distance_km - self.logged_trip_km

    @property
    def idle_liters(self) -> float:
        """Diesel this segment burned standing still, from logged delays.

        Checkpoint queues and loading bays are ordinary work here. Fuel
        spent idling covers no distance, so leaving it in would inflate
        L/100km and land on whichever driver had the worst day.
        """
        return settings.IDLE_LITERS_PER_HOUR * self.logged_delay_hours

    @property
    def adjusted_l_per_100km(self) -> float:
        """Consumption with idling and climbing removed.

        Idle is always subtracted — it is measured (someone logged the
        delay) and it demonstrably covers no ground. The elevation term
        stays off unless ELEV_LITERS_PER_100M_CLIMB is set: the learned
        per-truck baseline already absorbs the average hilliness of that
        truck's usual work, so that correction only earns its keep once a
        fleet's route mix varies, and only with a constant fitted from
        real data rather than guessed.
        """
        climb = settings.ELEV_LITERS_PER_100M_CLIMB * (self.logged_elevation_m / 100.0)
        moving = self.liters - self.idle_liters - climb
        return max(moving, 0.0) / self.distance_km * 100


@dataclass
class Baseline:
    median: float
    mad: float
    sample_count: int
    is_learned: bool

    def robust_z(self, value: float) -> float:
        return MAD_TO_SIGMA * (value - self.median) / self.mad if self.mad else 0.0

    def deviation_pct(self, value: float) -> float:
        return (value - self.median) / self.median * 100 if self.median else 0.0

    def expected_liters(self, distance_km: float, idle_liters: float = 0.0) -> float:
        """What this run should have taken, including any logged idling."""
        return self.median * distance_km / 100 + idle_liters


# ── Segment construction ─────────────────────────────────────────

def live_fills():
    """Fills that still count. Deleted ones stay on record for the audit
    trail but must never reach the maths (see models/audit.py)."""
    return select(FuelFill).where(FuelFill.deleted_at.is_(None))


async def build_segments(db: AsyncSession, truck_id: uuid.UUID) -> list[Segment]:
    """Pair up consecutive fills and attach the trips that fall between them."""
    fills = list(
        (
            await db.execute(
                live_fills()
                .where(FuelFill.truck_id == truck_id)
                .order_by(FuelFill.filled_at)
            )
        ).scalars()
    )
    trips = list(
        (
            await db.execute(
                select(Trip).where(Trip.truck_id == truck_id).order_by(Trip.started_at)
            )
        ).scalars()
    )

    segments: list[Segment] = []
    for prev, curr in zip(fills, fills[1:]):
        # Both ends must be full tanks with odometer readings, or the
        # litres-in == litres-burned equality doesn't hold.
        if prev.odometer_km is None or curr.odometer_km is None:
            continue
        if not (prev.is_full_tank and curr.is_full_tank):
            continue
        distance = curr.odometer_km - prev.odometer_km
        if distance <= 0:
            continue  # rollback — caught as its own anomaly, not scored here

        start, end = _aware(prev.filled_at), _aware(curr.filled_at)
        window = [t for t in trips if start < _aware(t.started_at) <= end]

        segments.append(
            Segment(
                fill=curr,
                prev_fill=prev,
                distance_km=float(distance),
                liters=float(curr.liters),
                started_at=start,
                ended_at=end,
                logged_trip_km=sum(float(t.distance_km) for t in window),
                logged_elevation_m=sum(float(t.elevation_gain_m or 0) for t in window),
                logged_delay_hours=sum((t.delay_minutes or 0) for t in window) / 60.0,
            )
        )
    return segments


def compute_baseline(
    truck: Truck, segments: list[Segment], excluded_fill_ids: set[uuid.UUID]
) -> Baseline:
    """What this truck normally burns, from its own uncontested history."""
    values = [
        s.adjusted_l_per_100km
        for s in segments
        if s.fill.id not in excluded_fill_ids
        and settings.MIN_PLAUSIBLE_L_PER_100KM
        <= s.adjusted_l_per_100km
        <= settings.MAX_PLAUSIBLE_L_PER_100KM
    ]

    if len(values) < settings.MIN_BASELINE_SAMPLES:
        # Not enough history yet — fall back to the truck's nominal figure
        # and say so, so the UI can show "learning" rather than imply
        # a confidence the data doesn't support.
        nominal = float(truck.nominal_l_per_100km)
        return Baseline(
            median=statistics.median(values) if values else nominal,
            mad=0.0,
            sample_count=len(values),
            is_learned=False,
        )

    median = statistics.median(values)
    mad = statistics.median([abs(v - median) for v in values])
    # A fleet of near-identical runs can produce MAD ≈ 0, which would make
    # every rounding difference a 10-sigma event. Floor it at 5% of the
    # median so the scale stays sane.
    mad = max(mad, 0.05 * median)
    return Baseline(median=median, mad=mad, sample_count=len(values), is_learned=True)


# ── Detection ────────────────────────────────────────────────────

@dataclass
class Candidate:
    fingerprint: str
    fill_id: uuid.UUID | None
    truck_id: uuid.UUID | None
    driver_id: uuid.UUID | None
    kind: AnomalyKind
    severity: AnomalySeverity
    occurred_at: datetime
    detail: str
    expected_value: float | None = None
    actual_value: float | None = None
    deviation_pct: float | None = None
    z_score: float | None = None
    excess_liters: float | None = None


def _fp(kind: AnomalyKind, key: uuid.UUID) -> str:
    return f"{kind.value}:{key}"


def detect(
    truck: Truck,
    fills: list[FuelFill],
    segments: list[Segment],
    baseline: Baseline,
    truck_uses_trips: bool,
) -> list[Candidate]:
    out: list[Candidate] = []
    by_fill = {s.fill.id: s for s in segments}

    for i, fill in enumerate(fills):
        prev = fills[i - 1] if i > 0 else None

        # ── Hard rules — these need no baseline and no history ──────
        if fill.odometer_km is None:
            out.append(Candidate(
                fingerprint=_fp(AnomalyKind.missing_odometer, fill.id),
                fill_id=fill.id, truck_id=truck.id, driver_id=fill.driver_id,
                kind=AnomalyKind.missing_odometer, severity=AnomalySeverity.review,
                occurred_at=_aware(fill.filled_at),
                detail="No odometer reading, so this fill can't be checked against distance.",
            ))

        capacity = float(truck.tank_capacity_l)
        # 2% headroom for meter tolerance and a genuinely bone-dry tank.
        if float(fill.liters) > capacity * 1.02:
            out.append(Candidate(
                fingerprint=_fp(AnomalyKind.over_capacity_fill, fill.id),
                fill_id=fill.id, truck_id=truck.id, driver_id=fill.driver_id,
                kind=AnomalyKind.over_capacity_fill, severity=AnomalySeverity.investigate,
                occurred_at=_aware(fill.filled_at),
                expected_value=capacity, actual_value=float(fill.liters),
                excess_liters=float(fill.liters) - capacity,
                detail=(
                    f"{float(fill.liters):.0f} L dispensed into a {capacity:.0f} L tank — "
                    f"{float(fill.liters) - capacity:.0f} L went somewhere else."
                ),
            ))

        if prev is not None:
            if (
                prev.odometer_km is not None
                and fill.odometer_km is not None
                and fill.odometer_km < prev.odometer_km
            ):
                out.append(Candidate(
                    fingerprint=_fp(AnomalyKind.odometer_rollback, fill.id),
                    fill_id=fill.id, truck_id=truck.id, driver_id=fill.driver_id,
                    kind=AnomalyKind.odometer_rollback, severity=AnomalySeverity.investigate,
                    occurred_at=_aware(fill.filled_at),
                    expected_value=float(prev.odometer_km), actual_value=float(fill.odometer_km),
                    detail=(
                        f"Odometer read {fill.odometer_km:,} km, below the previous "
                        f"{prev.odometer_km:,} km. Either a typo or a tampered cluster."
                    ),
                ))

            gap = _aware(fill.filled_at) - _aware(prev.filled_at)
            if gap < timedelta(minutes=settings.RAPID_REFILL_MINUTES):
                out.append(Candidate(
                    fingerprint=_fp(AnomalyKind.rapid_refill, fill.id),
                    fill_id=fill.id, truck_id=truck.id, driver_id=fill.driver_id,
                    kind=AnomalyKind.rapid_refill, severity=AnomalySeverity.review,
                    occurred_at=_aware(fill.filled_at),
                    actual_value=gap.total_seconds() / 60,
                    detail=(
                        f"Second fill only {gap.total_seconds() / 60:.0f} minutes after the "
                        "previous one — a full tank can't have emptied."
                    ),
                ))

        # ── Consumption rules — need a scored segment ───────────────
        seg = by_fill.get(fill.id)
        if seg is None:
            continue

        rate = seg.adjusted_l_per_100km
        if not (
            settings.MIN_PLAUSIBLE_L_PER_100KM <= rate <= settings.MAX_PLAUSIBLE_L_PER_100KM
        ):
            out.append(Candidate(
                fingerprint=_fp(AnomalyKind.implausible_consumption, fill.id),
                fill_id=fill.id, truck_id=truck.id, driver_id=fill.driver_id,
                kind=AnomalyKind.implausible_consumption, severity=AnomalySeverity.review,
                occurred_at=_aware(fill.filled_at),
                actual_value=rate, expected_value=baseline.median,
                detail=(
                    f"{rate:.1f} L/100km over {seg.distance_km:,.0f} km is outside the "
                    "physically plausible range — check the litres and odometer entries."
                ),
            ))
        else:
            z = baseline.robust_z(rate)
            pct = baseline.deviation_pct(rate)
            # A learned baseline is scored on its own spread; before that
            # there's nothing to measure spread with, so a flat percentage
            # over the nominal figure is the honest fallback.
            if baseline.is_learned:
                over = z >= settings.Z_REVIEW
                severe = z >= settings.Z_INVESTIGATE
            else:
                over = pct >= settings.PCT_REVIEW
                severe = pct >= settings.PCT_INVESTIGATE

            if over:
                expected_l = baseline.expected_liters(seg.distance_km, seg.idle_liters)
                excess = seg.liters - expected_l
                idle_note = (
                    f" {seg.logged_delay_hours:.1f} h of logged delays already allowed for."
                    if seg.logged_delay_hours > 0
                    else ""
                )
                out.append(Candidate(
                    fingerprint=_fp(AnomalyKind.over_consumption, fill.id),
                    fill_id=fill.id, truck_id=truck.id, driver_id=fill.driver_id,
                    kind=AnomalyKind.over_consumption,
                    severity=AnomalySeverity.investigate if severe else AnomalySeverity.review,
                    occurred_at=_aware(fill.filled_at),
                    expected_value=baseline.median, actual_value=rate,
                    deviation_pct=pct, z_score=z if baseline.is_learned else None,
                    excess_liters=excess,
                    detail=(
                        f"{rate:.1f} L/100km against a normal {baseline.median:.1f} — "
                        f"{excess:.0f} L more than this run should have taken.{idle_note}"
                    ),
                ))

        # ── Work rules — the odometer moved, did any trip explain it? ─
        # Skipped entirely for trucks whose trips aren't being logged, so
        # a yard that hasn't adopted dispatch records isn't drowned in flags.
        if truck_uses_trips:
            unaccounted = seg.unaccounted_km
            pct_unaccounted = unaccounted / seg.distance_km * 100
            if (
                unaccounted >= settings.UNACCOUNTED_KM_ABS
                and pct_unaccounted >= settings.UNACCOUNTED_KM_PCT
            ):
                out.append(Candidate(
                    fingerprint=_fp(AnomalyKind.unaccounted_distance, fill.id),
                    fill_id=fill.id, truck_id=truck.id, driver_id=fill.driver_id,
                    kind=AnomalyKind.unaccounted_distance,
                    severity=(
                        AnomalySeverity.investigate
                        if pct_unaccounted >= settings.UNACCOUNTED_KM_PCT * 2
                        else AnomalySeverity.review
                    ),
                    occurred_at=_aware(fill.filled_at),
                    expected_value=seg.logged_trip_km, actual_value=seg.distance_km,
                    deviation_pct=pct_unaccounted,
                    excess_liters=baseline.expected_liters(unaccounted),
                    detail=(
                        f"{seg.distance_km:,.0f} km on the odometer but only "
                        f"{seg.logged_trip_km:,.0f} km of dispatched trips — "
                        f"{unaccounted:,.0f} km unexplained."
                    ),
                ))

    out.extend(detect_drift(truck, segments))
    return out


def detect_drift(truck: Truck, segments: list[Segment]) -> list[Candidate]:
    """A truck quietly getting thirstier month after month.

    This is deliberately NOT in the misuse family. Consumption that
    creeps up across many segments is injectors, tyre pressure, a
    clogged filter or a dragging brake — blaming a driver for that is
    both wrong and the fastest way to lose the yard's cooperation. It is
    raised for the workshop, and the UI files it separately.

    A single event can't trigger it: the comparison is between two
    windows of medians, so one bad fill moves neither side.
    """
    window = settings.DRIFT_WINDOW_SEGMENTS
    if len(segments) < window * 2:
        return []

    plausible = [
        s
        for s in segments
        if settings.MIN_PLAUSIBLE_L_PER_100KM
        <= s.adjusted_l_per_100km
        <= settings.MAX_PLAUSIBLE_L_PER_100KM
    ]
    if len(plausible) < window * 2:
        return []

    older = statistics.median([s.adjusted_l_per_100km for s in plausible[-window * 2 : -window]])
    recent = statistics.median([s.adjusted_l_per_100km for s in plausible[-window:]])
    if not older:
        return []

    change = (recent - older) / older * 100
    if change < settings.DRIFT_PCT:
        return []

    latest = plausible[-1]
    # Monthly fingerprint: the condition persists for weeks, and a flag
    # that re-raises itself on every new fill is noise, not a signal.
    period = latest.ended_at.strftime("%Y-%m")
    return [Candidate(
        fingerprint=f"{AnomalyKind.efficiency_drift.value}:{truck.id}:{period}",
        fill_id=None, truck_id=truck.id, driver_id=None,
        kind=AnomalyKind.efficiency_drift, severity=AnomalySeverity.review,
        occurred_at=latest.ended_at,
        expected_value=older, actual_value=recent, deviation_pct=change,
        detail=(
            f"Consumption has drifted from {older:.1f} to {recent:.1f} L/100km over the "
            f"last {window} runs ({change:.0f}% worse). That pattern is mechanical — "
            "injectors, air filter, tyre pressure or a binding brake — not a driver."
        ),
    )]


# ── Persistence ──────────────────────────────────────────────────

async def recompute_truck(db: AsyncSession, truck_id: uuid.UUID) -> list[Anomaly]:
    """Rebuild baseline and anomalies for one truck from current data.

    Called after any change to that truck's fills or trips. Cheap enough
    to run inline: a truck accumulates a few hundred fills a year.

    Returns the anomalies raised for the first time by this run, so the
    caller can alert on them without re-notifying anything already seen.
    """
    truck = (
        await db.execute(select(Truck).where(Truck.id == truck_id))
    ).scalar_one_or_none()
    if truck is None:
        return []

    fills = list(
        (
            await db.execute(
                live_fills()
                .where(FuelFill.truck_id == truck_id)
                .order_by(FuelFill.filled_at)
            )
        ).scalars()
    )
    existing = list(
        (
            await db.execute(select(Anomaly).where(Anomaly.truck_id == truck_id))
        ).scalars()
    )
    by_fingerprint = {a.fingerprint: a for a in existing}

    # A fill someone has confirmed as real misuse must not teach the
    # baseline that its consumption is normal — otherwise repeated theft
    # slowly legitimises itself.
    excluded = {
        a.fill_id
        for a in existing
        if a.status == AnomalyStatus.confirmed and a.fill_id is not None
    }

    segments = await build_segments(db, truck_id)
    baseline = compute_baseline(truck, segments, excluded)

    trip_count = len(
        list((await db.execute(select(Trip.id).where(Trip.truck_id == truck_id))).scalars())
    )
    candidates = detect(truck, fills, segments, baseline, truck_uses_trips=trip_count > 0)

    # Upsert on fingerprint — a re-run refreshes the numbers but never
    # overwrites the decision a human already made about a flag.
    seen: set[str] = set()
    raised: list[Anomaly] = []
    for c in candidates:
        seen.add(c.fingerprint)
        row = by_fingerprint.get(c.fingerprint)
        if row is None:
            fresh = Anomaly(
                fingerprint=c.fingerprint, fill_id=c.fill_id, truck_id=c.truck_id,
                driver_id=c.driver_id, kind=c.kind, severity=c.severity,
                status=AnomalyStatus.open, expected_value=c.expected_value,
                actual_value=c.actual_value, deviation_pct=c.deviation_pct,
                z_score=c.z_score, excess_liters=c.excess_liters, detail=c.detail,
                occurred_at=c.occurred_at,
            )
            db.add(fresh)
            raised.append(fresh)
        else:
            row.severity = c.severity
            row.expected_value = c.expected_value
            row.actual_value = c.actual_value
            row.deviation_pct = c.deviation_pct
            row.z_score = c.z_score
            row.excess_liters = c.excess_liters
            row.detail = c.detail
            row.occurred_at = c.occurred_at

    # Anomalies are derived, not recorded: once the data no longer
    # produces a flag (a typo was fixed, a missing trip was logged), the
    # flag is void and goes away along with any note on it.
    for fingerprint, row in by_fingerprint.items():
        if fingerprint not in seen:
            await db.delete(row)

    stored = (
        await db.execute(select(TruckBaseline).where(TruckBaseline.truck_id == truck_id))
    ).scalar_one_or_none()
    if stored is None:
        stored = TruckBaseline(truck_id=truck_id)
        db.add(stored)
    stored.median_l_per_100km = baseline.median
    stored.mad = baseline.mad
    stored.sample_count = baseline.sample_count
    stored.is_learned = baseline.is_learned
    stored.computed_at = datetime.now(timezone.utc)

    await db.commit()
    return await _reload(db, raised)


async def _reload(db: AsyncSession, raised: list[Anomaly]) -> list[Anomaly]:
    """Re-select freshly-inserted anomalies so their relationships are loaded.

    An object built in Python and added to the session has no loaded
    `truck`/`driver`, and touching one afterwards triggers a lazy load —
    which raises MissingGreenlet under async SQLAlchemy. Callers format
    these into alert text, so they must come back fully populated.
    """
    if not raised:
        return []
    fingerprints = [a.fingerprint for a in raised]
    return list(
        (
            await db.execute(
                select(Anomaly).where(Anomaly.fingerprint.in_(fingerprints))
            )
        ).scalars()
    )


# ── Yard tank ────────────────────────────────────────────────────

async def recompute_tank(db: AsyncSession) -> list[Anomaly]:
    """Reconcile the storage tank between consecutive dips.

    Per-truck analysis can only ever audit fuel that somebody recorded
    as dispensed. This closes the other half: whatever was in the tank,
    plus what was delivered, minus what the pump logged going out, has
    to be what is in there now. A shortfall is loss inside the yard —
    unmetered draw-offs, a leaking line, or fills that were never
    written down at all.
    """
    dips = list(
        (await db.execute(select(TankDip).order_by(TankDip.measured_at))).scalars()
    )
    existing = list(
        (
            await db.execute(
                select(Anomaly).where(Anomaly.kind == AnomalyKind.tank_shortfall)
            )
        ).scalars()
    )
    by_fingerprint = {a.fingerprint: a for a in existing}

    deliveries = list(
        (await db.execute(select(TankDelivery).order_by(TankDelivery.delivered_at))).scalars()
    )
    fills = list((await db.execute(live_fills().order_by(FuelFill.filled_at))).scalars())

    seen: set[str] = set()
    raised: list[Anomaly] = []

    for prev, curr in zip(dips, dips[1:]):
        start, end = _aware(prev.measured_at), _aware(curr.measured_at)
        delivered = sum(
            float(d.liters) for d in deliveries if start < _aware(d.delivered_at) <= end
        )
        dispensed = sum(
            float(f.liters) for f in fills if start < _aware(f.filled_at) <= end
        )
        expected_close = float(prev.liters) + delivered - dispensed
        actual_close = float(curr.liters)
        # Negative = less diesel present than the paperwork says.
        variance = actual_close - expected_close
        throughput = max(delivered, dispensed, 1.0)
        variance_pct = abs(variance) / throughput * 100

        if (
            abs(variance) < settings.TANK_VARIANCE_ABS_L
            or variance_pct < settings.TANK_VARIANCE_PCT
        ):
            continue

        short = variance < 0
        fingerprint = f"{AnomalyKind.tank_shortfall.value}:{curr.id}"
        seen.add(fingerprint)
        detail = (
            f"Tank should hold {expected_close:,.0f} L "
            f"({float(prev.liters):,.0f} opening + {delivered:,.0f} delivered − "
            f"{dispensed:,.0f} dispensed) but measured {actual_close:,.0f} L — "
            f"{abs(variance):,.0f} L "
            + ("missing." if short else "more than accounted for; check for an unlogged delivery.")
        )

        row = by_fingerprint.get(fingerprint)
        severity = (
            AnomalySeverity.investigate
            if short and variance_pct >= settings.TANK_VARIANCE_PCT * 2
            else AnomalySeverity.review
        )
        if row is None:
            fresh = Anomaly(
                fingerprint=fingerprint, fill_id=None, truck_id=None, driver_id=None,
                kind=AnomalyKind.tank_shortfall, severity=severity,
                status=AnomalyStatus.open,
                expected_value=expected_close, actual_value=actual_close,
                deviation_pct=variance_pct,
                excess_liters=abs(variance) if short else None,
                detail=detail, occurred_at=end,
            )
            db.add(fresh)
            raised.append(fresh)
        else:
            row.severity = severity
            row.expected_value = expected_close
            row.actual_value = actual_close
            row.deviation_pct = variance_pct
            row.excess_liters = abs(variance) if short else None
            row.detail = detail
            row.occurred_at = end

    for fingerprint, row in by_fingerprint.items():
        if fingerprint not in seen:
            await db.delete(row)

    await db.commit()
    return await _reload(db, raised)


async def recompute_all(db: AsyncSession) -> int:
    truck_ids = list((await db.execute(select(Truck.id))).scalars())
    for tid in truck_ids:
        await recompute_truck(db, tid)
    await recompute_tank(db)
    return len(truck_ids)
