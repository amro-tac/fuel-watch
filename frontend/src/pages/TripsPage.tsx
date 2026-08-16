import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Driver, Route, Trip, Truck } from "../api/client";
import Card from "../components/Card";
import Modal from "../components/Modal";
import { Button, Field, inputClass } from "../components/Field";
import { canEdit } from "../lib/auth";
import { useLanguage } from "../lib/LanguageContext";
import { fullDate, num, toLocalInput } from "../lib/format";

export default function TripsPage() {
  const { t, lang } = useLanguage();
  const [trips, setTrips] = useState<Trip[]>([]);
  const [trucks, setTrucks] = useState<Truck[]>([]);
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [routes, setRoutes] = useState<Route[]>([]);
  const [open, setOpen] = useState(false);
  const editable = canEdit();

  function load() {
    api.get<Trip[]>("/trips?limit=200").then(setTrips).catch(() => setTrips([]));
  }

  useEffect(() => {
    load();
    api.get<Truck[]>("/trucks").then(setTrucks).catch(() => setTrucks([]));
    api.get<Driver[]>("/drivers").then(setDrivers).catch(() => setDrivers([]));
    api.get<Route[]>("/routes").then(setRoutes).catch(() => setRoutes([]));
  }, []);

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">{t.tripsTitle}</h1>
          <p className="mt-0.5 text-sm text-[var(--text-muted)]">{t.tripsSubtitle}</p>
        </div>
        {editable && <Button onClick={() => setOpen(true)}>+ {t.logTrip}</Button>}
      </header>

      <Card flush>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                <th className="px-5 py-2.5 text-start font-medium">{t.startedAt}</th>
                <th className="px-3 py-2.5 text-start font-medium">{t.truck}</th>
                <th className="px-3 py-2.5 text-start font-medium">{t.driver}</th>
                <th className="px-3 py-2.5 text-start font-medium">{t.route}</th>
                <th className="px-3 py-2.5 text-end font-medium">{t.distanceKm}</th>
                <th className="px-3 py-2.5 text-end font-medium">{t.colDelay}</th>
                <th className="px-5 py-2.5 text-start font-medium">{t.cargoNote}</th>
              </tr>
            </thead>
            <tbody>
              {trips.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-5 py-10 text-center text-[var(--text-muted)]">
                    {t.noData}
                  </td>
                </tr>
              )}
              {trips.map((tr) => (
                <tr
                  key={tr.id}
                  className="border-b border-[var(--border)] transition-colors last:border-0 hover:bg-black/[0.015]"
                >
                  <td className="whitespace-nowrap px-5 py-2.5 text-[var(--text-secondary)]">
                    {fullDate(tr.started_at, lang)}
                  </td>
                  <td className="tnum px-3 py-2.5 font-medium">{tr.truck_plate}</td>
                  <td className="px-3 py-2.5 text-[var(--text-secondary)]">{tr.driver_name}</td>
                  <td className="px-3 py-2.5">{tr.route_name ?? t.routeCustom}</td>
                  <td className="tnum px-3 py-2.5 text-end">{num(tr.distance_km)}</td>
                  <td className="px-3 py-2.5 text-end">
                    {tr.delay_minutes > 0 ? (
                      <span className="tnum text-[var(--text-secondary)]" title={tr.delay_reason ?? ""}>
                        {num(tr.delay_minutes)}m
                      </span>
                    ) : (
                      <span className="text-[var(--text-muted)]">—</span>
                    )}
                  </td>
                  <td className="px-5 py-2.5 text-[var(--text-muted)]">{tr.cargo_note ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {open && (
        <TripForm
          trucks={trucks}
          drivers={drivers}
          routes={routes}
          onClose={() => setOpen(false)}
          onSaved={() => {
            setOpen(false);
            load();
          }}
        />
      )}
    </div>
  );
}

function TripForm({
  trucks,
  drivers,
  routes,
  onClose,
  onSaved,
}: {
  trucks: Truck[];
  drivers: Driver[];
  routes: Route[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t, lang } = useLanguage();
  const [truckId, setTruckId] = useState(trucks[0]?.id ?? "");
  const [driverId, setDriverId] = useState(drivers[0]?.id ?? "");
  const [routeId, setRouteId] = useState(routes[0]?.id ?? "");
  const [startedAt, setStartedAt] = useState(toLocalInput(new Date()));
  const [distance, setDistance] = useState("");
  const [delayMinutes, setDelayMinutes] = useState("0");
  const [delayReason, setDelayReason] = useState("");
  const [cargo, setCargo] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const route = routes.find((r) => r.id === routeId);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/trips", {
        truck_id: truckId,
        driver_id: driverId,
        route_id: routeId || null,
        started_at: new Date(startedAt).toISOString(),
        distance_km: distance === "" ? null : Number(distance),
        delay_minutes: Number(delayMinutes || 0),
        delay_reason: delayReason || null,
        cargo_note: cargo || null,
      });
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={t.logTripTitle} onClose={onClose}>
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
                  {x.plate}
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

        <Field
          label={t.route}
          hint={
            route
              ? `${num(route.effective_km)} km${route.is_round_trip ? ` · ${t.roundTrip}` : ""}`
              : undefined
          }
        >
          <select
            value={routeId}
            onChange={(e) => setRouteId(e.target.value)}
            className={inputClass}
          >
            <option value="">{t.routeCustom}</option>
            {routes.map((r) => (
              <option key={r.id} value={r.id}>
                {lang === "ar" && r.name_ar ? r.name_ar : r.name_en}
              </option>
            ))}
          </select>
        </Field>

        <div className="grid grid-cols-2 gap-3">
          <Field label={t.startedAt}>
            <input
              type="datetime-local"
              value={startedAt}
              onChange={(e) => setStartedAt(e.target.value)}
              className={inputClass}
              required
            />
          </Field>
          <Field
            label={`${t.distanceKm}${routeId ? ` (${t.optional})` : ""}`}
          >
            <input
              type="number"
              step="0.1"
              min="0"
              value={distance}
              onChange={(e) => setDistance(e.target.value)}
              placeholder={route ? num(route.effective_km) : ""}
              className={inputClass}
              required={!routeId}
            />
          </Field>
        </div>

        {/* Idle time is entered here rather than inferred, because
            without it a driver stuck at a checkpoint reads as a driver
            who lost diesel. */}
        <div className="grid grid-cols-2 gap-3">
          <Field label={t.delayMinutes} hint={t.delayHint}>
            <input
              type="number"
              min="0"
              value={delayMinutes}
              onChange={(e) => setDelayMinutes(e.target.value)}
              className={inputClass}
            />
          </Field>
          <Field label={`${t.delayReason} (${t.optional})`}>
            <input
              value={delayReason}
              onChange={(e) => setDelayReason(e.target.value)}
              className={inputClass}
            />
          </Field>
        </div>

        <Field label={`${t.cargoNote} (${t.optional})`}>
          <input value={cargo} onChange={(e) => setCargo(e.target.value)} className={inputClass} />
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
