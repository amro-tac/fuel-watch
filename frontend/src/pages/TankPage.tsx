import { useEffect, useState } from "react";
import { api, downloadFile } from "../api/client";
import type { TankOverview } from "../api/client";
import Card from "../components/Card";
import Modal from "../components/Modal";
import StatTile from "../components/StatTile";
import { Button, Field, inputClass } from "../components/Field";
import { canEdit } from "../lib/auth";
import { useLanguage } from "../lib/LanguageContext";
import { fullDate, liters, money, num, toLocalInput } from "../lib/format";

export default function TankPage() {
  const { t, lang } = useLanguage();
  const [data, setData] = useState<TankOverview | null>(null);
  const [form, setForm] = useState<"delivery" | "dip" | null>(null);
  const editable = canEdit();

  function load() {
    api.get<TankOverview>("/tank?days=90").then(setData).catch(() => setData(null));
  }

  useEffect(load, []);

  if (!data) return <p className="text-sm text-[var(--text-muted)]">{t.loading}</p>;

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">{t.tankTitle}</h1>
          <p className="mt-0.5 text-sm text-[var(--text-muted)]">{t.tankSubtitle}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="ghost"
            onClick={() => downloadFile("/export/tank.csv?days=90", "fuelwatch-tank.csv")}
          >
            ↓ {t.exportTank}
          </Button>
          {editable && (
            <>
              <Button variant="ghost" onClick={() => setForm("dip")}>
                + {t.addDip}
              </Button>
              <Button onClick={() => setForm("delivery")}>+ {t.addDelivery}</Button>
            </>
          )}
        </div>
      </header>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile
          label={t.tankLevel}
          value={liters(data.current_level)}
          sub={data.last_dip_at ? fullDate(data.last_dip_at, lang) : undefined}
        />
        <StatTile
          label={t.tankDelivered}
          value={liters(data.delivered_liters)}
          sub={money(data.delivered_cost, data.currency)}
        />
        <StatTile label={t.tankDispensed} value={liters(data.dispensed_liters)} />
        <StatTile
          label={t.tankUnreconciled}
          alarm={data.unreconciled_liters > 0}
          value={liters(data.unreconciled_liters)}
          sub={t.tankUnreconciledSub}
          delta={
            data.unreconciled_cost > 0
              ? { text: money(data.unreconciled_cost, data.currency), good: false }
              : null
          }
        />
      </div>

      {/* Why this page exists at all — the blind spot it closes isn't
          obvious from the numbers alone. */}
      <section className="rounded-lg border border-[var(--border)] bg-[var(--diesel-wash)] px-5 py-4">
        <p className="max-w-3xl text-[13px] leading-relaxed text-[var(--text-secondary)]">
          {t.tankWhy}
        </p>
      </section>

      <Card title={t.tankWindows} sub={t.tankWindowsSub} flush>
        {data.windows.length === 0 ? (
          <p className="px-5 py-10 text-center text-sm text-[var(--text-muted)]">{t.noDips}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                  <th className="px-5 py-2.5 text-start font-medium">{t.measuredAt}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colOpening}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colDelivered}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colDispensed}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colExpected}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colMeasured}</th>
                  <th className="px-5 py-2.5 text-end font-medium">{t.colVariance}</th>
                </tr>
              </thead>
              <tbody>
                {data.windows.map((w) => (
                  <tr
                    key={w.closed_at}
                    className="border-b border-[var(--border)] last:border-0"
                    style={
                      w.is_flagged
                        ? { background: "var(--flag-investigate-wash)" }
                        : undefined
                    }
                  >
                    <td className="whitespace-nowrap px-5 py-2.5 text-[var(--text-secondary)]">
                      {fullDate(w.closed_at, lang)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {num(w.opening_liters)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {w.delivered_liters > 0 ? num(w.delivered_liters) : "—"}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {num(w.dispensed_liters)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end">{num(w.expected_closing)}</td>
                    <td className="tnum px-3 py-2.5 text-end font-medium">
                      {num(w.actual_closing)}
                    </td>
                    <td className="px-5 py-2.5 text-end">
                      {w.is_flagged ? (
                        <span
                          className="tnum font-semibold"
                          style={{ color: "var(--flag-investigate)" }}
                        >
                          {num(w.variance_liters, 1)} L
                        </span>
                      ) : (
                        <span
                          className="text-[11px] text-[var(--text-muted)]"
                          title={`${num(w.variance_liters, 1)} L`}
                        >
                          {t.withinTolerance}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title={t.tankLedger} flush>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                <th className="px-5 py-2.5 text-start font-medium">{t.measuredAt}</th>
                <th className="px-3 py-2.5 text-start font-medium">{t.dipMethod}</th>
                <th className="px-3 py-2.5 text-start font-medium">{t.supplier}</th>
                <th className="px-3 py-2.5 text-start font-medium">{t.invoiceNo}</th>
                <th className="px-3 py-2.5 text-end font-medium">{t.liters}</th>
                <th className="px-5 py-2.5 text-end font-medium">{t.colCost}</th>
              </tr>
            </thead>
            <tbody>
              {[
                ...data.deliveries.map((d) => ({
                  key: d.id,
                  when: d.delivered_at,
                  kind: t.tankDelivered,
                  supplier: d.supplier,
                  invoice: d.invoice_no,
                  liters: d.liters,
                  cost: d.cost,
                })),
                ...data.dips.map((d) => ({
                  key: d.id,
                  when: d.measured_at,
                  kind: t.dipMethodLabel[d.method],
                  supplier: null,
                  invoice: null,
                  liters: d.liters,
                  cost: null,
                })),
              ]
                .sort((a, b) => b.when.localeCompare(a.when))
                .map((row) => (
                  <tr key={row.key} className="border-b border-[var(--border)] last:border-0">
                    <td className="whitespace-nowrap px-5 py-2.5 text-[var(--text-secondary)]">
                      {fullDate(row.when, lang)}
                    </td>
                    <td className="px-3 py-2.5">{row.kind}</td>
                    <td className="px-3 py-2.5 text-[var(--text-secondary)]">
                      {row.supplier ?? "—"}
                    </td>
                    <td className="tnum px-3 py-2.5 text-[var(--text-muted)]">
                      {row.invoice ?? "—"}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end font-medium">{num(row.liters)}</td>
                    <td className="tnum px-5 py-2.5 text-end text-[var(--text-secondary)]">
                      {row.cost !== null ? money(row.cost, data.currency) : "—"}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </Card>

      {form && (
        <TankForm
          kind={form}
          onClose={() => setForm(null)}
          onSaved={() => {
            setForm(null);
            load();
          }}
        />
      )}
    </div>
  );
}

function TankForm({
  kind,
  onClose,
  onSaved,
}: {
  kind: "delivery" | "dip";
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLanguage();
  const [when, setWhen] = useState(toLocalInput(new Date()));
  const [litersValue, setLiters] = useState("");
  const [supplier, setSupplier] = useState("");
  const [invoice, setInvoice] = useState("");
  const [price, setPrice] = useState("");
  const [method, setMethod] = useState("dipstick");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (kind === "delivery") {
        await api.post("/tank/deliveries", {
          delivered_at: new Date(when).toISOString(),
          liters: Number(litersValue),
          supplier: supplier || null,
          invoice_no: invoice || null,
          price_per_liter: price === "" ? null : Number(price),
          notes: notes || null,
        });
      } else {
        await api.post("/tank/dips", {
          measured_at: new Date(when).toISOString(),
          liters: Number(litersValue),
          method,
          notes: notes || null,
        });
      }
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={kind === "delivery" ? t.addDelivery : t.addDip} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5">
        <Field label={kind === "delivery" ? t.deliveredAt : t.measuredAt}>
          <input
            type="datetime-local"
            value={when}
            onChange={(e) => setWhen(e.target.value)}
            className={inputClass}
            required
          />
        </Field>

        <Field label={t.litersLabel}>
          <input
            type="number"
            step="0.1"
            min="0"
            value={litersValue}
            onChange={(e) => setLiters(e.target.value)}
            className={inputClass}
            required
            autoFocus
          />
        </Field>

        {kind === "delivery" ? (
          <>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t.supplier}>
                <input
                  value={supplier}
                  onChange={(e) => setSupplier(e.target.value)}
                  className={inputClass}
                />
              </Field>
              <Field label={t.invoiceNo}>
                <input
                  value={invoice}
                  onChange={(e) => setInvoice(e.target.value)}
                  className={inputClass}
                />
              </Field>
            </div>
            <Field label={t.pricePerLiter}>
              <input
                type="number"
                step="0.001"
                min="0"
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                className={inputClass}
              />
            </Field>
          </>
        ) : (
          <Field label={t.dipMethod}>
            <select
              value={method}
              onChange={(e) => setMethod(e.target.value)}
              className={inputClass}
            >
              {["dipstick", "gauge", "sensor"].map((m) => (
                <option key={m} value={m}>
                  {t.dipMethodLabel[m]}
                </option>
              ))}
            </select>
          </Field>
        )}

        <Field label={`${t.notes} (${t.optional})`}>
          <input value={notes} onChange={(e) => setNotes(e.target.value)} className={inputClass} />
        </Field>

        {error && (
          <p className="text-xs" style={{ color: "var(--flag-investigate)" }}>
            {error}
          </p>
        )}

        <div className="flex justify-end gap-2 pt-1">
          <Button type="button" variant="ghost" onClick={onClose}>
            {t.cancel}
          </Button>
          <Button type="submit" disabled={busy}>
            {busy ? t.saving : t.save}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
