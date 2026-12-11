// Hungarian number and date formatting. Amounts arrive as decimal strings ("1234.50") and are
// formatted as strings, never through floating point; sums use addDecimals.
import { LOCALE, TIME_ZONE } from "./config";
import { T } from "./strings";

type Num = string | number | null | undefined;
type Decimal = `${number}`;

const cache = new Map<string, Intl.NumberFormat>();

function numberFormat(key: string, options: Intl.NumberFormatOptions): Intl.NumberFormat {
  let format = cache.get(key);
  if (!format) {
    format = new Intl.NumberFormat(LOCALE, options);
    cache.set(key, format);
  }
  return format;
}

function asDecimal(value: string | number): Decimal | number {
  return typeof value === "number" ? value : (value as Decimal);
}

/** 1 234 567 Ft, 1 234,50 EUR; a dash for no value. */
export function money(value: Num, currency: string | null | undefined = "HUF"): string {
  if (value === null || value === undefined || value === "") return T.dash;
  const code = currency || "HUF";
  const digits = code === "HUF" ? 0 : 2;
  return numberFormat(`money-${code}`, {
    style: "currency", currency: code, minimumFractionDigits: digits, maximumFractionDigits: digits,
  }).format(asDecimal(value));
}

/** 12,5 — a quantity with at most three decimals; a dash for no value. */
export function quantity(value: Num): string {
  if (value === null || value === undefined || value === "") return T.dash;
  return numberFormat("qty", { maximumFractionDigits: 3 }).format(asDecimal(value));
}

/** 0.943 → 94%; digits: decimals shown. */
export function share(value: Num, digits = 0): string {
  if (value === null || value === undefined || value === "") return T.dash;
  return numberFormat(`pct-${digits}`, {
    style: "percent", minimumFractionDigits: digits, maximumFractionDigits: digits,
  }).format(asDecimal(value));
}

/** "2026-11-18" → 2026. 11. 18. (a calendar date: no time zone shift; numeric, so columns line up). */
export function day(value: string | null | undefined): string {
  if (!value) return T.dash;
  const date = utcDay(value);
  if (!date) return value;
  return new Intl.DateTimeFormat(LOCALE, { timeZone: "UTC", year: "numeric", month: "2-digit", day: "2-digit" })
    .format(date);
}

function utcDay(value: string): Date | null {
  const [y, m, d] = value.slice(0, 10).split("-").map(Number);
  return y && m && d ? new Date(Date.UTC(y, m - 1, d)) : null;
}

/** "2026-10-01" → 2026. október (a month of a chart). */
export function monthName(value: string): string {
  const date = utcDay(value);
  return date ? new Intl.DateTimeFormat(LOCALE, { timeZone: "UTC", year: "numeric", month: "long" }).format(date) : value;
}

/** "2026-10-01" → O (the month's letter under a chart's column, where a word does not fit). */
export function monthLetter(value: string): string {
  const date = utcDay(value);
  return date ? new Intl.DateTimeFormat(LOCALE, { timeZone: "UTC", month: "narrow" }).format(date) : value;
}

/** "2026-10-01" → okt. (the month's short name under a chart's column). */
export function monthShort(value: string): string {
  const date = utcDay(value);
  return date ? new Intl.DateTimeFormat(LOCALE, { timeZone: "UTC", month: "short" }).format(date) : value;
}

/** "2026-10-01" → 2026 (under a chart's first column and every January). */
export function yearOf(value: string): string {
  return value.slice(0, 4);
}

/** "2026-11-20" → nov. 20.; with the year (2025. nov. 20.) when it is not this year. */
export function shortDay(value: string): string {
  const date = utcDay(value);
  if (!date) return value;
  const thisYear = String(new Date().getFullYear());
  return new Intl.DateTimeFormat(LOCALE, {
    timeZone: "UTC", month: "short", day: "numeric", ...(value.startsWith(thisYear) ? {} : { year: "numeric" }),
  }).format(date);
}

/** An ISO timestamp → its calendar day in Budapest, "2026-11-20". */
export function localDay(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value.slice(0, 10);
  return new Intl.DateTimeFormat("en-CA", { timeZone: TIME_ZONE, year: "numeric", month: "2-digit", day: "2-digit" })
    .format(date);
}

/** 1250000 → 1,3 M (a chart's axis: short numbers; E thousand, M million, Mrd billion). */
export function compact(value: number): string {
  return numberFormat("compact", { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

/** 0.257 → +25,7% (a change; no sign at 0); a dash for no value. */
export function change(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return T.dash;
  return numberFormat("change", {
    style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "exceptZero",
  }).format(value);
}

/** An ISO timestamp → 2026. 11. 18. 6:05 in Budapest time. */
export function moment(value: string | null | undefined): string {
  if (!value) return T.dash;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(LOCALE, {
    timeZone: TIME_ZONE, year: "numeric", month: "2-digit", day: "2-digit", hour: "numeric", minute: "2-digit",
  }).format(date);
}

/** Exact sum of decimal strings ("12.5" + "0.25" = "12.75"). */
export function addDecimals(values: readonly (string | null | undefined)[]): string {
  const parts = values.filter((v): v is string => !!v).map((v) => {
    const negative = v.startsWith("-");
    const [whole = "0", fraction = ""] = v.replace(/^[-+]/, "").split(".");
    return { negative, whole, fraction };
  });
  const scale = Math.max(0, ...parts.map((p) => p.fraction.length));
  let total = 0n;
  for (const p of parts) {
    const units = BigInt(p.whole + p.fraction.padEnd(scale, "0"));
    total += p.negative ? -units : units;
  }
  const negative = total < 0n;
  const digits = (negative ? -total : total).toString().padStart(scale + 1, "0");
  const whole = digits.slice(0, digits.length - scale);
  const fraction = scale ? "." + digits.slice(digits.length - scale) : "";
  return (negative ? "-" : "") + whole + fraction;
}
