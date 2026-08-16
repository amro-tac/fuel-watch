import { useEffect, useState } from "react";
import { api, downloadFile } from "../api/client";
import type { Driver, Fill, Truck } from "../api/client";
import Card from "../components/Card";
import FillHistory from "../components/FillHistory";
import Modal from "../components/Modal";
import SeverityBadge from "../components/SeverityBadge";
import { Button, Field, inputClass } from "../components/Field";
import { canEdit } from "../lib/auth";
import { useLanguage } from "../lib/LanguageContext";
import { fullDate, km, liters, num, pct, rate, toLocalInput } from "../lib/format";

export default function FillsPage() {
  const { t, lang } = useLanguage();
  const [fills, setFills] = useState<Fill[]>([]);
  const [trucks, setTrucks] = useState<Truck[]>([]);
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [open, setOpen] = useState(false);
  const [showDeleted, setShowDeleted] = useState(false);
  const [history, setHistory] = useState<Fill | null>(null);
  const editable = canEdit();

  function load() {
    api
      .get<Fill[]>(`/fills?limit=200${showDeleted ? "&include_deleted=true" : ""}`)
      .then(setFills)
      .catch(() => setFills([]));
  }

  useEffect(load, [showDeleted]);

  useEffect(() => {
    api.get<Truck[]>("/trucks").then(setTrucks).catch(() => setTrucks([]));
    api.get<Driver[]>("/drivers").then(setDrivers).catch(() => setDrivers([]));
  }, []);

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">{t.fillsTitle}</h1>
          <p className="mt-0.5 text-sm text-[var(--text-muted)]">{t.fillsSubtitle}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={showDeleted}
              onChange={(e) => setShowDeleted(e.target.checked)}
              className="h-3.5 w-3.5 accent-[var(--diesel)]"
            />
            {t.removed}
          </label>
          <Button
            variant="ghost"
            onClick={() => downloadFile("/export/fills.csv?days=90", "fuelwatch-fills.csv")}
          >
            ↓ {t.exportLabel}
          </Button>
          {editable && <Button onClick={() => setOpen(true)}>+ {t.logFill}</Button>}
        </div>
      </header>

      <Card flush>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                <th className="px-5 py-2.5 text-start font-medium">{t.filledAt}</th>
                <th className="px-3 py-2.5 text-start font-medium">{t.truck}</th>
                <th className="px-3 py-2.5 text-start font-medium">{t.driver}</th>
                <th className="px-3 py-2.5 text-end font-medium">{t.liters}</th>
                <th className="px-3 py-2.5 text-end font-medium">{t.odometer}</th>
                <th className="px-3 py-2.5 text-end font-medium">{t.colKm}</th>
                <th className="px-3 py-2.5 text-end font-medium">{t.consumption}</th>
                <th className="px-3 py-2.5 text-end font-medium">{t.deviation}</th>
                <th className="px-3 py-2.5 text-end font-medium">{t.colFlags}</th>
                <th className="px-5 py-2.5 text-end font-medium">{t.history}</th>
              </tr>
            </thead>
            <tbody>
              {fills.length === 0 && (
                <tr>
                  <td colSpan={10} className="px-5 py-10 text-center text-[var(--text-muted)]">
                    {t.noData}
                  </td>
                </tr>
              )}
              {fills.map((f) => (
                <tr
                  key={f.id}
                  className={`border-b border-[var(--border)] transition-colors last:border-0 hover:bg-black/[0.015] ${
                    f.deleted_at ? "opacity-45" : ""
                  }`}
                >
                  <td className="whitespace-nowrap px-5 py-2.5 text-[var(--text-secondary)]">
                    {fullDate(f.filled_at, lang)}
                  </td>
                  <td className="tnum px-3 py-2.5 font-medium">
                    {f.truck_plate}
                    {f.deleted_at && (
                      <span className="ms-1.5 text-[10px] font-normal text-[var(--text-muted)] line-through">
                        {t.removed}
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-[var(--text-secondary)]">
                    {f.driver_name ?? (
                      <span className="italic text-[var(--text-muted)]">{t.noDriverOnFill}</span>
                    )}
                    {/* Where the number came from. A device-measured
                        litre and a typed one are not the same evidence,
                        and the table shouldn't pretend they are. */}
                    {f.source !== "manual" && (
                      <span
                        className="ms-1.5 rounded px-1 py-px text-[10px]"
                        style={{
                          background: "var(--diesel-wash)",
                          color: "var(--diesel)",
                        }}
                      >
                        {t.sourceLabel[f.source]}
                      </span>
                    )}
                  </td>
                  <td className="tnum px-3 py-2.5 text-end font-medium">
                    {num(f.liters, 1)}
                    {!f.is_full_tank && (
                      <span className="ms-1.5 rounded bg-black/[0.06] px-1 py-px text-[10px] font-normal text-[var(--text-muted)]">
                        {t.partial}
                      </span>
                    )}
                  </td>
                  <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                    {f.odometer_km !== null ? num(f.odometer_km) : "—"}
                  </td>
                  <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                    {f.distance_km !== null ? num(f.distance_km) : "—"}
                  </td>
                  <td className="tnum px-3 py-2.5 text-end">{rate(f.l_per_100km)}</td>
                  <td
                    className="tnum px-3 py-2.5 text-end"
                    style={{
                      color:
                        f.deviation_pct === null
                          ? "var(--text-muted)"
                          : f.deviation_pct > 10
                            ? "var(--flag-investigate)"
                            : f.deviation_pct > 0
                              ? "var(--text-secondary)"
                              : "var(--flag-ok)",
                    }}
                  >
                    {pct(f.deviation_pct)}
                  </td>
                  <td className="px-3 py-2.5 text-end">
                    {f.flag ? (
                      <SeverityBadge severity={f.flag} label={t.severityLabel[f.flag]} />
                    ) : f.unaccounted_km !== null && f.unaccounted_km > 1 ? (
                      <span className="text-[11px]" style={{ color: "var(--flag-review)" }}>
                        {km(f.unaccounted_km)}
                      </span>
                    ) : (
                      <span className="text-[var(--text-muted)]">—</span>
                    )}
                  </td>
                  <td className="whitespace-nowrap px-5 py-2.5 text-end">
                    {/* Photo and revision count sit together: both answer
                        "can I trust this number as written?" */}
                    {f.has_photo && (
                      <span
                        className="me-1.5 text-[var(--diesel)]"
                        title={t.viewPhoto}
                        aria-label={t.photo}
                      >
                        ⊙
                      </span>
                    )}
                    {f.revision > 1 && (
                      <span className="me-1.5 rounded bg-black/[0.06] px-1 py-px text-[10px] text-[var(--text-secondary)]">
                        {t.edited}
                      </span>
                    )}
                    <button
                      onClick={() => setHistory(f)}
                      className="rounded px-1.5 py-0.5 text-[11px] text-[var(--text-muted)] transition-colors hover:bg-black/[0.05] hover:text-[var(--text-primary)]"
                    >
                      {t.history}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {open && (
        <FillForm
          trucks={trucks}
          drivers={drivers}
          onClose={() => setOpen(false)}
          onSaved={() => {
            setOpen(false);
            load();
          }}
        />
      )}

      {history && <FillHistory fill={history} onClose={() => setHistory(null)} />}
    </div>
  );
}

function FillForm({
  trucks,
  drivers,
  onClose,
  onSaved,
}: {
  trucks: Truck[];
  drivers: Driver[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLanguage();
  const [truckId, setTruckId] = useState(trucks[0]?.id ?? "");
  const [driverId, setDriverId] = useState(drivers[0]?.id ?? "");
  const [filledAt, setFilledAt] = useState(toLocalInput(new Date()));
  const [litersValue, setLiters] = useState("");
  const [odometer, setOdometer] = useState("");
  const [isFull, setIsFull] = useState(true);
  const [price, setPrice] = useState("7.40");
  const [notes, setNotes] = useState("");
  const [photo, setPhoto] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Fill | null>(null);

  const truck = trucks.find((x) => x.id === truckId);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      // The response carries the reconciliation for this fill, so the
      // attendant sees the verdict on the spot rather than finding out
      // days later on someone else's report.
      const saved = await api.post<Fill>("/fills", {
        truck_id: truckId,
        driver_id: driverId,
        filled_at: new Date(filledAt).toISOString(),
        liters: Number(litersValue),
        odometer_km: odometer === "" ? null : Number(odometer),
        is_full_tank: isFull,
        price_per_liter: price === "" ? null : Number(price),
        notes: notes || null,
      });
      if (photo) {
        const form = new FormData();
        form.append("file", photo);
        // Separate call, soft failure: the measurement is already saved
        // and must not be lost to a flaky upload.
        await api.upload<Fill>(`/fills/${saved.id}/photo`, form).catch(() => null);
      }
      setResult(saved);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    } finally {
      setBusy(false);
    }
  }

  if (result) {
    return (
      <Modal title={t.savedFill} onClose={onSaved}>
        <div className="space-y-3">
          <div className="flex items-baseline gap-3">
            <span className="tnum text-3xl font-semibold">{liters(result.liters, 1)}</span>
            <span className="text-sm text-[var(--text-muted)]">{result.truck_plate}</span>
          </div>
          {result.l_per_100km !== null ? (
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 rounded-md bg-[var(--diesel-wash)] px-4 py-3 text-sm">
              <dt className="text-[var(--text-secondary)]">{t.consumption}</dt>
              <dd className="tnum text-end font-medium">
                {rate(result.l_per_100km)} {t.perHundred}
              </dd>
              <dt className="text-[var(--text-secondary)]">{t.expected}</dt>
              <dd className="tnum text-end">
                {rate(result.expected_l_per_100km)} {t.perHundred}
              </dd>
              <dt className="text-[var(--text-secondary)]">{t.deviation}</dt>
              <dd
                className="tnum text-end font-medium"
                style={{
                  color:
                    result.flag !== null
                      ? "var(--flag-investigate)"
                      : "var(--text-primary)",
                }}
              >
                {pct(result.deviation_pct)}
              </dd>
            </dl>
          ) : (
            <p className="text-sm text-[var(--text-muted)]">{t.fullTankHint}</p>
          )}
          {result.flag && (
            <div className="space-y-2">
              <SeverityBadge severity={result.flag} label={t.severityLabel[result.flag]} />
              <ul className="space-y-1 text-[13px] leading-relaxed text-[var(--text-secondary)]">
                {result.flag_details.map((d, i) => (
                  <li key={i}>{d}</li>
                ))}
              </ul>
            </div>
          )}
          <Button onClick={onSaved} className="w-full">
            {t.close}
          </Button>
        </div>
      </Modal>
    );
  }

  return (
    <Modal title={t.logFillTitle} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5">
        <div className="grid grid-cols-2 gap-3">
          <Field label={t.truck}>
            <select
              value={truckId}
              onChange={(e) => setTruckId(e.target.value)}
              className={inputClass}
              required
            >
              {trucks.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.plate} {x.label ? `· ${x.label}` : ""}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t.driver}>
            <select
              value={driverId}
              onChange={(e) => setDriverId(e.target.value)}
              className={inputClass}
              required
            >
              {drivers.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.full_name}
                </option>
              ))}
            </select>
          </Field>
        </div>

        <Field label={t.filledAt}>
          <input
            type="datetime-local"
            value={filledAt}
            onChange={(e) => setFilledAt(e.target.value)}
            className={inputClass}
            required
          />
        </Field>

        <div className="grid grid-cols-2 gap-3">
          <Field
            label={t.litersLabel}
            hint={truck ? `${t.tankCapacity} ${num(truck.tank_capacity_l)}` : undefined}
          >
            <input
              type="number"
              step="0.1"
              min="0.1"
              value={litersValue}
              onChange={(e) => setLiters(e.target.value)}
              className={inputClass}
              required
              autoFocus
            />
          </Field>
          <Field label={t.odometer} hint={t.odometerHint}>
            <input
              type="number"
              min="0"
              value={odometer}
              onChange={(e) => setOdometer(e.target.value)}
              className={inputClass}
            />
          </Field>
        </div>

        {/* capture="environment" goes straight to the rear camera on a
            phone. The photo is what makes a typed odometer checkable. */}
        <label
          className={`flex cursor-pointer items-center gap-2.5 rounded-md border border-dashed px-3 py-2.5 text-sm transition-colors ${
            photo
              ? "border-[var(--diesel)] text-[var(--diesel)]"
              : "border-[var(--border-strong)] text-[var(--text-secondary)] hover:border-[var(--text-muted)]"
          }`}
        >
          <input
            type="file"
            accept="image/*"
            capture="environment"
            className="hidden"
            onChange={(e) => setPhoto(e.target.files?.[0] ?? null)}
          />
          <span>{photo ? `✓ ${t.pumpPhotoAdded}` : `⊙ ${t.addPhoto}`}</span>
          <span className="ms-auto text-[11px] text-[var(--text-muted)]">{t.optional}</span>
        </label>

        <label className="flex items-start gap-2.5 rounded-md border border-[var(--border)] px-3 py-2.5">
          <input
            type="checkbox"
            checked={isFull}
            onChange={(e) => setIsFull(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-[var(--diesel)]"
          />
          <span>
            <span className="block text-sm font-medium">{t.fullTank}</span>
            <span className="block text-[11px] text-[var(--text-muted)]">{t.fullTankHint}</span>
          </span>
        </label>

        <div className="grid grid-cols-2 gap-3">
          <Field label={t.pricePerLiter}>
            <input
              type="number"
              step="0.01"
              min="0"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
              className={inputClass}
            />
          </Field>
          <Field label={`${t.notes} (${t.optional})`}>
            <input
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className={inputClass}
            />
          </Field>
        </div>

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
