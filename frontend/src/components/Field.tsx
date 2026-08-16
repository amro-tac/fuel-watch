import type { ReactNode } from "react";

/** Shape and focus behaviour only — no colours, so a surface variant can
 *  supply its own without two equal-specificity classes fighting. */
const controlBase =
  "w-full rounded-md border px-2.5 py-1.5 text-sm outline-none transition-colors " +
  "focus:border-[var(--diesel)] focus:ring-2 focus:ring-[var(--diesel-ring)] disabled:opacity-50";

/** Inputs sit slightly darker than the surface around them — inset, not
 *  raised, because they receive content rather than present it. */
export const inputClass =
  `${controlBase} border-[var(--border-strong)] bg-[#fafbfb] text-[var(--text-primary)]`;

/** For the asphalt login panel. */
export const inputDark =
  `${controlBase} border-neutral-700 bg-[#191c1f] text-neutral-100 placeholder:text-neutral-600`;

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-[var(--text-muted)]">{hint}</span>}
    </label>
  );
}

export function Button({
  children,
  variant = "primary",
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" }) {
  const styles: Record<string, string> = {
    primary:
      "bg-[var(--diesel)] text-white hover:bg-[var(--diesel-dark)] disabled:opacity-50",
    ghost:
      "border border-[var(--border-strong)] text-[var(--text-secondary)] hover:bg-black/[0.03]",
    danger:
      "bg-[var(--flag-investigate)] text-white hover:brightness-95 disabled:opacity-50",
  };
  return (
    <button
      {...rest}
      className={`rounded-md px-3 py-1.5 text-sm font-medium transition-all duration-[120ms] active:scale-[0.97] ${styles[variant]} ${rest.className ?? ""}`}
    >
      {children}
    </button>
  );
}
