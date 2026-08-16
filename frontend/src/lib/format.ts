/** Formatting helpers. Numbers stay in Latin digits in both languages —
 *  plates, litres and odometer readings are read off machines that print
 *  them that way, and mixing digit sets in one table is a legibility loss.
 *
 *  Every value that carries a unit or a sign is wrapped in a Unicode
 *  isolate (U+2066 … U+2069). Without it, Arabic's RTL paragraph
 *  direction reorders the run and "248 L" renders as "L 248" — the
 *  number and its unit have to travel together as one LTR island. */

const ltr = (s: string) => `⁦${s}⁩`;

export const num = (v: number | null | undefined, digits = 0): string =>
  v === null || v === undefined
    ? "—"
    : v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const liters = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined ? "—" : ltr(`${num(v, digits)} L`);

export const km = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : ltr(`${num(v)} km`);

export const rate = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : num(v, 1);

export const money = (v: number | null | undefined, currency: string) =>
  v === null || v === undefined ? "—" : ltr(`${currency}${num(v)}`);

export const pct = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : ltr(`${v > 0 ? "+" : ""}${num(v, 1)}%`);

export const shortDate = (iso: string, lang: string) =>
  new Date(iso).toLocaleDateString(lang === "ar" ? "ar-EG" : "en-GB", {
    day: "numeric",
    month: "short",
  });

export const fullDate = (iso: string, lang: string) =>
  new Date(iso).toLocaleDateString(lang === "ar" ? "ar-EG" : "en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });

/** Value for a datetime-local input, in the browser's own timezone. */
export const toLocalInput = (d: Date): string => {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
};
