import type { Severity } from "../api/client";

/** Severity always ships as colour + word. Colour alone would be
 *  unreadable to a colour-blind dispatcher, and this is the one place
 *  in the app where getting it wrong costs somebody their job. */
export default function SeverityBadge({ severity, label }: { severity: Severity; label: string }) {
  const investigate = severity === "investigate";
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-[11px] font-medium"
      style={{
        background: investigate ? "var(--flag-investigate-wash)" : "var(--flag-review-wash)",
        color: investigate ? "var(--flag-investigate)" : "#a8532c",
      }}
    >
      <span
        className="inline-block h-1.5 w-1.5 rounded-full"
        style={{ background: investigate ? "var(--flag-investigate)" : "var(--flag-review)" }}
      />
      {label}
    </span>
  );
}
