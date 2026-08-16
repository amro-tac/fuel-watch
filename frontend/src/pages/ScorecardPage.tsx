import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { Scorecard } from "../api/client";
import Card from "../components/Card";
import StatTile from "../components/StatTile";
import { Button } from "../components/Field";
import { useLanguage } from "../lib/LanguageContext";
import { fullDate, km, liters, money, num, pct, rate } from "../lib/format";

/** A record that can be printed and handed over.
 *
 *  Framed deliberately as a document rather than a dashboard: the point
 *  is a conversation where both people are looking at the same page,
 *  not a manager reciting numbers from a screen the driver can't see.
 */
export default function ScorecardPage() {
  const { driverId } = useParams();
  const { t, lang } = useLanguage();
  const [days, setDays] = useState(90);
  const [data, setData] = useState<Scorecard | null>(null);

  useEffect(() => {
    if (!driverId) return;
    api
      .get<Scorecard>(`/reports/drivers/${driverId}/scorecard?days=${days}`)
      .then(setData)
      .catch(() => setData(null));
  }, [driverId, days]);

  if (!data) return <p className="text-sm text-[var(--text-muted)]">{t.loading}</p>;

  const worseThanPeers = (data.vs_peer_pct ?? 0) > 0;

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Link
            to="/"
            className="mb-1 inline-block text-xs text-[var(--text-muted)] hover:text-[var(--text-secondary)] print:hidden"
          >
            ← {t.navDashboard}
          </Link>
          <h1 className="text-[22px] font-semibold tracking-tight">
            {t.scorecardFor(data.full_name)}
          </h1>
          <p className="mt-0.5 text-sm text-[var(--text-muted)]">
            {t.scorecardPeriod(data.period_days)} · {fullDate(data.generated_at, lang)}
          </p>
        </div>
        <div className="flex items-center gap-2 print:hidden">
          <div className="flex rounded-md border border-[var(--border)] bg-[var(--viz-surface)] p-0.5">
            {[30, 90, 180].map((p) => (
              <button
                key={p}
                onClick={() => setDays(p)}
                className={`rounded px-2.5 py-1 text-xs transition-colors ${
                  days === p
                    ? "bg-[var(--diesel)] font-medium text-white"
                    : "text-[var(--text-secondary)] hover:bg-black/[0.04]"
                }`}
              >
                {p}d
              </button>
            ))}
          </div>
          <Button variant="ghost" onClick={() => window.print()}>
            ⎙ {t.print}
          </Button>
        </div>
      </header>

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <StatTile
          label={t.consumption}
          value={`${rate(data.l_per_100km)} ${t.perHundred}`}
          delta={
            data.vs_peer_pct !== null
              ? { text: pct(data.vs_peer_pct), good: !worseThanPeers }
              : null
          }
          sub={t.vsPeers}
        />
        <StatTile label={t.dieselBought} value={liters(data.liters)} sub={money(data.cost, data.currency)} />
        <StatTile label={t.distanceCovered} value={km(data.km)} />
        <StatTile
          label={t.colDelay}
          value={`${num(data.delay_hours, 1)} h`}
          sub={t.idleAllowed}
        />
      </div>

      {/* The comparison basis, stated in the document. A driver shown a
          number they can't interrogate has no way to disagree with it. */}
      <section className="rounded-lg border border-[var(--border)] bg-[var(--diesel-wash)] px-5 py-4">
        <h2 className="text-[13px] font-semibold">{t.vsPeers}</h2>
        <p className="mt-1 max-w-3xl text-[13px] leading-relaxed text-[var(--text-secondary)]">
          {t.vsPeersHint}
        </p>
        <p className="tnum mt-2 text-[13px] text-[var(--text-secondary)]">
          {rate(data.l_per_100km)} {t.perHundred} · {t.expected}{" "}
          {rate(data.peer_l_per_100km)} {t.perHundred}
        </p>
      </section>

      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
        <Card title={t.monthlyTrend} flush>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                  <th className="px-5 py-2.5 text-start font-medium">{t.monthlyTrend}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colLiters}</th>
                  <th className="px-3 py-2.5 text-end font-medium">{t.colKm}</th>
                  <th className="px-5 py-2.5 text-end font-medium">{t.colConsumption}</th>
                </tr>
              </thead>
              <tbody>
                {data.months.map((m) => (
                  <tr key={m.month} className="border-b border-[var(--border)] last:border-0">
                    <td className="tnum px-5 py-2.5">{m.month}</td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {num(m.liters)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {num(m.km)}
                    </td>
                    <td className="tnum px-5 py-2.5 text-end font-medium">
                      {rate(m.l_per_100km)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card title={t.flagHistory}>
          <div className="mb-3 flex flex-wrap gap-4 text-sm">
            <span>
              <span className="tnum font-semibold" style={{ color: "var(--flag-investigate)" }}>
                {data.open_flags}
              </span>{" "}
              <span className="text-[var(--text-muted)]">{t.statusLabel.open}</span>
            </span>
            <span>
              <span className="tnum font-semibold">{data.confirmed_flags}</span>{" "}
              <span className="text-[var(--text-muted)]">{t.statusLabel.confirmed}</span>
            </span>
            <span>
              <span className="tnum font-semibold" style={{ color: "var(--flag-ok)" }}>
                {data.cleared_flags}
              </span>{" "}
              <span className="text-[var(--text-muted)]">{t.statusLabel.cleared}</span>
            </span>
          </div>

          {data.flags.length === 0 ? (
            <p className="py-6 text-center text-sm" style={{ color: "var(--flag-ok)" }}>
              {t.noFlagsForDriver}
            </p>
          ) : (
            <ol className="space-y-2.5">
              {data.flags.map((f, i) => (
                <li
                  key={i}
                  className="border-s-2 ps-3 text-[13px]"
                  style={{
                    borderColor:
                      f.status === "cleared"
                        ? "var(--flag-ok)"
                        : f.severity === "investigate"
                          ? "var(--flag-investigate)"
                          : "var(--flag-review)",
                  }}
                >
                  <div className="flex flex-wrap items-baseline gap-2">
                    <span className="font-medium">{t.kindLabel[f.kind]}</span>
                    <span className="tnum text-[11px] text-[var(--text-muted)]">
                      {fullDate(f.occurred_at, lang)} · {f.truck_plate}
                    </span>
                    <span className="ms-auto text-[11px] text-[var(--text-muted)]">
                      {t.statusLabel[f.status]}
                    </span>
                  </div>
                  <p className="mt-0.5 text-[var(--text-secondary)]">{f.detail}</p>
                  {f.resolution_note && (
                    <p className="mt-0.5 italic text-[var(--text-tertiary)]">
                      {f.resolution_note}
                    </p>
                  )}
                </li>
              ))}
            </ol>
          )}
        </Card>
      </div>

      <section className="rounded-lg border border-[var(--border)] bg-[var(--viz-surface)] px-5 py-4">
        <p className="max-w-3xl text-[13px] leading-relaxed text-[var(--text-secondary)]">
          {t.fairnessNote}
        </p>
      </section>
    </div>
  );
}
