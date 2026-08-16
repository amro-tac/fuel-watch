import { useEffect, useState } from "react";
import { api, downloadFile } from "../api/client";
import type { Anomaly, AnomalyCategory, AnomalyStatus } from "../api/client";
import Modal from "../components/Modal";
import SeverityBadge from "../components/SeverityBadge";
import { Button, Field, inputClass } from "../components/Field";
import { canEdit } from "../lib/auth";
import { useLanguage } from "../lib/LanguageContext";
import { fullDate, liters, num, rate } from "../lib/format";

const FILTERS: (AnomalyStatus | "all")[] = ["open", "confirmed", "cleared", "all"];
const CATEGORIES: (AnomalyCategory | "all")[] = ["all", "misuse", "yard", "maintenance", "data"];

export default function FlagsPage() {
  const { t, lang } = useLanguage();
  const [rows, setRows] = useState<Anomaly[]>([]);
  const [filter, setFilter] = useState<AnomalyStatus | "all">("open");
  const [category, setCategory] = useState<AnomalyCategory | "all">("all");
  const [active, setActive] = useState<Anomaly | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const editable = canEdit();

  function load() {
    const params = new URLSearchParams();
    if (filter !== "all") params.set("status", filter);
    if (category !== "all") params.set("category", category);
    const q = params.toString();
    api
      .get<Anomaly[]>(`/anomalies${q ? `?${q}` : ""}`)
      .then(setRows)
      .catch(() => setRows([]));
  }

  useEffect(load, [filter, category]);

  async function resolve(status: AnomalyStatus) {
    if (!active) return;
    setBusy(true);
    try {
      await api.post(`/anomalies/${active.id}/resolve`, {
        status,
        resolution_note: note || null,
      });
      setActive(null);
      setNote("");
      load();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">{t.flagsTitle}</h1>
          <p className="mt-0.5 text-sm text-[var(--text-muted)]">{t.flagsSubtitle}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-md border border-[var(--border)] bg-[var(--viz-surface)] p-0.5">
            {FILTERS.map((f) => (
              <button
                key={f}
                onClick={() => setFilter(f)}
                className={`rounded px-2.5 py-1 text-xs transition-colors ${
                  filter === f
                    ? "bg-[var(--diesel)] font-medium text-white"
                    : "text-[var(--text-secondary)] hover:bg-black/[0.04]"
                }`}
              >
                {f === "all" ? t.statusFilterAll : t.statusLabel[f]}
              </button>
            ))}
          </div>
          <Button
            variant="ghost"
            onClick={() => downloadFile("/export/anomalies.csv?days=90", "fuelwatch-flags.csv")}
          >
            ↓ {t.exportLabel}
          </Button>
        </div>
      </header>

      {/* Category tabs. A drifting truck and a mistyped odometer are not
          the same problem as diesel going missing, and putting them in
          one list is how the whole queue starts getting ignored. */}
      <div className="flex flex-wrap gap-1 border-b border-[var(--border)]">
        {CATEGORIES.map((c) => (
          <button
            key={c}
            onClick={() => setCategory(c)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm transition-colors ${
              category === c
                ? "border-[var(--diesel)] font-medium text-[var(--text-primary)]"
                : "border-transparent text-[var(--text-muted)] hover:text-[var(--text-secondary)]"
            }`}
          >
            {c === "all" ? t.categoryAll : t.categoryLabel[c]}
          </button>
        ))}
      </div>

      {category === "maintenance" && (
        <p className="rounded-lg border border-[var(--border)] bg-[var(--diesel-wash)] px-5 py-3 text-[13px] leading-relaxed text-[var(--text-secondary)]">
          {t.maintenanceNote}
        </p>
      )}

      {rows.length === 0 ? (
        <div className="rounded-lg border border-[var(--border)] bg-[var(--viz-surface)] px-6 py-14 text-center">
          <div className="text-2xl" style={{ color: "var(--flag-ok)" }}>
            ✓
          </div>
          <p className="mt-2 text-sm text-[var(--text-secondary)]">{t.flagsEmpty}</p>
        </div>
      ) : (
        <ol className="space-y-2">
          {rows.map((a, i) => (
            <li
              key={a.id}
              className="animate-row-in rounded-lg border border-[var(--border)] bg-[var(--viz-surface)] px-5 py-4"
              style={{ animationDelay: `${Math.min(i, 10) * 25}ms` }}
            >
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <SeverityBadge
                      severity={a.severity}
                      label={t.severityLabel[a.severity]}
                    />
                    <span className="text-[15px] font-semibold">{t.kindLabel[a.kind]}</span>
                    {a.status !== "open" && (
                      <span className="rounded bg-black/[0.06] px-1.5 py-0.5 text-[11px] text-[var(--text-secondary)]">
                        {t.statusLabel[a.status]}
                      </span>
                    )}
                  </div>

                  <p className="mt-1.5 text-[13px] leading-relaxed text-[var(--text-secondary)]">
                    {a.detail}
                  </p>

                  <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-[11px] text-[var(--text-muted)]">
                    <span className="tnum">{fullDate(a.occurred_at, lang)}</span>
                    <span className="tnum">{a.truck_plate ?? t.categoryLabel.yard}</span>
                    {a.driver_name && <span>{a.driver_name}</span>}
                    {a.z_score !== null && (
                      <span className="tnum">σ {num(a.z_score, 1)}</span>
                    )}
                    {a.expected_value !== null && a.kind === "over_consumption" && (
                      <span className="tnum">
                        {t.expected} {rate(a.expected_value)} → {rate(a.actual_value)}
                      </span>
                    )}
                  </div>

                  {a.resolution_note && (
                    <p className="mt-2 border-s-2 border-[var(--border-strong)] ps-2.5 text-[12px] italic text-[var(--text-tertiary)]">
                      {a.resolution_note}
                    </p>
                  )}
                </div>

                <div className="flex items-center gap-4">
                  {a.excess_liters !== null && (
                    <div className="text-end">
                      <div className="text-[10px] uppercase tracking-wide text-[var(--text-muted)]">
                        {t.excessLiters}
                      </div>
                      <div
                        className="tnum text-xl font-semibold"
                        style={{ color: "var(--flag-investigate)" }}
                      >
                        {liters(a.excess_liters)}
                      </div>
                    </div>
                  )}
                  {editable && (
                    <Button
                      variant="ghost"
                      onClick={() => {
                        setActive(a);
                        setNote(a.resolution_note ?? "");
                      }}
                    >
                      {a.status === "open" ? t.resolveTitle : t.reopen}
                    </Button>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ol>
      )}

      {active && (
        <Modal title={t.resolveTitle} onClose={() => setActive(null)}>
          <p className="text-[13px] leading-relaxed text-[var(--text-secondary)]">
            {active.detail}
          </p>

          <div className="mt-4">
            <Field label={t.resolutionNote}>
              <textarea
                rows={3}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                className={inputClass}
              />
            </Field>
          </div>

          <div className="mt-5 space-y-2">
            <button
              onClick={() => resolve("cleared")}
              disabled={busy}
              className="w-full rounded-md border border-[var(--border-strong)] px-3 py-2.5 text-start transition-colors hover:bg-black/[0.03] active:scale-[0.99] disabled:opacity-50"
            >
              <div className="text-sm font-medium">{t.markCleared}</div>
              <div className="text-[11px] text-[var(--text-muted)]">{t.markClearedHint}</div>
            </button>
            <button
              onClick={() => resolve("confirmed")}
              disabled={busy}
              className="w-full rounded-md border px-3 py-2.5 text-start transition-colors active:scale-[0.99] disabled:opacity-50"
              style={{
                borderColor: "color-mix(in srgb, var(--flag-investigate) 40%, transparent)",
                background: "var(--flag-investigate-wash)",
              }}
            >
              <div className="text-sm font-medium" style={{ color: "var(--flag-investigate)" }}>
                {t.markConfirmed}
              </div>
              <div className="text-[11px] text-[var(--text-secondary)]">{t.markConfirmedHint}</div>
            </button>
            {active.status !== "open" && (
              <button
                onClick={() => resolve("open")}
                disabled={busy}
                className="w-full rounded-md px-3 py-2 text-sm text-[var(--text-secondary)] transition-colors hover:bg-black/[0.03] disabled:opacity-50"
              >
                {t.reopen}
              </button>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}
