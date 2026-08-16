import { useState } from "react";
import type { TrendPoint } from "../api/client";
import { useLanguage } from "../lib/LanguageContext";
import { km as fmtKm, liters as fmtLiters, rate, shortDate } from "../lib/format";

/** Weekly fleet consumption against the period's own average.
 *
 *  One series, so no legend — the card title names it. The shaded band
 *  is ±10% of the period average: inside it is ordinary week-to-week
 *  scatter, and the eye only has to notice what leaves it. */

const W = 720;
const H = 260;
const PAD = { top: 14, right: 20, bottom: 26, left: 40 };

export default function TrendChart({ points }: { points: TrendPoint[] }) {
  const { t, lang } = useLanguage();
  const [active, setActive] = useState<number | null>(null);

  if (points.length < 2) {
    return <p className="py-8 text-center text-sm text-[var(--text-muted)]">{t.noData}</p>;
  }

  const values = points.map((p) => p.l_per_100km);
  const avg = values.reduce((a, b) => a + b, 0) / values.length;
  const lo = Math.min(...values, avg * 0.9);
  const hi = Math.max(...values, avg * 1.1);
  const pad = (hi - lo) * 0.25 || 1;
  const yMin = lo - pad;
  const yMax = hi + pad;

  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (i / (points.length - 1)) * plotW;
  const y = (v: number) => PAD.top + (1 - (v - yMin) / (yMax - yMin)) * plotH;

  const path = points.map((p, i) => `${i === 0 ? "M" : "L"}${x(i)},${y(p.l_per_100km)}`).join(" ");
  // Evenly spaced, and never on the average — the dashed line already
  // labels that value, and a tick sitting on it just crowds the gutter.
  const ticks = [0.15, 0.5, 0.85].map((f) => yMin + (yMax - yMin) * f);
  const last = points[points.length - 1];

  return (
    <div dir="ltr" className="relative">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full"
        role="img"
        aria-label={`${t.trendTitle} — ${t.trendSub}`}
        onMouseLeave={() => setActive(null)}
      >
        {/* Ordinary-scatter band around the period average */}
        <rect
          x={PAD.left}
          y={y(avg * 1.1)}
          width={plotW}
          height={Math.max(y(avg * 0.9) - y(avg * 1.1), 1)}
          fill="var(--diesel-wash)"
        />
        <line
          x1={PAD.left}
          x2={W - PAD.right}
          y1={y(avg)}
          y2={y(avg)}
          stroke="var(--diesel)"
          strokeWidth={1}
          strokeDasharray="3 3"
          opacity={0.5}
        />
        {/* Above the band, not on the average line — on the line it sits
            in the data's path and collides with the first few points. */}
        <text
          x={PAD.left + 4}
          y={y(avg * 1.1) - 5}
          textAnchor="start"
          fontSize={10}
          fill="var(--viz-ink-muted)"
        >
          {t.fleetBand} {rate(avg)}
        </text>

        {ticks.map((v) => (
          <g key={v}>
            <line
              x1={PAD.left}
              x2={W - PAD.right}
              y1={y(v)}
              y2={y(v)}
              stroke="var(--viz-grid)"
              strokeWidth={1}
            />
            <text
              x={PAD.left - 8}
              y={y(v) + 3}
              textAnchor="end"
              fontSize={10}
              fill="var(--viz-ink-muted)"
              className="tnum"
            >
              {rate(v)}
            </text>
          </g>
        ))}

        <path d={path} fill="none" stroke="var(--series-1)" strokeWidth={2} strokeLinejoin="round" />

        {points.map((p, i) => (
          <g key={p.week_start}>
            <circle
              cx={x(i)}
              cy={y(p.l_per_100km)}
              r={active === i ? 5 : 3.5}
              fill="var(--series-1)"
              stroke="var(--viz-surface)"
              strokeWidth={2}
            />
            {/* Hit target well beyond the mark itself */}
            <rect
              x={x(i) - plotW / points.length / 2}
              y={PAD.top}
              width={plotW / points.length}
              height={plotH}
              fill="transparent"
              onMouseEnter={() => setActive(i)}
            />
          </g>
        ))}

        {/* Direct label on the latest point — the one number worth
            reading without hovering */}
        <text
          x={x(points.length - 1)}
          y={y(last.l_per_100km) - 11}
          textAnchor="end"
          fontSize={11}
          fontWeight={600}
          fill="var(--text-primary)"
          className="tnum"
        >
          {rate(last.l_per_100km)}
        </text>

        {points.map((p, i) =>
          i % Math.ceil(points.length / 7) === 0 ? (
            <text
              key={p.week_start}
              x={x(i)}
              y={H - 8}
              textAnchor="middle"
              fontSize={10}
              fill="var(--viz-ink-muted)"
            >
              {shortDate(p.week_start, lang)}
            </text>
          ) : null
        )}

        {active !== null && (
          <line
            x1={x(active)}
            x2={x(active)}
            y1={PAD.top}
            y2={PAD.top + plotH}
            stroke="var(--viz-baseline)"
            strokeWidth={1}
          />
        )}
      </svg>

      {active !== null && (
        <div
          className="pointer-events-none absolute top-1 rounded-md border border-[var(--border)] bg-[var(--viz-surface)] px-2.5 py-1.5 text-[11px] shadow-sm"
          style={{
            left: `${(x(active) / W) * 100}%`,
            transform:
              active > points.length / 2 ? "translateX(-105%)" : "translateX(5%)",
          }}
        >
          <div className="font-medium text-[var(--text-primary)]">
            {shortDate(points[active].week_start, lang)}
          </div>
          <div className="tnum mt-0.5 text-[var(--text-secondary)]">
            {rate(points[active].l_per_100km)} {t.perHundred}
          </div>
          <div className="tnum text-[var(--text-muted)]">
            {fmtLiters(points[active].liters)} · {fmtKm(points[active].km)}
          </div>
        </div>
      )}
    </div>
  );
}
