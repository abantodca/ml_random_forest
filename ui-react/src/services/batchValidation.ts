/**
 * Validacion del lote antes de mandarlo al backend.
 *
 * Reimplementa celda a celda el `DataFrameSchema` de pandera del UI Streamlit:
 * colecta TODAS las violaciones (fila, columna, valor, regla) en lugar de
 * cortar en la primera, para que el usuario corrija de una sola pasada.
 *
 * Los rangos son los mismos que valida el backend; duplicarlos aca es
 * deliberado — evita un viaje al servidor por un typo. Si cambian en la API,
 * cambian tambien en `COLUMNAS_*` y en las reglas de abajo.
 */

import { API_BATCH_MAX_ROWS, COLUMNAS_REQUERIDAS } from '@/core/constants';
import { parseDate } from '@/core/format';
import type { Catalogs } from '@/schemas/models';
import type { GridRow } from './gridSchema';

export interface ValidationIssue {
  /** Numero de fila visible en la grilla (1-based). */
  fila: number;
  columna: string;
  valor: string;
  motivo: string;
}

export class BatchValidationError extends Error {
  readonly issues: ValidationIssue[];

  constructor(issues: ValidationIssue[]) {
    super(`${issues.length} errores de validación`);
    this.name = 'BatchValidationError';
    this.issues = issues;
  }
}

/** Columnas de la grilla cuyo valor es `number | null`. */
type NumericColumn = 'KG/HA' | 'DPC' | 'HA' | 'DIA_COSECHA' | '%INDUS' | 'P/BAYA' | 'HORAS_EFECTIVAS';

interface NumericRule {
  column: NumericColumn;
  /** Limite inferior inclusivo — igual que `pa.Check.in_range` (0.001 => "> 0" en la practica). */
  min: number;
  max: number;
  required: boolean;
  integer?: boolean;
  motivo: string;
}

const NUMERIC_RULES: readonly NumericRule[] = [
  {
    column: 'KG/HA',
    min: 0.001,
    max: 100_000,
    required: true,
    motivo: 'Debe estar entre 0 (excl.) y 100000',
  },
  { column: 'DPC', min: 0, max: 400, required: true, motivo: 'Debe estar entre 0 y 400' },
  {
    column: 'HA',
    min: 0.001,
    max: 10_000,
    required: true,
    motivo: 'Debe estar entre 0 (excl.) y 10000',
  },
  {
    column: 'DIA_COSECHA',
    min: 0,
    max: 365,
    required: true,
    integer: true,
    motivo: 'Debe estar entre 0 y 365',
  },
  { column: '%INDUS', min: 0, max: 100, required: false, motivo: 'Debe estar entre 0 y 100' },
  {
    column: 'P/BAYA',
    min: 0.001,
    max: 100,
    required: false,
    motivo: 'Debe estar entre 0 (excl.) y 100',
  },
  {
    column: 'HORAS_EFECTIVAS',
    min: 0,
    max: 24,
    required: false,
    motivo: 'Debe estar entre 0 y 24',
  },
];

/** Normaliza texto igual que `_normalize_columns`: trim, mayusculas, espacios colapsados. */
export const normalizeText = (value: string): string =>
  value.trim().toUpperCase().replace(/\s+/g, ' ');

/** Normaliza una fila (VARIEDAD/FUNDO/FORMATO en mayusculas) sin mutar la original. */
export const normalizeRow = (row: GridRow): GridRow => ({
  ...row,
  VARIEDAD: normalizeText(row.VARIEDAD),
  FUNDO: normalizeText(row.FUNDO),
  FORMATO: normalizeText(row.FORMATO),
  EXTERNAL_ID: row.EXTERNAL_ID.trim(),
});

export interface ValidateOptions {
  catalogs: Catalogs;
  validVarieties: readonly string[];
}

/**
 * Normaliza y valida las filas. Devuelve las filas normalizadas o lanza
 * `BatchValidationError` con el detalle celda a celda.
 */
