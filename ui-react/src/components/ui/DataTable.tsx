/**
 * Tabla de solo lectura — equivalente a `st.dataframe`.
 *
 * Generica sobre el tipo de fila: cada columna declara como extraer y formatear
 * su celda, lo que evita el `any` y mantiene el formateo junto a la definicion.
 * Soporta seleccion de una fila (`onSelect`), como `selection_mode="single-row"`.
 */

import type { ReactNode } from 'react';

export interface Column<TRow> {
  key: string;
  header: string;
  render: (row: TRow) => ReactNode;
  /** Alinea a la derecha y usa cifras tabulares (columnas numericas). */
  numeric?: boolean;
  width?: string;
  help?: string;
}

export interface DataTableProps<TRow> {
  rows: readonly TRow[];
  columns: ReadonlyArray<Column<TRow>>;
  rowKey: (row: TRow, index: number) => string | number;
  onSelect?: (row: TRow) => void;
  selectedKey?: string | number | null;
  /** Altura maxima con scroll interno; el encabezado queda fijo. */
  maxHeight?: number;
  emptyMessage?: string;
  caption?: string;
}

export function DataTable<TRow>({
  rows,
  columns,
  rowKey,
  onSelect,
  selectedKey = null,
  maxHeight = 460,
  emptyMessage = 'Sin datos',
  caption,
}: DataTableProps<TRow>) {
  if (rows.length === 0) {
    return <p className="caption">{emptyMessage}</p>;
  }

  return (
    <div
      className="card overflow-auto"
      style={{ maxHeight }}
      role="region"
      aria-label={caption ?? 'Tabla de datos'}
      tabIndex={0}
    >
      <table className="data-table">
        {caption ? <caption className="sr-only">{caption}</caption> : null}
        <thead>
          <tr>
            {columns.map((column) => (
              <th
                key={column.key}
                scope="col"
                title={column.help}
                style={column.width ? { width: column.width } : undefined}
                className={column.numeric ? 'num text-right' : undefined}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => {
            const key = rowKey(row, index);
            const selected = selectedKey !== null && key === selectedKey;
            return (
              <tr
                key={key}
                aria-selected={selected || undefined}
                onClick={onSelect ? () => onSelect(row) : undefined}
                className={onSelect ? 'cursor-pointer' : undefined}
              >
                {columns.map((column) => (
                  <td key={column.key} className={column.numeric ? 'num' : undefined}>
                    {column.render(row)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
