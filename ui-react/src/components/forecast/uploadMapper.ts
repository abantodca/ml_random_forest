/**
 * Alinea un Excel/CSV cargado al esquema de la grilla (port de `normalize_upload`).
 *
 * Las columnas ausentes quedan vacias y las sobrantes se descartan, igual que
 * hacia el reindex de pandas sobre `COLS`.
 */

import { parseDate, toIsoDate } from '@/core/format';
import type { SheetRow, SheetValue } from '@/lib/spreadsheet';
import { nextRowId, type GridRow } from '@/services/gridSchema';

interface Defaults {
  variety: string;
  fundo: string;
  formato: string;
}

export function rowsFromSheet(sheet: readonly SheetRow[], defaults: Defaults): GridRow[] {
  return sheet.map((raw) => {
    const row = normalizeKeys(raw);
    return {
      rowId: nextRowId(),
      VARIEDAD: text(row.VARIEDAD, defaults.variety).toUpperCase(),
      FECHA: date(row.FECHA),
      FUNDO: text(row.FUNDO, defaults.fundo).toUpperCase(),
      FORMATO: text(row.FORMATO, defaults.formato).toUpperCase(),
      'KG/HA': numeric(row['KG/HA']),
      DPC: numeric(row.DPC),
      HA: numeric(row.HA),
      DIA_COSECHA: numeric(row.DIA_COSECHA),
      '%INDUS': numeric(row['%INDUS']),
      'P/BAYA': numeric(row['P/BAYA']),
      HORAS_EFECTIVAS: numeric(row.HORAS_EFECTIVAS),
      EXTERNAL_ID: text(row.EXTERNAL_ID, ''),
    };
  });
}

/** Los encabezados llegan con espacios sobrantes desde Excel: se recortan. */
const normalizeKeys = (raw: SheetRow): SheetRow =>
  Object.fromEntries(Object.entries(raw).map(([key, value]) => [key.trim(), value]));

const text = (value: SheetValue, fallback: string): string => {
  if (value === null || value === undefined || value === '') return fallback;
  return String(value).trim();
};

const numeric = (value: SheetValue): number | null => {
  if (value === null || value === undefined || value === '') return null;
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  const parsed = Number(String(value).replace(/\s/g, '').replace(',', '.'));
  return Number.isFinite(parsed) ? parsed : null;
};

const date = (value: SheetValue): string => {
  const parsed = parseDate(value);
  return parsed ? toIsoDate(parsed) : '';
};
