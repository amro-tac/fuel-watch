import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Dashboard, Fill } from "../api/client";
import Card from "../components/Card";
import LedgerStrip from "../components/LedgerStrip";
import StatTile from "../components/StatTile";
import TrendChart from "../components/TrendChart";
import { useLanguage } from "../lib/LanguageContext";
import { km, liters, money, num, pct, rate } from "../lib/format";

const PERIODS = [30, 90, 180];

export default function DashboardPage() {
  const { t } = useLanguage();
  const [days, setDays] = useState(90);
  const [data, setData] = useState<Dashboard | null>(null);
  const [fills, setFills] = useState<Fill[]>([]);

  useEffect(() => {
    api.get<Dashboard>(`/dashboard?days=${days}`).then(setData).catch(() => setData(null));
    api.get<Fill[]>("/fills?limit=18").then(setFills).catch(() => setFills([]));
  }, [days]);

  if (!data) return <p className="text-sm text-[var(--text-muted)]">{t.loading}</p>;

  const deltaRate =
    data.fleet_l_per_100km !== null && data.prev_fleet_l_per_100km !== null
      ? ((data.fleet_l_per_100km - data.prev_fleet_l_per_100km) /
          data.prev_fleet_l_per_100km) *
        100
      : null;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">{t.dashboardTitle}</h1>
          <p className="mt-0.5 text-sm text-[var(--text-muted)]">{t.dashboardSubtitle}</p>
        </div>
        <div className="flex rounded-md border border-[var(--border)] bg-[var(--viz-surface)] p-0.5">
          {PERIODS.map((p) => (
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
      </header>

      {/* The focal metric. Everything a dispatcher opens this app to ask
          collapses into one number: how much diesel left the yard that
          the work on record doesn't account for. */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1fr_1fr]">
        <StatTile
          hero
          alarm={data.unexplained_liters > 0}
          label={t.unexplainedLiters}
          value={liters(data.unexplained_liters)}
          sub={t.unexplainedSub}
          delta={
            data.unexplained_cost > 0
              ? { text: money(data.unexplained_cost, data.currency), good: false }
              : null
          }
        />
        <StatTile label={t.dieselBought} value={liters(data.total_liters)} sub={money(data.total_cost, data.currency)} />
        <StatTile label={t.distanceCovered} value={km(data.total_km)} />
        <StatTile
          label={t.fleetAverage}
          value={`${rate(data.fleet_l_per_100km)} ${t.perHundred}`}
          delta={deltaRate !== null ? { text: pct(deltaRate), good: deltaRate < 0 } : null}
          sub={deltaRate !== null ? t.vsPrevious : undefined}
        />
      </div>

      {(data.open_investigate > 0 ||
        data.open_review > 0 ||
        data.open_yard > 0 ||
        data.open_maintenance > 0 ||
        data.open_data > 0) && (
        <Link
          to="/flags"
          className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border px-5 py-3 text-sm transition-colors hover:bg-black/[0.02]"
          style={{
            borderColor: "color-mix(in srgb, var(--flag-investigate) 30%, var(--border))",
            background: "var(--viz-surface)",
          }}
        >
          <span className="font-medium text-[var(--text-primary)]">{t.flagsOpen}</span>
          {data.open_investigate > 0 && (
            <span className="tnum" style={{ color: "var(--flag-investigate)" }}>
              {data.open_investigate} {t.investigate}
            </span>
          )}
          {data.open_review > 0 && (
            <span className="tnum" style={{ color: "#a8532c" }}>
              {data.open_review} {t.review}
            </span>
          )}
          {data.open_yard > 0 && (
            <span className="tnum text-[var(--text-secondary)]">
              {data.open_yard} {t.categoryLabel.yard}
            </span>
          )}
          {/* Workshop and data issues are listed in the same strip but
              never in the misuse colours — they are jobs, not suspicions. */}
          {data.open_maintenance > 0 && (
            <span className="tnum text-[var(--text-secondary)]">
              {data.open_maintenance} {t.categoryLabel.maintenance}
            </span>
          )}
          {data.open_data > 0 && (
            <span className="tnum text-[var(--text-muted)]">
              {data.open_data} {t.categoryLabel.data}
            </span>
          )}
          <span className="ms-auto text-xs text-[var(--text-muted)]">→</span>
        </Link>
      )}

      {/* items-start: each card keeps its natural height rather than
          stretching to its neighbour and leaving dead space. */}
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
        <Card title={t.trendTitle} sub={t.trendSub}>
          <TrendChart points={data.trend} />
        </Card>

        {/* The signature view — see components/LedgerStrip.tsx */}
        <Card title={t.ledgerTitle} sub={t.ledgerSub}>
          <LedgerStrip fills={fills} />
        </Card>
      </div>

      {/* items-start: each card keeps its natural height rather than
          stretching to its neighbour and leaving dead space. */}
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
        <Card title={t.trucksTitle} sub={t.trucksSub} flush>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-y border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                  <th className="px-5 py-2 text-start font-medium">{t.colTruck}</th>
                  <th className="px-3 py-2 text-end font-medium">{t.baseline}</th>
                  <th className="px-3 py-2 text-end font-medium">{t.latest}</th>
                  <th className="px-3 py-2 text-end font-medium">{t.colLiters}</th>
                  <th className="px-3 py-2 text-end font-medium">{t.colUnaccounted}</th>
                  <th className="px-5 py-2 text-end font-medium">{t.colFlags}</th>
                </tr>
              </thead>
              <tbody>
                {data.trucks.map((tr) => (
                  <tr key={tr.id} className="border-b border-[var(--border)] last:border-0">
                    <td className="px-5 py-2.5">
                      <div className="font-medium tnum">{tr.plate}</div>
                      <div className="text-[11px] text-[var(--text-muted)]">
                        {tr.label}
                        {!tr.baseline_is_learned && (
                          <span className="ms-1.5 rounded bg-black/[0.06] px-1 py-px text-[10px]">
                            {t.learning}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {rate(tr.baseline_l_per_100km)}
                    </td>
                    <td
                      className="tnum px-3 py-2.5 text-end font-medium"
                      style={{
                        color:
                          tr.deviation_pct !== null && tr.deviation_pct > 10
                            ? "var(--flag-investigate)"
                            : "var(--text-primary)",
                      }}
                    >
                      {rate(tr.latest_l_per_100km)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {num(tr.liters)}
                    </td>
                    <td
                      className="tnum px-3 py-2.5 text-end"
                      style={{
                        color:
                          tr.unaccounted_km > 0
                            ? "var(--flag-investigate)"
                            : "var(--text-muted)",
                      }}
                    >
                      {tr.unaccounted_km > 0 ? num(tr.unaccounted_km) : "—"}
                    </td>
                    <td className="tnum px-5 py-2.5 text-end">
                      {tr.open_flags > 0 ? (
                        <span
                          className="rounded px-1.5 py-0.5 text-xs font-medium text-white"
                          style={{ background: "var(--flag-investigate)" }}
                        >
                          {tr.open_flags}
                        </span>
                      ) : (
                        <span style={{ color: "var(--flag-ok)" }}>✓</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card title={t.driversTitle} sub={t.driversSub} flush>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-y border-[var(--border)] text-[11px] uppercase tracking-wide text-[var(--text-muted)]">
                  <th className="px-5 py-2 text-start font-medium">{t.colDriver}</th>
                  <th className="px-3 py-2 text-end font-medium">{t.colConsumption}</th>
                  <th className="px-3 py-2 text-end font-medium">{t.colKm}</th>
                  <th className="px-3 py-2 text-end font-medium">{t.colUnaccounted}</th>
                  <th className="px-5 py-2 text-end font-medium">{t.colExcess}</th>
                </tr>
              </thead>
              <tbody>
                {data.drivers.map((d) => (
                  <tr key={d.id} className="border-b border-[var(--border)] last:border-0">
                    <td className="px-5 py-2.5 font-medium">
                      <Link
                        to={`/drivers/${d.id}`}
                        className="hover:text-[var(--diesel)] hover:underline"
                      >
                        {d.full_name}
                      </Link>
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {rate(d.l_per_100km)}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-[var(--text-secondary)]">
                      {num(d.km)}
                    </td>
                    <td
                      className="tnum px-3 py-2.5 text-end"
                      style={{
                        color:
                          d.unaccounted_km > 0
                            ? "var(--flag-investigate)"
                            : "var(--text-muted)",
                      }}
                    >
                      {d.unaccounted_km > 0 ? num(d.unaccounted_km) : "—"}
                    </td>
                    <td
                      className="tnum px-5 py-2.5 text-end font-medium"
                      style={{
                        color:
                          d.excess_liters > 0
                            ? "var(--flag-investigate)"
                            : "var(--text-muted)",
                      }}
                    >
                      {d.excess_liters > 0 ? liters(d.excess_liters) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      {/* Method, stated in the product. A monitoring tool that can't
          explain itself gets argued with instead of acted on. */}
      <section className="rounded-lg border border-[var(--border)] bg-[var(--diesel-wash)] px-5 py-4">
        <h2 className="text-[13px] font-semibold text-[var(--text-primary)]">{t.methodTitle}</h2>
        <p className="mt-1 max-w-3xl text-[13px] leading-relaxed text-[var(--text-secondary)]">
          {t.methodBody}
        </p>
      </section>
    </div>
  );
}
