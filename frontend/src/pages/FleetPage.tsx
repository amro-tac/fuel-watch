import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, downloadFile } from "../api/client";
import type { Driver, Route, RouteCostOut, Truck } from "../api/client";
import Card from "../components/Card";
import Modal from "../components/Modal";
import { Button, Field, inputClass } from "../components/Field";
import { canEdit } from "../lib/auth";
import { useLanguage } from "../lib/LanguageContext";
import { money, num, rate } from "../lib/format";

type Tab = "trucks" | "drivers" | "routes";

export default function FleetPage() {
  const { t, lang } = useLanguage();
  const [tab, setTab] = useState<Tab>("trucks");
  const [trucks, setTrucks] = useState<Truck[]>([]);
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [routes, setRoutes] = useState<Route[]>([]);
  const [costs, setCosts] = useState<RouteCostOut | null>(null);
  const [adding, setAdding] = useState(false);
  const editable = canEdit();

  function load() {
    api.get<Truck[]>("/trucks").then(setTrucks).catch(() => setTrucks([]));
    api.get<Driver[]>("/drivers").then(setDrivers).catch(() => setDrivers([]));
    api.get<Route[]>("/routes").then(setRoutes).catch(() => setRoutes([]));
    api
      .get<RouteCostOut>("/reports/routes?days=90")
      .then(setCosts)
      .catch(() => setCosts(null));
  }

  useEffect(load, []);

  const TABS: { key: Tab; label: string; addLabel: string }[] = [
    { key: "trucks", label: t.tabTrucks, addLabel: t.addTruck },
    { key: "drivers", label: t.tabDrivers, addLabel: t.addDriver },
    { key: "routes", label: t.tabRoutes, addLabel: t.addRoute },
  ];
  const current = TABS.find((x) => x.key === tab)!;

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">{t.fleetTitle}</h1>
          <p className="mt-0.5 text-sm text-[var(--text-muted)]">{t.fleetSubtitle}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="ghost"
            onClick={() => downloadFile("/export/trucks.csv?days=90", "fuelwatch-trucks.csv")}
          >
            ↓ {t.exportLabel}
          </Button>
          {editable && <Button onClick={() => setAdding(true)}>+ {current.addLabel}</Button>}
        </div>
      </header>

      <div className="flex gap-1 border-b border-[var(--border)]">
        {TABS.map((x) => (
          <button
            key={x.key}
            onClick={() => setTab(x.key)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm transition-colors ${
              tab === x.key
                ? "border-[var(--diesel)] font-medium text-[var(--text-primary)]"
                : "border-transparent text-[var(--text-muted)] hover:text-[var(--text-secondary)]"
            }`}
          >
            {x.label}
          </button>
        ))}
      </div>

      {tab === "trucks" && (
        <Card flush>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                  <th className="px-5 py-2.5 text-start font-medium">{t.plate}</th>
                  <th className="px-3 py-2.5 text-start font-medium">{t.makeModel}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.tankCapacity}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.nominalConsumption}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.baseline}</th>
                  <th className="px-5 py-2.5 text-start font-medium">{t.tagCode}</th>
                </tr>
              </thead>
              <tbody>
                {trucks.map((x) => (
                  <tr key={x.id} className="border-b border-[var(--border)] last:border-0">
                    <td className="px-5 py-2.5">
                      <div className="tnum font-medium">{x.plate}</div>
                      <div className="text-[11px] text-[var(--text-muted)]">{x.label}</div>
                    </td>
                    <td className="px-3 py-2.5 text-[var(--text-secondary)]">{x.make_model}</td>
                    <td className="tnum px-3 py-2.5 text-end">{num(x.tank_capacity_l)}</td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {rate(x.nominal_l_per_100km)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end">
                      <span className="font-medium">{rate(x.baseline_l_per_100km)}</span>
                      <div className="text-[10px] font-normal text-[var(--text-muted)]">
                        {x.baseline_is_learned
                          ? `${x.baseline_samples} ${t.samples}`
                          : t.learningHint(x.baseline_samples)}
                      </div>
                    </td>
                    <td className="px-5 py-2.5 text-[var(--text-muted)]">
                      {/* Empty until the RFID reader lands — the column
                          exists now so the hardware is a config change. */}
                      {x.pump_tag_code ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {tab === "drivers" && (
        <Card flush>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                  <th className="px-5 py-2.5 text-start font-medium">{t.fullName}</th>
                  <th className="px-3 py-2.5 text-start font-medium">{t.phone}</th>
                  <th className="px-3 py-2.5 text-start font-medium">{t.licenseNo}</th>
                  <th className="px-5 py-2.5 text-start font-medium">{t.tagCode}</th>
                </tr>
              </thead>
              <tbody>
                {drivers.map((d) => (
                  <tr key={d.id} className="border-b border-[var(--border)] last:border-0">
                    <td className="px-5 py-2.5 font-medium">
                      <Link
                        to={`/drivers/${d.id}`}
                        className="hover:text-[var(--diesel)] hover:underline"
                      >
                        {d.full_name}
                      </Link>
                    </td>
                    <td className="tnum px-3 py-2.5 text-[var(--text-secondary)]">
                      {d.phone ?? "—"}
                    </td>
                    <td className="px-3 py-2.5 text-[var(--text-secondary)]">
                      {d.license_no ?? "—"}
                    </td>
                    <td className="px-5 py-2.5 text-[var(--text-muted)]">
                      {d.pump_tag_code ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {tab === "routes" && costs && costs.rows.length > 0 && (
        <Card title={t.routeCostTitle} sub={t.routeCostSub} flush>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                  <th className="px-5 py-2.5 text-start font-medium">{t.routeName}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colTrips}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colKm}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colLiters}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colDelay}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colCostPerKm}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colCostPerTrip}</th>
                  <th className="px-5 py-2.5 text-end font-medium">{t.colCost}</th>
                </tr>
              </thead>
              <tbody>
                {costs.rows.map((r) => (
                  <tr key={r.route_id} className="border-b border-[var(--border)] last:border-0">
                    <td className="px-5 py-2.5 font-medium">
                      {lang === "ar" && r.name_ar ? r.name_ar : r.name_en}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {num(r.trips)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {num(r.total_km)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {num(r.liters)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-muted)]">
                      {r.delay_hours > 0 ? `${num(r.delay_hours, 1)}h` : "—"}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end">
                      {money(r.cost_per_km, costs.currency)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end">
                      {money(r.cost_per_trip, costs.currency)}
                    </td>
                    <td className="tnum px-5 py-2.5 text-end font-medium">
                      {money(r.cost, costs.currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {tab === "routes" && (
        <Card flush>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                  <th className="px-5 py-2.5 text-start font-medium">{t.routeName}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.distanceKm}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.elevationGain}</th>
                  <th className="px-5 py-2.5 text-end font-medium">{t.typicalMinutes}</th>
                </tr>
              </thead>
              <tbody>
                {routes.map((r) => (
                  <tr key={r.id} className="border-b border-[var(--border)] last:border-0">
                    <td className="px-5 py-2.5">
                      <div className="font-medium">
                        {lang === "ar" && r.name_ar ? r.name_ar : r.name_en}
                      </div>
                      {r.is_round_trip && (
                        <div className="text-[11px] text-[var(--text-muted)]">{t.roundTrip}</div>
                      )}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end">{num(r.effective_km)}</td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {num(r.elevation_gain_m)}
                    </td>
                    <td className="tnum px-5 py-2.5 text-end text-[var(--text-secondary)]">
                      {r.typical_minutes ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {adding && (
        <AddForm
          tab={tab}
          title={current.addLabel}
          onClose={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            load();
          }}
        />
      )}
    </div>
  );
}

function AddForm({
  tab,
  title,
  onClose,
  onSaved,
}: {
  tab: Tab;
  title: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLanguage();
  const [values, setValues] = useState<Record<string, string>>({});
  const [roundTrip, setRoundTrip] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setValues((v) => ({ ...v, [k]: e.target.value }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (tab === "trucks") {
        await api.post("/trucks", {
          plate: values.plate,
          label: values.label || null,
          make_model: values.make_model || null,
          tank_capacity_l: Number(values.tank_capacity_l || 200),
          nominal_l_per_100km: Number(values.nominal_l_per_100km || 30),
          pump_tag_code: values.pump_tag_code || null,
        });
      } else if (tab === "drivers") {
        await api.post("/drivers", {
          full_name: values.full_name,
          phone: values.phone || null,
          license_no: values.license_no || null,
          pump_tag_code: values.pump_tag_code || null,
        });
      } else {
        await api.post("/routes", {
          name_en: values.name_en,
          name_ar: values.name_ar || null,
          origin: values.origin,
          destination: values.destination,
          distance_km: Number(values.distance_km),
          elevation_gain_m: Number(values.elevation_gain_m || 0),
          typical_minutes: values.typical_minutes ? Number(values.typical_minutes) : null,
          is_round_trip: roundTrip,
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
    <Modal title={title} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5">
        {tab === "trucks" && (
          <>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t.plate}>
                <input required autoFocus onChange={set("plate")} className={inputClass} />
              </Field>
              <Field label={t.label}>
                <input onChange={set("label")} className={inputClass} />
              </Field>
            </div>
            <Field label={t.makeModel}>
              <input onChange={set("make_model")} className={inputClass} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t.tankCapacity}>
                <input
                  type="number"
                  min="1"
                  defaultValue={200}
                  onChange={set("tank_capacity_l")}
                  className={inputClass}
                />
              </Field>
              <Field label={t.nominalConsumption} hint={t.nominalHint}>
                <input
                  type="number"
                  step="0.1"
                  min="1"
                  defaultValue={30}
                  onChange={set("nominal_l_per_100km")}
                  className={inputClass}
                />
              </Field>
            </div>
            <Field label={`${t.tagCode} (${t.optional})`} hint={t.tagCodeHint}>
              <input onChange={set("pump_tag_code")} className={inputClass} />
            </Field>
          </>
        )}

        {tab === "drivers" && (
          <>
            <Field label={t.fullName}>
              <input required autoFocus onChange={set("full_name")} className={inputClass} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t.phone}>
                <input onChange={set("phone")} className={inputClass} />
              </Field>
              <Field label={t.licenseNo}>
                <input onChange={set("license_no")} className={inputClass} />
              </Field>
            </div>
            <Field label={`${t.tagCode} (${t.optional})`} hint={t.tagCodeHint}>
              <input onChange={set("pump_tag_code")} className={inputClass} />
            </Field>
          </>
        )}

        {tab === "routes" && (
          <>
            <div className="grid grid-cols-2 gap-3">
              <Field label={`${t.routeName} (EN)`}>
                <input required autoFocus onChange={set("name_en")} className={inputClass} />
              </Field>
              <Field label={`${t.routeName} (AR)`}>
                <input onChange={set("name_ar")} className={inputClass} dir="rtl" />
              </Field>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t.origin}>
                <input required onChange={set("origin")} className={inputClass} />
              </Field>
              <Field label={t.destination}>
                <input required onChange={set("destination")} className={inputClass} />
              </Field>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <Field label={t.distanceKm}>
                <input
                  type="number"
                  step="0.1"
                  min="0.1"
                  required
                  onChange={set("distance_km")}
                  className={inputClass}
                />
              </Field>
              <Field label={t.elevationGain}>
                <input
                  type="number"
                  min="0"
                  onChange={set("elevation_gain_m")}
                  className={inputClass}
                />
              </Field>
              <Field label={t.typicalMinutes}>
                <input
                  type="number"
                  min="0"
                  onChange={set("typical_minutes")}
                  className={inputClass}
                />
              </Field>
            </div>
            <label className="flex items-center gap-2.5 rounded-md border border-[var(--border)] px-3 py-2.5">
              <input
                type="checkbox"
                checked={roundTrip}
                onChange={(e) => setRoundTrip(e.target.checked)}
                className="h-4 w-4 accent-[var(--diesel)]"
              />
              <span className="text-sm">{t.isRoundTrip}</span>
            </label>
          </>
        )}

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
