import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Driver, Fill, Truck } from "../api/client";
import { useLanguage } from "../lib/LanguageContext";
import { liters, num, pct, rate } from "../lib/format";

/** The attendant's screen.
 *
 *  A different job from the rest of the app, done by a different person,
 *  standing outside next to a running pump, probably holding a phone in
 *  one hand. So: no sidebar, no tables, one question per screen, and
 *  targets big enough to hit without looking carefully.
 *
 *  The verdict is shown before the truck leaves. That is the whole
 *  point of putting a screen at the pump at all — an over-consumption
 *  found next week is an argument, one found now is a conversation with
 *  the driver still standing there.
 */

type Step = "truck" | "driver" | "amount" | "done";

export default function PumpPage() {
  const { t } = useLanguage();
  const [trucks, setTrucks] = useState<Truck[]>([]);
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [step, setStep] = useState<Step>("truck");

  const [truck, setTruck] = useState<Truck | null>(null);
  const [driver, setDriver] = useState<Driver | null>(null);
  const [litersValue, setLiters] = useState("");
  const [odometer, setOdometer] = useState("");
  const [photo, setPhoto] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Fill | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api.get<Truck[]>("/trucks").then((rows) => setTrucks(rows.filter((x) => x.is_active)));
    api.get<Driver[]>("/drivers").then((rows) => setDrivers(rows.filter((d) => d.is_active)));
  }, []);

  function reset() {
    setTruck(null);
    setDriver(null);
    setLiters("");
    setOdometer("");
    setPhoto(null);
    setResult(null);
    setError(null);
    setStep("truck");
  }

  async function submit() {
    if (!truck || !driver) return;
    setBusy(true);
    setError(null);
    try {
      const saved = await api.post<Fill>("/fills", {
        truck_id: truck.id,
        driver_id: driver.id,
        filled_at: new Date().toISOString(),
        liters: Number(litersValue),
        odometer_km: odometer === "" ? null : Number(odometer),
        is_full_tank: true,
        price_per_liter: null,
        notes: null,
      });
      if (photo) {
        const form = new FormData();
        form.append("file", photo);
        // The fill is already saved; a failed photo upload must not lose
        // the measurement, so it's a separate call and a soft failure.
        await api.upload<Fill>(`/fills/${saved.id}/photo`, form).catch(() => null);
      }
      setResult(saved);
      setStep("done");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    } finally {
      setBusy(false);
    }
  }

  const flagged = result?.flag !== null && result?.flag !== undefined;

  return (
    <div className="flex min-h-screen flex-col bg-[var(--asphalt)] text-neutral-200">
      <header className="flex items-center gap-3 border-b border-neutral-800 px-5 py-4">
        <span className="pilot-lamp pilot-lamp--live" />
        <span className="text-lg font-semibold text-white">{t.pumpTitle}</span>
        <Link
          to="/"
          className="ms-auto rounded-md border border-neutral-700 px-3 py-1.5 text-xs text-neutral-400 transition-colors hover:bg-white/10"
        >
          {t.pumpExit}
        </Link>
      </header>

      <main className="mx-auto w-full max-w-lg flex-1 px-5 py-6">
        {/* ── Which truck ─────────────────────────────────────── */}
        {step === "truck" && (
          <section>
            <h1 className="mb-4 text-2xl font-semibold text-white">{t.pumpPickTruck}</h1>
            <div className="grid gap-2.5">
              {trucks.map((x) => (
                <button
                  key={x.id}
                  onClick={() => {
                    setTruck(x);
                    setStep("driver");
                  }}
                  className="flex items-center justify-between rounded-lg border border-neutral-700 bg-[var(--asphalt-soft)] px-5 py-4 text-start transition-colors hover:border-[var(--diesel)] active:scale-[0.99]"
                >
                  <span>
                    <span className="tnum block text-lg font-semibold text-white">{x.plate}</span>
                    <span className="block text-xs text-neutral-500">{x.label}</span>
                  </span>
                  <span className="tnum text-xs text-neutral-500">
                    {num(x.tank_capacity_l)} L
                  </span>
                </button>
              ))}
            </div>
          </section>
        )}

        {/* ── Which driver ────────────────────────────────────── */}
        {step === "driver" && (
          <section>
            <h1 className="mb-1 text-2xl font-semibold text-white">{t.pumpPickDriver}</h1>
            <p className="tnum mb-4 text-sm text-neutral-500">{truck?.plate}</p>
            <div className="grid gap-2.5">
              {drivers.map((d) => (
                <button
                  key={d.id}
                  onClick={() => {
                    setDriver(d);
                    setStep("amount");
                  }}
                  className="rounded-lg border border-neutral-700 bg-[var(--asphalt-soft)] px-5 py-4 text-start text-lg text-white transition-colors hover:border-[var(--diesel)] active:scale-[0.99]"
                >
                  {d.full_name}
                </button>
              ))}
            </div>
            <button
              onClick={() => setStep("truck")}
              className="mt-4 w-full py-3 text-sm text-neutral-500"
            >
              ← {t.pumpBack}
            </button>
          </section>
        )}

        {/* ── Litres and odometer ─────────────────────────────── */}
        {step === "amount" && (
          <section>
            <h1 className="mb-1 text-2xl font-semibold text-white">{truck?.plate}</h1>
            <p className="mb-5 text-sm text-neutral-500">{driver?.full_name}</p>

            <label className="mb-4 block">
              <span className="mb-1.5 block text-sm text-neutral-400">{t.pumpLiters}</span>
              <input
                type="number"
                inputMode="decimal"
                step="0.1"
                min="0.1"
                value={litersValue}
                onChange={(e) => setLiters(e.target.value)}
                autoFocus
                className="tnum w-full rounded-lg border border-neutral-700 bg-[#191c1f] px-4 py-4 text-3xl font-semibold text-white outline-none focus:border-[var(--diesel)]"
              />
            </label>

            <label className="mb-4 block">
              <span className="mb-1.5 block text-sm text-neutral-400">{t.pumpOdometer}</span>
              <input
                type="number"
                inputMode="numeric"
                min="0"
                value={odometer}
                onChange={(e) => setOdometer(e.target.value)}
                className="tnum w-full rounded-lg border border-neutral-700 bg-[#191c1f] px-4 py-4 text-3xl font-semibold text-white outline-none focus:border-[var(--diesel)]"
              />
            </label>

            {/* capture="environment" opens the rear camera directly on a
                phone rather than a file browser. */}
            <input
              ref={fileRef}
              type="file"
              accept="image/*"
              capture="environment"
              className="hidden"
              onChange={(e) => setPhoto(e.target.files?.[0] ?? null)}
            />
            <button
              onClick={() => fileRef.current?.click()}
              className={`mb-5 w-full rounded-lg border border-dashed py-4 text-sm transition-colors ${
                photo
                  ? "border-[var(--diesel)] text-[#e8a765]"
                  : "border-neutral-700 text-neutral-400 hover:border-neutral-500"
              }`}
            >
              {photo ? `✓ ${t.pumpPhotoAdded}` : `⊙ ${t.pumpTakePhoto}`}
            </button>

            {error && (
              <p className="mb-3 text-sm" style={{ color: "var(--flag-review)" }}>
                {error}
              </p>
            )}

            <button
              onClick={submit}
              disabled={busy || !litersValue}
              className="w-full rounded-lg bg-[var(--diesel)] py-4 text-lg font-semibold text-white transition-all active:scale-[0.98] disabled:opacity-40"
            >
              {busy ? t.saving : t.pumpConfirm}
            </button>
            <button
              onClick={() => setStep("driver")}
              className="mt-3 w-full py-3 text-sm text-neutral-500"
            >
              ← {t.pumpBack}
            </button>
          </section>
        )}

        {/* ── Verdict, while the truck is still here ──────────── */}
        {step === "done" && result && (
          <section className="text-center">
            <div
              className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-full text-3xl"
              style={{
                background: flagged ? "var(--flag-investigate)" : "var(--flag-ok)",
                color: "white",
              }}
            >
              {flagged ? "!" : "✓"}
            </div>
            <h1 className="text-2xl font-semibold text-white">{t.pumpRecorded}</h1>
            <p className="tnum mt-1 text-4xl font-semibold text-white">
              {liters(result.liters, 1)}
            </p>
            <p className="tnum mt-1 text-sm text-neutral-500">
              {result.truck_plate} · {result.driver_name}
            </p>

            {result.l_per_100km !== null && (
              <dl className="mt-6 space-y-2 rounded-lg border border-neutral-800 bg-[var(--asphalt-soft)] px-5 py-4 text-start text-sm">
                <div className="flex justify-between">
                  <dt className="text-neutral-400">{t.consumption}</dt>
                  <dd className="tnum font-medium text-white">
                    {rate(result.l_per_100km)} {t.perHundred}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-neutral-400">{t.expected}</dt>
                  <dd className="tnum text-neutral-300">
                    {rate(result.expected_l_per_100km)} {t.perHundred}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-neutral-400">{t.deviation}</dt>
                  <dd
                    className="tnum font-semibold"
                    style={{ color: flagged ? "var(--flag-review)" : "var(--flag-ok)" }}
                  >
                    {pct(result.deviation_pct)}
                  </dd>
                </div>
              </dl>
            )}

            <p
              className="mt-4 text-sm"
              style={{ color: flagged ? "var(--flag-review)" : "var(--text-muted)" }}
            >
              {flagged ? t.pumpFlagged : t.pumpNormal}
            </p>

            {/* Say what is wrong, not just that something is. The
                attendant is the only person who can still correct a
                mistyped odometer while the truck is here. */}
            {result.flag_details.length > 0 && (
              <ul className="mt-3 space-y-1.5 rounded-lg border border-neutral-800 bg-[var(--asphalt-soft)] px-4 py-3 text-start text-[13px] leading-relaxed text-neutral-300">
                {result.flag_details.map((d, i) => (
                  <li key={i}>{d}</li>
                ))}
              </ul>
            )}

            <button
              onClick={reset}
              className="mt-7 w-full rounded-lg bg-[var(--diesel)] py-4 text-lg font-semibold text-white transition-all active:scale-[0.98]"
            >
              {t.pumpAnother}
            </button>
          </section>
        )}
      </main>
    </div>
  );
}
