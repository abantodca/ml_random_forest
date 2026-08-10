/**
 * Formateo numerico y de fechas equivalente a los f-strings de Python.
 *
 * Se fija el locale `en-US` a proposito: replica exactamente el separador de
 * miles/decimales que producia `f"{v:,.2f}"` en el UI Streamlit, de modo que
 * los reportes impresos por una y otra UI sean identicos.
 */

const NUMBER_LOCALE = 'en-US';

const cache = new Map<string, Intl.NumberFormat>();

function formatter(decimals: number, grouping: boolean): Intl.NumberFormat {
  const key = `${decimals}:${grouping}`;
  let found = cache.get(key);
  if (!found) {
    found = new Intl.NumberFormat(NUMBER_LOCALE, {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
      useGrouping: grouping,
    });
    cache.set(key, found);
  }
  return found;
}

/** `f"{v:.2f}"` — decimales fijos, sin separador de miles. */
export const fmt = (value: number | null | undefined, decimals = 2, fallback = '—'): string =>
  value === null || value === undefined || !Number.isFinite(value)
    ? fallback
    : formatter(decimals, false).format(value);

/** `f"{v:,.2f}"` — decimales fijos con separador de miles. */
export const fmtGrouped = (value: number | null | undefined, decimals = 2, fallback = '—'): string =>
  value === null || value === undefined || !Number.isFinite(value)
    ? fallback
    : formatter(decimals, true).format(value);

/** `f"{v:+.2f}"` — siempre con signo (sesgo, errores, gaps). */
export const fmtSigned = (value: number | null | undefined, decimals = 2, fallback = '—'): string => {
  if (value === null || value === undefined || !Number.isFinite(value)) return fallback;
  const body = formatter(decimals, false).format(Math.abs(value));
  return `${value < 0 ? '-' : '+'}${body}`;
};

/** `f"{v:.1f}%"`. */
export const fmtPct = (value: number | null | undefined, decimals = 1, fallback = '—'): string =>
  value === null || value === undefined || !Number.isFinite(value)
    ? fallback
    : `${formatter(decimals, false).format(value)}%`;

/** `f"{v:+.1f}%"`. */
export const fmtPctSigned = (value: number | null | undefined, decimals = 1, fallback = '—'): string =>
  value === null || value === undefined || !Number.isFinite(value)
    ? fallback
    : `${fmtSigned(value, decimals)}%`;

/** Redondeo a N decimales conservando el tipo numerico (para tablas y payloads). */
export const round = (value: number, decimals = 2): number => {
  const factor = 10 ** decimals;
  return Math.round(value * factor) / factor;
};

/** `'2026-04-10T12:00:00'` → `'2026-04-10'`. */
export const isoDate = (value: string): string => value.slice(0, 10);

/** `Date` → `'YYYY-MM-DD'` en hora local (evita el corrimiento de `toISOString`). */
export function toIsoDate(value: Date): string {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, '0');
  const day = String(value.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

export const today = (): string => toIsoDate(new Date());

/**
 * `'2026-04-10'` → `'2026-W15'` (ano-semana ISO). Devuelve `fallback` si no parsea.
 * Mirror de `iso_week` / `_iso_week_label` del UI Streamlit.
 */
export function isoWeek(fecha: string, fallback = '—'): string {
  const parsed = parseDate(fecha);
  if (!parsed) return fallback;
  // Algoritmo ISO-8601: el jueves de la semana define el ano.
  const target = new Date(Date.UTC(parsed.getFullYear(), parsed.getMonth(), parsed.getDate()));
  const dayNumber = target.getUTCDay() || 7;
  target.setUTCDate(target.getUTCDate() + 4 - dayNumber);
  const yearStart = new Date(Date.UTC(target.getUTCFullYear(), 0, 1));
  const week = Math.ceil(((target.getTime() - yearStart.getTime()) / 86_400_000 + 1) / 7);
  return `${target.getUTCFullYear()}-W${String(week).padStart(2, '0')}`;
}

/** Parseo tolerante de fechas: acepta `Date`, ISO, `DD/MM/YYYY` y seriales de Excel. */
export function parseDate(value: unknown): Date | null {
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;
  if (typeof value === 'number' && Number.isFinite(value)) return excelSerialToDate(value);
  if (typeof value !== 'string') return null;

  const text = value.trim();
  if (!text) return null;

  const isoMatch = /^(\d{4})-(\d{2})-(\d{2})/.exec(text);
  if (isoMatch) {
    return new Date(Number(isoMatch[1]), Number(isoMatch[2]) - 1, Number(isoMatch[3]));
  }
  const dmyMatch = /^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/.exec(text);
  if (dmyMatch) {
    return new Date(Number(dmyMatch[3]), Number(dmyMatch[2]) - 1, Number(dmyMatch[1]));
  }
  const parsed = new Date(text);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

/** Serial de Excel (dias desde 1899-12-30) → `Date`. */
function excelSerialToDate(serial: number): Date | null {
  if (serial <= 0 || serial > 60_000) return null;
  const utcDays = Math.floor(serial) - 25_569;
  return new Date(utcDays * 86_400_000);
}
