import { useState } from "react";
import type { Fill } from "../api/client";
import { useLanguage } from "../lib/LanguageContext";
import { liters as fmtLiters, km as fmtKm, pct, rate, shortDate } from "../lib/format";

/** The fill ledger.
 *
 *  Every bar is drawn on its own expected value, not on a shared litre
 *  scale — so the "expected" mark lands on the same vertical line in
 *  every row, and an overshoot is a physical thing sticking out past a
 *  straight edge. A 90-litre run and a 300-litre run become directly
 *  comparable, which a raw litre bar chart can never do.
 *
 *  Excess is drawn in the flag colour with a 2px gap from the amber, so
 *  the two segments never read as one mark. */

const EXPECTED_X = 0.6; // where the expected mark sits, as a fraction of the track
const MAX_RATIO = 1 / EXPECTED_X; // anything beyond this is clamped and marked

export default function LedgerStrip({ fills }: { fills: Fill[] }) {
  const { t, lang } = useLanguage();
  const [hover, setHover] = useState<string | null>(null);

  const scored = fills.filter((f) => f.expected_liters !== null && f.expected_liters > 0);
  if (scored.length === 0) {
    return <p className="py-6 text-center text-sm text-[var(--text-muted)]">{t.noData}</p>;
  }

  return (
    <div>
      <div className="mb-3 flex items-center gap-2 text-[11px] text-[var(--text-muted)]">
        <span className="inline-block h-2 w-4 rounded-sm bg-[var(--series-1)]" />
        {t.ledgerLegend}
      </div>

      {/* Capped height so a long history doesn't stretch this card and
          leave the chart beside it swimming in empty space. */}
      <ol className="max-h-[300px] space-y-[3px] overflow-y-auto pe-1">
        {scored.map((f, i) => {
          const expected = f.expected_liters as number;
          const ratio = f.liters / expected;
          const clamped = Math.min(ratio, MAX_RATIO);
          const barPct = clamped * EXPECTED_X * 100;
          const overPct = Math.max(barPct - EXPECTED_X * 100, 0);
          const isOver = ratio > 1;
          const flagged = f.flag !== null;

          return (
            <li
              key={f.id}
              // 64px on the date column: Arabic month names ("أغسطس")
              // need the room, and a wrapped date breaks the row rhythm.
              className="animate-row-in grid grid-cols-[64px_74px_1fr_118px] items-center gap-3 rounded px-1.5 py-1 transition-colors hover:bg-black/[0.025]"
              style={{ animationDelay: `${Math.min(i, 12) * 18}ms` }}
              onMouseEnter={() => setHover(f.id)}
              onMouseLeave={() => setHover(null)}
            >
              <span className="truncate text-[11px] text-[var(--text-muted)]">
                {shortDate(f.filled_at, lang)}
              </span>
              <span className="truncate text-[11px] font-medium text-[var(--text-secondary)] tnum">
                {f.truck_plate}
              </span>

              {/* The track. dir=ltr so bars always grow away from the
                  expected mark the same way in both languages. */}
              <div dir="ltr" className="relative h-[18px]" title={f.driver_name}>
                {/* Normal zone — everything up to expected */}
                <div
                  className="absolute inset-y-0 left-0 rounded-sm bg-[var(--diesel-wash)]"
                  style={{ width: `${EXPECTED_X * 100}%` }}
                />
                {/* The expected mark: the straight edge overshoots break */}
                <div
                  className="absolute inset-y-[-2px] w-px bg-[var(--border-strong)]"
                  style={{ left: `${EXPECTED_X * 100}%` }}
                />
                {/* Litres actually used */}
                <div
                  className="absolute inset-y-[3px] left-0 rounded-sm bg-[var(--series-1)] transition-[width] duration-300"
                  style={{ width: `${Math.min(barPct, EXPECTED_X * 100)}%` }}
                />
                {isOver && (
                  <div
                    className="absolute inset-y-[3px] rounded-e-sm transition-[width] duration-300"
                    style={{
                      // +2px offset keeps a surface gap between the two segments
                      left: `calc(${EXPECTED_X * 100}% + 2px)`,
                      width: `calc(${overPct}% - 2px)`,
                      background: flagged
                        ? "var(--flag-investigate)"
                        : "var(--flag-review)",
                    }}
                  />
                )}
                {ratio > MAX_RATIO && (
                  <span className="absolute right-0 top-1/2 -translate-y-1/2 text-[10px] font-bold text-[var(--flag-investigate)]">
                    ›
                  </span>
                )}
              </div>

              <div className="flex items-baseline justify-end gap-2 text-xs">
                <span className="tnum font-medium text-[var(--text-primary)]">
                  {fmtLiters(f.liters)}
                </span>
                <span
                  className="tnum w-[52px] text-end"
                  style={{
                    color: flagged
                      ? "var(--flag-investigate)"
                      : isOver
                        ? "var(--text-secondary)"
                        : "var(--flag-ok)",
                  }}
                >
                  {pct(f.deviation_pct)}
                </span>
              </div>

              {hover === f.id && (
                <div className="col-span-4 -mt-0.5 ps-[136px] text-[11px] text-[var(--text-muted)]">
                  {f.driver_name} · {fmtKm(f.distance_km)} · {rate(f.l_per_100km)}{" "}
                  {t.perHundred} ({t.expected} {rate(f.expected_l_per_100km)})
                  {f.unaccounted_km !== null && f.unaccounted_km > 1 && (
                    <span style={{ color: "var(--flag-investigate)" }}>
                      {" "}
                      · {fmtKm(f.unaccounted_km)} {t.unaccountedKm.toLowerCase()}
                    </span>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
