import type { ReactNode } from "react";

interface Props {
  title?: string;
  sub?: string;
  action?: ReactNode;
  children: ReactNode;
  /** Removes the body padding — for tables that own their own edges. */
  flush?: boolean;
}

export default function Card({ title, sub, action, children, flush }: Props) {
  return (
    <section className="rounded-lg border border-[var(--border)] bg-[var(--viz-surface)]">
      {(title || action) && (
        <header className="flex items-start justify-between gap-4 px-5 pt-4 pb-3">
          <div className="min-w-0">
            {title && (
              <h2 className="text-[15px] font-semibold text-[var(--text-primary)]">{title}</h2>
            )}
            {sub && <p className="mt-0.5 text-xs text-[var(--text-muted)]">{sub}</p>}
          </div>
          {action}
        </header>
      )}
      <div className={flush ? "" : "px-5 pb-5"}>{children}</div>
    </section>
  );
}
