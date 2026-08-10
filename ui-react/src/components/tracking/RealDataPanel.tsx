/**
 * Carga y edicion de los datos REALES de una variedad
 * (port de `_render_real_upload`, `_real_subir` y `_real_editar`).
 *
 * Subir es un `.xlsx` que el backend parsea; editar reconstruye el Excel desde
 * la grilla y lo sube con `replace=true`, porque el backend no tiene PATCH por
 * fila: editar = reemplazar el set completo.
 */

import { useEffect, useMemo, useState } from 'react';

import { Icon } from '@/components/layout/icons';
import { Caption, EmptyState } from '@/components/layout/primitives';
import { Button, Checkbox, FileInput, Spinner } from '@/components/ui/controls';
import { EditableGrid, type CellValue, type EditableColumn, type PasteAnchor } from '@/components/ui/EditableGrid';
import { Tabs } from '@/components/ui/Tabs';
import { applyPaste } from '@/lib/gridPaste';
import { useCatalogs } from '@/hooks/useVarieties';
import { useDeleteHistory, useHistory, useReplaceRealRows, useUploadRealExcel } from '@/hooks/useTracking';
import { realGridFromHistory } from '@/presenters/tracking';
import { blankRealRow, coerceReal, type RealRow } from '@/services/gridSchema';
import { downloadRealTemplate } from '@/services/templates';
import { toast } from '@/store/toastStore';

export function RealDataPanel({ variety }: { variety: string }) {
  return (
    <>
      <Caption>
        Cosecha <strong>ya ocurrida</strong>: mismas columnas del Excel de pronóstico más{' '}
        <code>KG/JR_H</code> (lo realmente logrado). Las opcionales (DPC, HA, DIA_COSECHA, %INDUS,
        P/BAYA) permiten separar el error del dato del error del modelo.
      </Caption>

      <div className="mt-3">
        <Tabs
          tabs={[
            { id: 'subir', label: 'Subir Excel', render: () => <UploadTab variety={variety} /> },
            { id: 'editar', label: 'Editar o eliminar', render: () => <EditTab variety={variety} /> },
          ]}
        />
      </div>
    </>
  );
}

function UploadTab({ variety }: { variety: string }) {
  const { data: catalogs } = useCatalogs();
  const [file, setFile] = useState<File | null>(null);
  const [replace, setReplace] = useState(true);
  const upload = useUploadRealExcel(variety);

  return (
    <div className="flex flex-col gap-3">
      <div>
        <Button onClick={() => void downloadRealTemplate(catalogs)}>
          <Icon name="download" size={15} />
          Plantilla Excel
        </Button>
      </div>

      <FileInput
        label="Excel de DATOS REALES (cosecha ocurrida + KG/JR_H)"
        accept=".xlsx"
        onSelect={setFile}
        selectedName={file?.name ?? null}
      />

      <Checkbox
        label="Reemplazar TODO el histórico real de la variedad"
        checked={replace}
        onChange={setReplace}
        help="Activado: borra lo anterior y deja solo este archivo. Desactivado: agrega."
      />

      <div>
        <Button
          variant="primary"
          disabled={!file}
          loading={upload.isPending}
          onClick={() => {
            if (file) upload.mutate({ file, replace });
          }}
        >
          <Icon name="upload" size={15} />
          Subir
        </Button>
      </div>
    </div>
  );
}

