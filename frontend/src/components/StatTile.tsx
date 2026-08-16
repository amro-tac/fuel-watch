interface Props {
  label: string;
  value: string;
  sub?: string;
  delta?: { text: string; good: boolean } | null;
  /** The one focal metric per view — bigger type, more room. Use once. */
  hero?: boolean;
  /** Tints the hero when there is something to answer for. */
  alarm?: boolean;
}

export default function StatTile({ label, value, sub, delta, hero, alarm }: Props) {
  return (
    <div
      className={`rounded-lg border bg-[var(--viz-surface)] ${
        hero ? "px-6 py-5" : "px-5 py-4"
      } ${
        alarm
          ? "border-[color-mix(in_srgb,var(--flag-investigate)_35%,var(--border))]"
          : "border-[var(--border)]"
      }`}
    >
      <div
        className={`uppercase tracking-wide text-[var(--viz-ink-muted)] ${
          hero ? "text-[11px]" : "text-[10px]"
        }`}
      >
        {label}
      </div>
      <div
        className={`font-semibold tnum ${hero ? "mt-2 text-[40px] leading-none" : "mt-1.5 text-xl"}`}
        style={{ color: alarm ? "var(--flag-investigate)" : "var(--viz-ink)" }}
      >
        {value}
      </div>
      {/* Inline flow rather than flex, so a long sub wraps as a sentence
          instead of hanging indented beside the delta. */}
      <div className={hero ? "mt-2.5 text-[13px] leading-relaxed" : "mt-1 text-xs"}>
        {delta && (
          <span
            className="me-1.5 font-medium tnum"
            style={{ color: delta.good ? "var(--flag-ok)" : "var(--viz-ink-secondary)" }}
          >
            {delta.text}
          </span>
        )}
        {sub && <span className="text-[var(--viz-ink-muted)]">{sub}</span>}
      </div>
    </div>
  );
}
