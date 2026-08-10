/**
 * Esquema de la grilla editable de pronosticos (equivalente a `COLS` del
 * presenter Streamlit) y de la grilla de datos reales de Seguimiento.
 *
 * Vive en `services/` porque lo comparten el presenter, la validacion y el
 * lector de Excel; los componentes solo consumen los tipos.
 */

import { today } from '@/core/format';

export const GRID_COLUMNS = [
  'VARIEDAD',
  'FECHA',
  'FUNDO',
  'FORMATO',
  'KG/HA',
  'DPC',
  'HA',
  'DIA_COSECHA',
  '%INDUS',
  'P/BAYA',
  'HORAS_EFECTIVAS',
  'EXTERNAL_ID',
] as const;

export type GridColumn = (typeof GRID_COLUMNS)[number];

/** Fila cruda de la grilla: los numericos admiten `null` mientras se edita. */
export interface GridRow {
  /** Clave estable para React (`key`), no viaja a la API. */
  readonly rowId: string;
  VARIEDAD: string;
  FECHA: string;
  FUNDO: string;
  FORMATO: string;
  'KG/HA': number | null;
  DPC: number | null;
  HA: number | null;
  DIA_COSECHA: number | null;
  '%INDUS': number | null;
  'P/BAYA': number | null;
  HORAS_EFECTIVAS: number | null;
  EXTERNAL_ID: string;
}

export const REAL_COLUMNS = [
  'FUNDO',
  'FORMATO',
  'FECHA',
  'KG/HA',
  'KG/JR_H',
  'DPC',
  '%INDUS',
  'P/BAYA',
  'HA',
  'DIA_COSECHA',
] as const;

export type RealColumn = (typeof REAL_COLUMNS)[number];

export interface RealRow {
  readonly rowId: string;
  FUNDO: string;
  FORMATO: string;
  FECHA: string;
  'KG/HA': number | null;
  'KG/JR_H': number | null;
  DPC: number | null;
  '%INDUS': number | null;
  'P/BAYA': number | null;
  HA: number | null;
  DIA_COSECHA: number | null;
}

let counter = 0;
/** Id local incremental — solo identifica la fila en el cliente. */
export const nextRowId = (): string => `r${Date.now().toString(36)}-${(counter += 1)}`;

/** Fila semilla de la grilla nueva (mirror de `seed_row`). */
export function seedRow(variety: string, fundo: string, formato: string): GridRow {
  return {
    rowId: nextRowId(),
    VARIEDAD: variety,
    FECHA: today(),
    FUNDO: fundo,
    FORMATO: formato,
    'KG/HA': 5000,
    DPC: 120,
    HA: 10,
    DIA_COSECHA: 30,
    '%INDUS': null,
    'P/BAYA': null,
    HORAS_EFECTIVAS: null,
    EXTERNAL_ID: '',
  };
}

/** Fila en blanco para "agregar fila" (hereda los defaults elegidos arriba). */
export function blankRow(variety: string, fundo: string, formato: string): GridRow {
  return { ...seedRow(variety, fundo, formato), 'KG/HA': null, DPC: null, HA: null, DIA_COSECHA: null };
}

export function blankRealRow(fundo: string, formato: string): RealRow {
  return {
    rowId: nextRowId(),
    FUNDO: fundo,
    FORMATO: formato,
    FECHA: today(),
    'KG/HA': null,
    'KG/JR_H': null,
    DPC: null,
    '%INDUS': null,
    'P/BAYA': null,
    HA: null,
    DIA_COSECHA: null,
  };
}

/** Descarta las filas en blanco que deja el editor (mirror de `coerce`). */
export const coerceGrid = (rows: readonly GridRow[]): GridRow[] =>
  rows.filter((row) => row.VARIEDAD.trim() !== '' && row['KG/HA'] !== null);

/** Descarta filas sin FUNDO/KG_JR_H (mirror de `coerce_real`). */
export const coerceReal = (rows: readonly RealRow[]): RealRow[] =>
  rows.filter((row) => row.FUNDO.trim() !== '' && row['KG/JR_H'] !== null);