function EditTab({ variety }: { variety: string }) {
  const { data: catalogs } = useCatalogs();
  const { data: observations, isPending } = useHistory(variety);
  const replaceRows = useReplaceRealRows(variety);
  const deleteAll = useDeleteHistory(variety);

  const [rows, setRows] = useState<RealRow[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [confirmDelete, setConfirmDelete] = useState(false);

  // La grilla es un borrador local: se re-siembra cuando cambia el historial.
  useEffect(() => {
    setRows(observations ? realGridFromHistory(observations) : []);
    setSelectedIds([]);
  }, [observations]);

  const columns = useMemo<ReadonlyArray<EditableColumn<RealRow>>>(
    () => [
      { key: 'FUNDO', header: 'Fundo', kind: 'select', options: catalogs.fundos, required: true },
      {
        key: 'FORMATO',
        header: 'Formato',
        kind: 'select',
        options: catalogs.formatos,
        required: true,
        width: '10rem',
      },
      { key: 'FECHA', header: 'Fecha', kind: 'date', required: true },
      { key: 'KG/HA', header: 'KG/HA', kind: 'number', min: 0, step: 100, required: true },
      { key: 'KG/JR_H', header: 'KG/JR_H real', kind: 'number', min: 0, step: 0.1, required: true },
      { key: 'DPC', header: 'DPC', kind: 'number', min: 0, max: 400 },
      { key: '%INDUS', header: '%INDUS', kind: 'number', min: 0, max: 100 },
      { key: 'P/BAYA', header: 'P/BAYA', kind: 'number', min: 0 },
      { key: 'HA', header: 'HA', kind: 'number', min: 0 },
      { key: 'DIA_COSECHA', header: 'Día cosecha', kind: 'number', min: 0, max: 365, step: 1 },
    ],
    [catalogs],
  );

  const newRow = () => blankRealRow(catalogs.fundos[0] ?? '', catalogs.formatoDefault || catalogs.formatos[0] || '');

  const handleSave = () => {
    const clean = coerceReal(rows);
    if (clean.length === 0) {
      toast.warning("La grilla quedó vacía — usá 'Eliminar todos' para borrar.");
      return;
    }
    replaceRows.mutate(clean);
  };

  if (isPending) return <Spinner text="Cargando datos reales…" />;

  if (rows.length === 0 && (observations?.length ?? 0) === 0) {
    return (
      <EmptyState
        title="Sin datos reales cargados"
        icon="table"
        help={
          <>
            Subí un Excel en la pestaña <strong>Subir Excel</strong>.
          </>
        }
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <Caption>
        <strong>{rows.length}</strong> cosechas reales cargadas. Los cambios recién se aplican al
        apretar <strong>Guardar cambios</strong>, y esa operación <strong>reemplaza</strong> todo el
        histórico real de la variedad.
      </Caption>

      <EditableGrid
        caption="Datos reales de la variedad"
        rows={rows}
        columns={columns}
        selectedIds={selectedIds}
        onCellChange={(rowId, key, value: CellValue) =>
          setRows((current) =>
            current.map((row) => (row.rowId === rowId ? { ...row, [key]: value } : row)),
          )
        }
        onToggleRow={(rowId) =>
          setSelectedIds((current) =>
            current.includes(rowId) ? current.filter((id) => id !== rowId) : [...current, rowId],
          )
        }
        onToggleAll={() =>
          setSelectedIds((current) =>
            current.length === rows.length ? [] : rows.map((row) => row.rowId),
          )
        }
        onPaste={(anchor: PasteAnchor, table) =>
          setRows((current) => applyPaste({ rows: current, columns, anchor, table, createRow: newRow }))
        }
        footer={
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setRows((current) => [...current, newRow()])}>
              + Agregar fila
            </Button>
            <Button
              disabled={selectedIds.length === 0}
              onClick={() => {
                const doomed = new Set(selectedIds);
                setRows((current) => current.filter((row) => !doomed.has(row.rowId)));
                setSelectedIds([]);
              }}
            >
              <Icon name="trash" size={15} />
              Borrar seleccionadas ({selectedIds.length})
            </Button>
          </div>
        }
      />

      <div className="flex flex-wrap gap-2">
        <Button variant="primary" loading={replaceRows.isPending} onClick={handleSave}>
          <Icon name="save" size={15} />
          Guardar cambios (reemplaza el histórico)
        </Button>
        {confirmDelete ? (
          <>
            <Button
              variant="danger"
              loading={deleteAll.isPending}
              onClick={() => {
                deleteAll.mutate();
                setConfirmDelete(false);
              }}
            >
              Sí, eliminar todo
            </Button>
            <Button onClick={() => setConfirmDelete(false)}>Cancelar</Button>
          </>
        ) : (
          <Button onClick={() => setConfirmDelete(true)}>
            <Icon name="trash" size={15} />
            Eliminar todo el histórico
          </Button>
        )}
      </div>
    </div>
  );
}
