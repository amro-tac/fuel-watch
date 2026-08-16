import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { Dashboard } from "../api/client";
import { clearAuth, getUser } from "../lib/auth";
import { useLanguage } from "../lib/LanguageContext";

export default function Layout() {
  const navigate = useNavigate();
  const location = useLocation();
  const user = getUser();
  const { t, lang, toggle } = useLanguage();
  const [status, setStatus] = useState<Pick<
    Dashboard,
    "pump_feed_live" | "open_review" | "open_investigate" | "open_yard"
  > | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    api
      .get<Dashboard>("/dashboard?days=90")
      .then((d) =>
        setStatus({
          pump_feed_live: d.pump_feed_live,
          open_review: d.open_review,
          open_investigate: d.open_investigate,
          open_yard: d.open_yard,
        })
      )
      .catch(() => setStatus(null));
  }, [location.pathname]);

  // Close the drawer on navigation — leaving it open over the page the
  // user just asked for is the classic mobile-nav annoyance.
  useEffect(() => setMenuOpen(false), [location.pathname]);

  const openFlags = status
    ? status.open_review + status.open_investigate + status.open_yard
    : 0;

  const NAV = [
    { to: "/", label: t.navDashboard, icon: "▦" },
    { to: "/flags", label: t.navFlags, icon: "⚑", badge: openFlags },
    { to: "/fills", label: t.navFills, icon: "◍" },
    { to: "/trips", label: t.navTrips, icon: "⇢" },
    { to: "/tank", label: t.navTank, icon: "⬓" },
    { to: "/device", label: t.navDevice, icon: "⧉" },
    { to: "/fleet", label: t.navFleet, icon: "⬒" },
  ];

  const lamp = `pilot-lamp ${status?.pump_feed_live ? "pilot-lamp--live" : "pilot-lamp--manual"}`;

  const sidebarBody = (
    <>
      <div className="border-b border-neutral-800 px-5 py-5">
        <div className="flex items-center gap-2">
          <span className={lamp} />
          <span className="text-[17px] font-semibold tracking-tight text-white">{t.brand}</span>
        </div>
        <div className="mt-0.5 text-xs text-neutral-500">{t.brandSubtitle}</div>
      </div>

      <nav className="flex-1 overflow-y-auto py-3">
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === "/"}
            className={({ isActive }) =>
              `flex items-center gap-2.5 border-e-2 px-5 py-2.5 text-sm transition-colors ${
                isActive
                  ? "border-[var(--diesel)] bg-neutral-900 font-medium text-white"
                  : "border-transparent text-neutral-400 hover:bg-neutral-900/60 hover:text-neutral-200"
              }`
            }
          >
            <span className="w-4 text-center">{item.icon}</span>
            {item.label}
            {!!item.badge && (
              <span
                className="tnum ms-auto rounded px-1.5 py-0.5 text-[10px] font-semibold text-white"
                style={{ background: "var(--flag-investigate)" }}
              >
                {item.badge}
              </span>
            )}
          </NavLink>
        ))}

        {/* The attendant's screen. Separated from the analyst's pages
            because it is a different job done by a different person. */}
        <NavLink
          to="/pump"
          className="mx-4 mt-3 flex items-center justify-center gap-2 rounded-md border border-[var(--diesel)]/50 py-2 text-sm font-medium text-[#e8a765] transition-colors hover:bg-[var(--diesel)]/15"
        >
          ⛽ {t.navPump}
        </NavLink>
      </nav>

      <div
        className="mx-4 mb-3 rounded-md border border-neutral-800 px-3 py-2.5 text-[11px] leading-relaxed text-neutral-500"
        title={status?.pump_feed_live ? t.pumpLiveHint : t.pumpManualHint}
      >
        <div className="mb-1 flex items-center gap-2 font-medium text-neutral-300">
          <span className={lamp} />
          {status?.pump_feed_live ? t.pumpLive : t.pumpManual}
        </div>
        {status?.pump_feed_live ? t.pumpLiveHint : t.pumpManualHint}
      </div>

      <div className="border-t border-neutral-800 px-5 py-4 text-sm">
        <div className="truncate font-medium text-neutral-200">
          {user?.full_name || user?.email}
        </div>
        <div className="text-xs text-neutral-500">{user?.role ? t.roleLabel[user.role] : ""}</div>
        <div className="mt-2 flex items-center gap-3">
          <button
            onClick={() => {
              clearAuth();
              navigate("/login");
            }}
            className="text-xs text-neutral-500 transition-transform hover:text-[var(--diesel)] active:scale-95"
          >
            {t.signOut}
          </button>
          <span className="text-neutral-700">·</span>
          <button
            onClick={toggle}
            className="text-xs text-neutral-500 transition-transform hover:text-white active:scale-95"
            lang={lang === "ar" ? "en" : "ar"}
          >
            {t.langToggle}
          </button>
        </div>
      </div>
    </>
  );

  return (
    <div className="flex min-h-screen flex-col lg:flex-row">
      {/* Mobile: a bar with a drawer. The dispatcher checks this from a
          phone in the yard as often as from the office desk. */}
      <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-neutral-800 bg-[var(--asphalt)] px-4 py-3 lg:hidden">
        <button
          onClick={() => setMenuOpen((v) => !v)}
          aria-label={t.menu}
          aria-expanded={menuOpen}
          className="-ms-1 rounded p-2 text-neutral-300 transition-colors hover:bg-white/10 active:scale-95"
        >
          <span className="block h-0.5 w-5 bg-current" />
          <span className="mt-1 block h-0.5 w-5 bg-current" />
          <span className="mt-1 block h-0.5 w-5 bg-current" />
        </button>
        <span className={lamp} />
        <span className="font-semibold text-white">{t.brand}</span>
        {openFlags > 0 && (
          <span
            className="tnum ms-auto rounded px-2 py-0.5 text-xs font-semibold text-white"
            style={{ background: "var(--flag-investigate)" }}
          >
            {openFlags}
          </span>
        )}
      </header>

      {menuOpen && (
        <>
          <div
            className="animate-backdrop-in fixed inset-0 z-40 bg-black/50 lg:hidden"
            onClick={() => setMenuOpen(false)}
          />
          <aside className="fixed inset-y-0 z-50 flex w-64 flex-col bg-[var(--asphalt)] text-neutral-300 shadow-xl lg:hidden">
            {sidebarBody}
          </aside>
        </>
      )}

      <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col border-e border-neutral-800 bg-[var(--asphalt)] text-neutral-300 lg:flex">
        {sidebarBody}
      </aside>

      <main className="min-w-0 flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-6">
        <Outlet />
      </main>
    </div>
  );
}
