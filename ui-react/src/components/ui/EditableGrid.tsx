/**
 * Grilla editable tipo planilla — equivalente a `st.data_editor`.
 *
 * Conserva las tres interacciones que documentaba el UI Streamlit:
 *  - **tecleá o pegá desde Excel** (Ctrl+V pega un bloque TSV a partir de la
 *    celda enfocada, creando filas si hacen falta),
 *  - **agregar fila** con el boton del pie,
 *  - **borrar fila(s)** marcando la casilla de seleccion de la izquierda.
 *
 * Es generica sobre la fila: cada columna declara su tipo de celda, y el
 * componente no sabe nada de pronosticos ni de datos reales.
 */

import { useCallback, type ClipboardEvent, type ReactNode } from 'react';

import { cellKey } from '@/lib/gridPaste';
import { parseDelimited } from '@/lib/spreadsheet';

export type CellKind = 'text' | 'number' | 'date' | 'select';

/** Claves editables de una fila: todas menos `rowId`, que es identidad interna. */
export type EditableKey<TRow> = Exclude<Extract<keyof TRow, string>, 'rowId'>;

export interface EditableColumn<TRow> {
  key: EditableKey<TRow>;
  header: string;
  kind: CellKind;
  options?: readonly string[];
  min?: number;
  max?: number;
  step?: number;
  required?: boolean;
  width?: string;
  help?: string;
}

export type CellValue = string | number | null;

export interface PasteAnchor {
  rowIndex: number;
  columnIndex: number;
}

export interface EditableGridProps<TRow extends { rowId: string }> {
  rows: readonly TRow[];
  columns: ReadonlyArray<EditableColumn<TRow>>;
  selectedIds: readonly string[];
  onCellChange: (rowId: string, key: EditableKey<TRow>, value: CellValue) => void;
  onToggleRow: (rowId: string) => void;
  onToggleAll: () => void;
  onPaste: (anchor: PasteAnchor, table: string[][]) => void;
  /** Claves `${rowId}:${columnKey}` de celdas con error de validacion. */
  invalidCells?: ReadonlySet<string>;
  caption: string;
  maxHeight?: number;
  footer?: ReactNode;
}

export function EditableGrid<TRow extends { rowId: string }>({
  rows,
  columns,
  selectedIds,
  onCellChange,
  onToggleRow,
  onToggleAll,
  onPaste,
  invalidCells,
  caption,
  maxHeight = 480,
  footer,
}: EditableGridProps<TRow>) {
  const allSelected = rows.length > 0 && selectedIds.length === rows.length;

  const handlePaste = useCallback(
    (event: ClipboardEvent<HTMLElement>, rowIndex: number, columnIndex: number) => {
      const text = event.clipboardData.getData('text/plain');
      // Un valor suelto sin tabs ni saltos es una edicion normal de celda.
      if (!text.includes('\t') && !text.includes('\n')) return;
      event.preventDefault();
      const table = parseDelimited(text.replace(/\n$/, ''), '\t');
      if (table.length > 0) onPaste({ rowIndex, columnIndex }, table);
    },
    [onPaste],
  );

  return (
    <div className="card overflow-auto" style={{ maxHeight }} tabIndex={-1}>
      <table className="data-table">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th scope="col" style={{ width: '2.5rem' }}>
              <input
                type="checkbox"
                aria-label="Seleccionar todas las filas"
                checked={allSelected}
                onChange={onToggleAll}
                className="size-4 accent-[var(--color-brand)]"
              />
            </th>
            <th scope="col" style={{ width: '3rem' }} className="num">
              #
            </th>
            {columns.map((column) => (
              <th
                key={column.key}
                scope="col"
                title={column.help}
                style={column.width ? { width: column.width } : undefined}
              >
                {column.header}
                {column.required ? <span aria-hidden="true"> *</span> : null}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={row.rowId} aria-selected={selectedIds.includes(row.rowId) || undefined}>
              <td>
                <input
                  type="checkbox"
                  aria-label={`Seleccionar fila ${rowIndex + 1}`}
                  checked={selectedIds.includes(row.rowId)}
                  onChange={() => onToggleRow(row.rowId)}
                  className="size-4 accent-[var(--color-brand)]"
                />
              </td>
              <td className="num text-[var(--color-ink-muted)]">{rowIndex + 1}</td>
              {columns.map((column, columnIndex) => (
                <td key={column.key} className="p-0">
                  <GridCell
                    column={column}
                    value={row[column.key] as CellValue}
                    invalid={invalidCells?.has(cellKey(row.rowId, column.key)) ?? false}
                    ariaLabel={`${column.header}, fila ${rowIndex + 1}`}
                    onChange={(value) => onCellChange(row.rowId, column.key, value)}
                    onPaste={(event) => handlePaste(event, rowIndex, columnIndex)}
                  />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {footer ? <div className="border-t border-[var(--color-hairline)] p-2">{footer}</div> : null}
    </div>
  );
}

interface GridCellProps<TRow> {
  column: EditableColumn<TRow>;
  value: CellValue;
  invalid: boolean;
  ariaLabel: string;
  onChange: (value: CellValue) => void;
  onPaste: (event: ClipboardEvent<HTMLElement>) => void;
}

function GridCell<TRow>({ column, value, invalid, ariaLabel, onChange, onPaste }: GridCellProps<TRow>) {
  const className = `grid-cell ${column.kind === 'number' ? 'num' : ''} ${invalid ? 'is-invalid' : ''}`;

  if (column.kind === 'select') {
    return (
      <select
        className={className}
        aria-label={ariaLabel}
        aria-invalid={invalid || undefined}
        value={String(value ?? '')}
        onChange={(event) => onChange(event.target.value)}
        onPaste={onPaste}
      >
        <option value="">—</option>
        {(column.options ?? []).map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
    );
  }

  if (column.kind === 'number') {
    return (
      <input
        type="number"
        className={className}
        aria-label={ariaLabel}
        aria-invalid={invalid || undefined}
        value={value ?? ''}
        min={column.min}
        max={column.max}
        step={column.step}
        onChange={(event) => onChange(event.target.value === '' ? null : Number(event.target.value))}
        onPaste={onPaste}
      />
    );
  }

  return (
    <input
      type={column.kind === 'date' ? 'date' : 'text'}
      className={className}
      aria-label={ariaLabel}
      aria-invalid={invalid || undefined}
      value={String(value ?? '')}
      onChange={(event) => onChange(event.target.value)}
      onPaste={onPaste}
    />
  );
}