export function validateBatch(
  rows: readonly GridRow[],
  { catalogs, validVarieties }: ValidateOptions,
): GridRow[] {
  const normalized = rows.map(normalizeRow);
  const issues: ValidationIssue[] = [];

  const missing = missingRequiredColumns();
  if (missing.length > 0) {
    throw new BatchValidationError(
      missing.map((columna) => ({
        fila: 0,
        columna,
        valor: '(ausente)',
        motivo: 'Columna obligatoria faltante',
      })),
    );
  }

  const oversized = oversizedVarieties(normalized);
  if (oversized.length > 0) throw new BatchValidationError(oversized);

  const allowedVarieties = new Set(validVarieties.map(normalizeText));
  const allowedFormatos = new Set(catalogs.formatos);
  const allowedFundos = new Set(catalogs.fundos);

  normalized.forEach((row, index) => {
    const fila = index + 1;
    const add = (columna: string, valor: unknown, motivo: string) =>
      issues.push({ fila, columna, valor: displayValue(valor), motivo });

    if (!parseDate(row.FECHA)) {
      add('FECHA', row.FECHA, 'Formato de fecha inválido (use YYYY-MM-DD)');
    }
    if (!row.VARIEDAD) {
      add('VARIEDAD', row.VARIEDAD, 'Valor obligatorio');
    } else if (allowedVarieties.size > 0 && !allowedVarieties.has(row.VARIEDAD)) {
      add('VARIEDAD', row.VARIEDAD, 'Variedad no reconocida en el catálogo');
    }
    validateCategory(add, 'FORMATO', row.FORMATO, allowedFormatos);
    validateCategory(add, 'FUNDO', row.FUNDO, allowedFundos);

    for (const rule of NUMERIC_RULES) {
      validateNumeric(add, rule, row[rule.column]);
    }
  });

  if (issues.length > 0) throw new BatchValidationError(issues);
  return normalized;
}

function validateCategory(
  add: (columna: string, valor: unknown, motivo: string) => void,
  columna: 'FORMATO' | 'FUNDO',
  value: string,
  allowed: ReadonlySet<string>,
): void {
  if (!value) {
    add(columna, value, 'Valor obligatorio');
    return;
  }
  if (allowed.size > 0 && !allowed.has(value)) {
    add(columna, value, `Valor no permitido. Aceptados: ${[...allowed].join(', ')}`);
  }
}

function validateNumeric(
  add: (columna: string, valor: unknown, motivo: string) => void,
  rule: NumericRule,
  value: number | null,
): void {
  if (value === null) {
    if (rule.required) add(rule.column, value, 'Valor obligatorio');
    return;
  }
  if (!Number.isFinite(value)) {
    add(rule.column, value, 'Debe ser un número');
    return;
  }
  if (rule.integer && !Number.isInteger(value)) {
    add(rule.column, value, 'Debe ser un número entero');
    return;
  }
  if (value < rule.min || value > rule.max) add(rule.column, value, rule.motivo);
}

/**
 * En la grilla de React el esquema es fijo, asi que esto solo puede fallar si
 * alguien cambia `COLUMNAS_REQUERIDAS` sin tocar `GRID_COLUMNS`. Se mantiene
 * como red de seguridad equivalente al chequeo de columnas de pandera.
 */
function missingRequiredColumns(): string[] {
  const gridColumns = new Set<string>([
    'VARIEDAD',
    'FECHA',
    'FUNDO',
    'FORMATO',
    'KG/HA',
    'DPC',
    'HA',
    'DIA_COSECHA',
  ]);
  return COLUMNAS_REQUERIDAS.filter((column) => !gridColumns.has(column));
}

/** El backend acepta como maximo 1000 filas por variedad y por lote. */
function oversizedVarieties(rows: readonly GridRow[]): ValidationIssue[] {
  const counts = new Map<string, number>();
  for (const row of rows) counts.set(row.VARIEDAD, (counts.get(row.VARIEDAD) ?? 0) + 1);

  return [...counts.entries()]
    .filter(([, count]) => count > API_BATCH_MAX_ROWS)
    .map(([variety, count]) => ({
      fila: 0,
      columna: 'VARIEDAD',
      valor: variety,
      motivo: `${count} filas exceden el máximo de ${API_BATCH_MAX_ROWS} por lote`,
    }));
}

const displayValue = (value: unknown): string =>
  value === null || value === undefined || value === '' ? '(vacío)' : String(value);

export const affectedColumns = (issues: readonly ValidationIssue[]): string[] =>
  [...new Set(issues.map((issue) => issue.columna))].sort((a, b) => a.localeCompare(b));
