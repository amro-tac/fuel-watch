import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type {
  ImportPreview, ImportResult, PendingOdometer, PumpDevice, PumpDispenseRow,
  Totalizer, Truck,
} from "../api/client";
import Card from "../components/Card";
import Modal from "../components/Modal";
import StatTile from "../components/StatTile";
import { Button, Field, inputClass } from "../components/Field";
import { canEdit } from "../lib/auth";
import { useLanguage } from "../lib/LanguageContext";
import { fullDate, liters, num } from "../lib/format";

export default function DevicePage() {
  const { t, lang } = useLanguage();
  const [devices, setDevices] = useState<PumpDevice[]>([]);
  const [totalizer, setTotalizer] = useState<Totalizer | null>(null);
  const [unmatched, setUnmatched] = useState<PumpDispenseRow[]>([]);
  const [pending, setPending] = useState<PendingOdometer[]>([]);
  const [trucks, setTrucks] = useState<Truck[]>([]);
  const [importing, setImporting] = useState<PumpDevice | null>(null);
  const [adding, setAdding] = useState(false);
  const [assigning, setAssigning] = useState<PumpDispenseRow | null>(null);
  const editable = canEdit();

  function load() {
    api.get<PumpDevice[]>("/pump/devices").then((rows) => {
      setDevices(rows);
      if (rows[0]) {
        api
          .get<Totalizer>(`/pump/devices/${rows[0].id}/totalizer`)
          .then(setTotalizer)
          .catch(() => setTotalizer(null));
      }
    });
    api.get<PumpDispenseRow[]>("/pump/dispenses?status=unmatched").then(setUnmatched);
    api.get<PendingOdometer[]>("/pump/pending-odometer").then(setPending);
    api.get<Truck[]>("/trucks").then(setTrucks);
  }

  useEffect(load, []);

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">{t.deviceTitle}</h1>
          <p className="mt-0.5 text-sm text-[var(--text-muted)]">{t.deviceSubtitle}</p>
        </div>
        {editable && (
          <div className="flex flex-wrap gap-2">
            {devices[0] && (
              <Button onClick={() => setImporting(devices[0])}>↑ {t.importFile}</Button>
            )}
            <Button variant="ghost" onClick={() => setAdding(true)}>
              + {t.addDevice}
            </Button>
          </div>
        )}
      </header>

      {/* The meter cross-check. The device's counter is the one number
          nobody can edit from in here, which makes it the anchor. */}
      {totalizer && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatTile
            label={t.meterReading}
            value={liters(totalizer.totalizer_liters)}
            sub={
              totalizer.totalizer_at
                ? fullDate(totalizer.totalizer_at, lang)
                : t.meterNoReading
            }
          />
          <StatTile label={t.accountedFor} value={liters(totalizer.accounted_liters)} />
          <StatTile
            label={t.meterGap}
            alarm={totalizer.is_reconciled === false}
            value={
              totalizer.unaccounted_liters !== null
                ? liters(totalizer.unaccounted_liters)
                : "—"
            }
            sub={totalizer.is_reconciled ? t.meterReconciled : undefined}
          />
          <StatTile
            label={t.unmatchedTitle}
            alarm={unmatched.length > 0}
            value={String(unmatched.length)}
            sub={pending.length > 0 ? `${pending.length} · ${t.pendingOdoTitle}` : undefined}
          />
        </div>
      )}

      {/* A gap in either direction means something, but not the same
          something — saying only "diesel is missing" would be wrong half
          the time and would send someone looking for a thief when the
          real answer is a meter reading nobody refreshed. */}
      <section className="rounded-lg border border-[var(--border)] bg-[var(--diesel-wash)] px-5 py-4">
        <p className="max-w-3xl text-[13px] leading-relaxed text-[var(--text-secondary)]">
          {t.totalizerSub}
          {totalizer?.unaccounted_liters != null &&
            totalizer.is_reconciled === false && (
              <>
                {" "}
                <strong className="font-medium text-[var(--text-primary)]">
                  {totalizer.unaccounted_liters > 0 ? t.meterShort : t.meterAhead}
                </strong>
              </>
            )}
        </p>
      </section>

      <Card flush>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                <th className="px-5 py-2.5 text-start font-medium">{t.deviceName}</th>
                <th className="px-3 py-2.5 text-start font-medium">{t.deviceModel}</th>
                <th className="px-3 py-2.5 text-start font-medium">{t.deviceSerial}</th>
                <th className="px-3 py-2.5 text-start font-medium">{t.deviceConnection}</th>
                <th className="px-3 py-2.5 text-end font-medium">{t.colFills}</th>
                <th className="px-5 py-2.5 text-start font-medium">{t.lastSeen}</th>
              </tr>
            </thead>
            <tbody>
              {devices.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-5 py-10 text-center text-[var(--text-muted)]">
                    {t.noData}
                  </td>
                </tr>
              )}
              {devices.map((d) => (
                <tr key={d.id} className="border-b border-[var(--border)] last:border-0">
                  <td className="px-5 py-2.5 font-medium">{d.name}</td>
                  <td className="px-3 py-2.5 text-[var(--text-secondary)]">{d.make_model}</td>
                  <td className="tnum px-3 py-2.5 text-[var(--text-muted)]">{d.serial_no}</td>
                  <td className="px-3 py-2.5 text-[var(--text-secondary)]">
                    {t.connectionLabel[d.connection]}
                  </td>
                  <td className="tnum px-3 py-2.5 text-end">{num(d.dispenses)}</td>
                  <td className="px-5 py-2.5 text-[var(--text-muted)]">
                    {d.last_seen_at ? fullDate(d.last_seen_at, lang) : t.neverSeen}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Litres the device measured that we can't attribute. Held, never
          dropped — see the note in the card. */}
      <Card title={t.unmatchedTitle} sub={t.unmatchedSub} flush>
        {unmatched.length === 0 ? (
          <p className="px-5 py-8 text-center text-sm" style={{ color: "var(--flag-ok)" }}>
            {t.unmatchedEmpty}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                  <th className="px-5 py-2.5 text-start font-medium">{t.filledAt}</th>
                  <th className="px-3 py-2.5 text-start font-medium">{t.colRef}</th>
                  <th className="px-3 py-2.5 text-start font-medium">{t.tagCode}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.liters}</th>
                  <th className="px-5 py-2.5 text-end font-medium"></th>
                </tr>
              </thead>
              <tbody>
                {unmatched.map((d) => (
                  <tr key={d.id} className="border-b border-[var(--border)] last:border-0">
                    <td className="whitespace-nowrap px-5 py-2.5 text-[var(--text-secondary)]">
                      {fullDate(d.dispensed_at, lang)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-[var(--text-muted)]">
                      {d.external_ref}
                    </td>
                    <td className="tnum px-3 py-2.5">{d.tag_code ?? d.user_code ?? "—"}</td>
                    <td className="tnum px-3 py-2.5 text-end font-medium">
                      {num(d.liters, 1)} L
                    </td>
                    <td className="px-5 py-2.5 text-end">
                      {editable && (
                        <Button variant="ghost" onClick={() => setAssigning(d)}>
                          {t.assignTo}
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title={t.pendingOdoTitle} sub={t.pendingOdoSub} flush>
        {pending.length === 0 ? (
          <p className="px-5 py-8 text-center text-sm" style={{ color: "var(--flag-ok)" }}>
            {t.pendingOdoEmpty}
          </p>
        ) : (
          <ul>
            {pending.map((p) => (
              <OdometerRow key={p.fill_id} row={p} onSaved={load} editable={editable} />
            ))}
          </ul>
        )}
      </Card>

      {importing && (
        <ImportDialog
          device={importing}
          onClose={() => setImporting(null)}
          onDone={() => {
            setImporting(null);
            load();
          }}
        />
      )}
      {adding && (
        <DeviceForm
          onClose={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            load();
          }}
        />
      )}
      {assigning && (
        <AssignDialog
          dispense={assigning}
          trucks={trucks}
          onClose={() => setAssigning(null)}
          onSaved={() => {
            setAssigning(null);
            load();
          }}
        />
      )}
    </div>
  );
}

function OdometerRow({
  row,
  onSaved,
  editable,
}: {
  row: PendingOdometer;
  onSaved: () => void;
  editable: boolean;
}) {
  const { t, lang } = useLanguage();
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      await api.patch(`/fills/${row.fill_id}/odometer`, { odometer_km: Number(value) });
      onSaved();
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="flex flex-wrap items-center gap-3 border-b border-[var(--border)] px-5 py-3 last:border-0">
      <span className="tnum font-medium">{row.truck_plate}</span>
      <span className="text-[13px] text-[var(--text-secondary)]">
        {liters(row.liters, 1)} · {fullDate(row.filled_at, lang)}
      </span>
      <span className="text-[11px] text-[var(--text-muted)]">
        {t.lastKnownOdo} {row.last_known_odometer ? num(row.last_known_odometer) : "—"}
      </span>
      {editable && (
        <span className="ms-auto flex items-center gap-2">
          <input
            type="number"
            min={row.last_known_odometer ?? 0}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder={t.odometer}
            className={`${inputClass} w-36`}
          />
          <Button onClick={save} disabled={busy || !value}>
            {t.saveOdometer}
          </Button>
        </span>
      )}
    </li>
  );
}

function ImportDialog({
  device,
  onClose,
  onDone,
}: {
  device: PumpDevice;
  onClose: () => void;
  onDone: () => void;
}) {
  const { t, lang } = useLanguage();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function runPreview(f: File) {
    setBusy(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", f);
      setPreview(await api.upload<ImportPreview>(`/pump/devices/${device.id}/preview`, form));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
      setPreview(null);
    } finally {
      setBusy(false);
    }
  }

  async function commit() {
    if (!file) return;
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", file);
      setResult(await api.upload<ImportResult>(`/pump/devices/${device.id}/import`, form));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    } finally {
      setBusy(false);
    }
  }

  if (result) {
    return (
      <Modal title={t.importTitle} onClose={onDone}>
        <p className="text-lg font-semibold">{t.importedSummary(result.created)}</p>
        <ul className="mt-3 space-y-1 text-sm text-[var(--text-secondary)]">
          <li className="tnum">
            {result.duplicates} {t.duplicateRows}
          </li>
          <li className="tnum">
            {result.unmatched} {t.unmatchedRows}
          </li>
        </ul>
        {result.errors.length > 0 && (
          <ul className="mt-3 space-y-0.5 text-[11px] text-[var(--text-muted)]">
            {result.errors.slice(0, 8).map((e, i) => (
              <li key={i}>{e}</li>
            ))}
          </ul>
        )}
        <Button onClick={onDone} className="mt-5 w-full">
          {t.close}
        </Button>
      </Modal>
    );
  }

  return (
    <Modal title={t.importTitle} onClose={onClose} wide>
      <input
        ref={fileRef}
        type="file"
        accept=".csv,.txt,text/csv,text/plain"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0] ?? null;
          setFile(f);
          if (f) runPreview(f);
        }}
      />
      <button
        onClick={() => fileRef.current?.click()}
        className="w-full rounded-lg border border-dashed border-[var(--border-strong)] py-6 text-sm text-[var(--text-secondary)] transition-colors hover:border-[var(--diesel)]"
      >
        {file ? file.name : t.importPick}
      </button>

      {error && (
        <p className="mt-3 text-xs" style={{ color: "var(--flag-investigate)" }}>
          {error}
        </p>
      )}

      {preview && (
        <div className="mt-5">
          <h3 className="text-[13px] font-semibold">{t.importPreviewTitle}</h3>
          <p className="mt-1 text-[12px] leading-relaxed text-[var(--text-muted)]">
            {t.importPreviewHint}
          </p>

          <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[13px]">
            <span className="tnum font-medium">
              {preview.new_rows} {t.newRows}
            </span>
            <span className="tnum text-[var(--text-muted)]">
              {preview.duplicate_rows} {t.duplicateRows}
            </span>
            <span
              className="tnum"
              style={{
                color: preview.unmatched_rows
                  ? "var(--flag-investigate)"
                  : "var(--text-muted)",
              }}
            >
              {preview.unmatched_rows} {t.unmatchedRows}
            </span>
            {preview.skipped.length > 0 && (
              <span className="tnum" style={{ color: "var(--flag-review)" }}>
                {preview.skipped.length} {t.skippedRows}
              </span>
            )}
          </div>

          {/* Show which file column became which field. This is the step
              that catches a wrong guess before it writes anything. */}
          <div className="mt-3 rounded-md bg-[var(--diesel-wash)] px-3 py-2 text-[11px] text-[var(--text-secondary)]">
            <span className="font-medium">{t.detectedColumns}: </span>
            {Object.entries(preview.mapping)
              .map(([field, col]) => `${field} ← "${col}"`)
              .join(" · ")}
          </div>

          {preview.unknown_tags.length > 0 && (
            <p className="mt-2 text-[11px]" style={{ color: "var(--flag-investigate)" }}>
              {t.unknownTagsFound}: {preview.unknown_tags.join(", ")}
            </p>
          )}

          <div className="mt-3 max-h-64 overflow-y-auto rounded-md border border-[var(--border)]">
            <table className="w-full text-[12px]">
              <tbody>
                {preview.rows.map((r) => (
                  <tr key={r.external_ref} className="border-b border-[var(--border)] last:border-0">
                    <td className="tnum px-3 py-1.5 text-[var(--text-muted)]">
                      {r.external_ref}
                    </td>
                    <td className="whitespace-nowrap px-2 py-1.5 text-[var(--text-secondary)]">
                      {fullDate(r.dispensed_at, lang)}
                    </td>
                    <td className="tnum px-2 py-1.5 text-end font-medium">
                      {num(r.liters, 1)} L
                    </td>
                    <td className="px-2 py-1.5">
                      {r.already_imported ? (
                        <span className="text-[var(--text-muted)]">{t.duplicateRows}</span>
                      ) : r.truck_plate ? (
                        <span className="tnum">{r.truck_plate}</span>
                      ) : (
                        <span style={{ color: "var(--flag-investigate)" }}>
                          {r.tag_code ?? "—"}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mt-4 flex justify-end gap-2">
            <Button variant="ghost" onClick={onClose}>
              {t.cancel}
            </Button>
            <Button onClick={commit} disabled={busy || preview.new_rows === 0}>
              {busy ? t.saving : `${t.confirmImport} (${preview.new_rows})`}
            </Button>
          </div>
        </div>
      )}
    </Modal>
  );
}

function AssignDialog({
  dispense,
  trucks,
  onClose,
  onSaved,
}: {
  dispense: PumpDispenseRow;
  trucks: Truck[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLanguage();
  const [truckId, setTruckId] = useState(trucks[0]?.id ?? "");
  const [odometer, setOdometer] = useState(
    dispense.odometer_km ? String(dispense.odometer_km) : ""
  );
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api.post(`/pump/dispenses/${dispense.id}/assign`, {
        truck_id: truckId,
        odometer_km: odometer === "" ? null : Number(odometer),
        remember_tag: remember,
      });
      onSaved();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={t.assignTitle} onClose={onClose}>
      <p className="tnum mb-4 text-sm text-[var(--text-secondary)]">
        {num(dispense.liters, 1)} L · {dispense.tag_code ?? dispense.user_code ?? "—"}
      </p>
      <form onSubmit={submit} className="space-y-3.5">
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
        <Field label={t.odometer}>
          <input
            type="number"
            min="0"
            value={odometer}
            onChange={(e) => setOdometer(e.target.value)}
            className={inputClass}
          />
        </Field>
        <label className="flex items-start gap-2.5 rounded-md border border-[var(--border)] px-3 py-2.5">
          <input
            type="checkbox"
            checked={remember}
            onChange={(e) => setRemember(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-[var(--diesel)]"
          />
          <span>
            <span className="block text-sm font-medium">{t.rememberTag}</span>
            <span className="block text-[11px] text-[var(--text-muted)]">
              {t.rememberTagHint}
            </span>
          </span>
        </label>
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

function DeviceForm({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const { t } = useLanguage();
  const [values, setValues] = useState<Record<string, string>>({ connection: "csv" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setValues((v) => ({ ...v, [k]: e.target.value }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/pump/devices", {
        name: values.name,
        make_model: values.make_model || null,
        serial_no: values.serial_no || null,
        connection: values.connection || "csv",
        totalizer_offset_liters: Number(values.totalizer_offset_liters || 0),
      });
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={t.addDevice} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5">
        <Field label={t.deviceName}>
          <input required autoFocus onChange={set("name")} className={inputClass} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t.deviceModel}>
            <input
              onChange={set("make_model")}
              defaultValue="Piusi MC Box"
              className={inputClass}
            />
          </Field>
          <Field label={t.deviceSerial}>
            <input onChange={set("serial_no")} className={inputClass} />
          </Field>
        </div>
        <Field label={t.deviceConnection}>
          <select onChange={set("connection")} className={inputClass} defaultValue="csv">
            {["csv", "webhook", "modbus", "mqtt"].map((c) => (
              <option key={c} value={c}>
                {t.connectionLabel[c]}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t.totalizerOffset} hint={t.totalizerOffsetHint}>
          <input
            type="number"
            step="0.1"
            min="0"
            onChange={set("totalizer_offset_liters")}
            className={inputClass}
          />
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
