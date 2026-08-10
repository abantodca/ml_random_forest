/**
 * Aplica un bloque pegado desde Excel sobre las filas de una grilla.
 *
 * Es la parte no-visual del Ctrl+V: recorta el bloque al ancho disponible desde
 * la celda ancla, crea las filas que falten y castea cada valor segun el tipo
 * declarado por su columna. Puro y testeable — `EditableGrid` solo transporta
 * el evento.
 */

import { parseDate, toIsoDate } from '@/core/format';
import type { CellKind, EditableColumn, PasteAnchor } from '@/components/ui/EditableGrid';

/** Clave estable de una celda — la usan la grilla y el resaltado de errores. */
export const cellKey = (rowId: string, column: string): string => `${rowId}:${column}`;

export interface ApplyPasteInput<TRow extends { rowId: string }> {
  rows: readonly TRow[];
  columns: ReadonlyArray<EditableColumn<TRow>>;
  anchor: PasteAnchor;
  table: readonly string[][];
  /** Crea una fila vacia cuando el bloque pegado excede las filas existentes. */
  createRow: () => TRow;
}

export function applyPaste<TRow extends { rowId: string }>({
  rows,
  columns,
  anchor,
  table,
  createRow,
}: ApplyPasteInput<TRow>): TRow[] {
  const output = rows.map((row) => ({ ...row }));

  table.forEach((cells, offsetRow) => {
    const targetIndex = anchor.rowIndex + offsetRow;
    while (output.length <= targetIndex) output.push(createRow());

    const target = output[targetIndex];
    cells.forEach((raw, offsetColumn) => {
      const column = columns[anchor.columnIndex + offsetColumn];
      if (!column) return; // el bloque es mas ancho que la grilla: se recorta
      target[column.key] = coerce(raw, column.kind, column.options) as TRow[typeof column.key];
    });
  });

  return output;
}

/** Castea el texto pegado al tipo de la columna; `null` para numericos vacios. */
function coerce(raw: string, kind: CellKind, options?: readonly string[]): string | number | null {
  const text = raw.trim();

  if (kind === 'number') {
    if (text === '') return null;
    // Excel puede pegar "1.234,5" (es-ES) o "1,234.5" (en-US): se normaliza.
    const normalized = text.replace(/\s/g, '').replace(/,(?=\d{3}\b)/g, '').replace(',', '.');
    const value = Number(normalized);
    return Number.isFinite(value) ? value : null;
  }

  if (kind === 'date') {
    const parsed = parseDate(text);
    return parsed ? toIsoDate(parsed) : text;
  }

  if (kind === 'select' && options) {
    const upper = text.toUpperCase();
    return options.find((option) => option.toUpperCase() === upper) ?? upper;
  }

  return text;
}
