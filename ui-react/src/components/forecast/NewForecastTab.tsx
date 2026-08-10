/**
 * Pestana «Nuevo pronóstico»: defaults + carga de Excel + grilla editable +
 * validacion inline + ejecucion del lote. Port de `_render_new`,
 * `_render_defaults_section`, `_render_upload_section` y `_handle_predict`.
 *
 * **1 fila = pronóstico individual · N filas = lote.**
 */

import { useEffect, useMemo, useState } from 'react';

import { Bullet, FigureNote } from '@/components/charts';
import { Icon } from '@/components/layout/icons';
import { Banner, SectionTitle } from '@/components/layout/primitives';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { EditableGrid, type CellValue, type EditableColumn } from '@/components/ui/EditableGrid';
import { Expander } from '@/components/ui/Expander';
import { Button, FileInput, ProgressBar, Select } from '@/components/ui/controls';
import { errorMessage } from '@/core/errors';
import { fmt, fmtPct } from '@/core/format';
import { richText } from '@/lib/richText';
import { applyPaste, cellKey } from '@/lib/gridPaste';
import { readSpreadsheet } from '@/lib/spreadsheet';
import { useRunBatch } from '@/hooks/useForecasts';
import { useCatalogs, useLoadedVarietyNames, useVarieties } from '@/hooks/useVarieties';
import { coerceGrid, type GridRow } from '@/services/gridSchema';
import {
  BatchValidationError,
  affectedColumns,
  validateBatch,
  type ValidationIssue,
} from '@/services/batchValidation';
import { downloadForecastTemplate } from '@/services/templates';
import { preSummaryText, type BatchRunResult } from '@/presenters/forecast';
import { JORNADA_HORAS, MAPE_APTO, MAPE_LIMITE } from '@/services/business';
import { useGridStore } from '@/store/gridStore';
import { toast } from '@/store/toastStore';
import { rowsFromSheet } from './uploadMapper';
import { ResultsSection } from './ResultsSection';

const ISSUE_COLUMNS: ReadonlyArray<Column<ValidationIssue>> = [
  { key: 'fila', header: 'Fila', render: (issue) => issue.fila || '—', numeric: true },
  { key: 'columna', header: 'Columna', render: (issue) => issue.columna },
  { key: 'valor', header: 'Valor', render: (issue) => issue.valor },
  { key: 'motivo', header: 'Motivo', render: (issue) => issue.motivo },
];

export function NewForecastTab({ allNames }: { allNames: readonly string[] }) {
  const { data: catalogs } = useCatalogs();
  const loadedNames = useLoadedVarietyNames();
  const runBatch = useRunBatch();

  const {
    rows,
    selectedIds,
    defaults,
    setDefaults,
    seedIfEmpty,
    setCell,
    addRow,
    replaceRows,
    deleteSelected,
    toggleSelected,
    toggleSelectAll,
  } = useGridStore();

  const [issues, setIssues] = useState<ValidationIssue[]>([]);
  const [result, setResult] = useState<BatchRunResult | null>(null);
  const [progress, setProgress] = useState<{ value: number; text: string } | null>(null);

  const fundos = catalogs.fundos;
  const formatos = catalogs.formatos;
  const formatoDefault = catalogs.formatoDefault || formatos[0] || '';

  // Siembra la grilla cuando ya hay variedades y catálogos disponibles.
  useEffect(() => {
    if (allNames.length === 0) return;
    const variety = defaults.variety || loadedNames[0] || allNames[0];
    const fundo = defaults.fundo || fundos[0] || '';
    const formato = defaults.formato || formatoDefault;
    seedIfEmpty({ variety, fundo, formato });
  }, [allNames, loadedNames, fundos, formatoDefault, defaults, seedIfEmpty]);

  const columns = useMemo<ReadonlyArray<EditableColumn<GridRow>>>(
    () => [
      { key: 'VARIEDAD', header: 'Variedad', kind: 'select', options: allNames, required: true, width: '10rem' },
      { key: 'FECHA', header: 'Fecha', kind: 'date', required: true, width: '9rem' },
      { key: 'FUNDO', header: 'Fundo', kind: 'select', options: fundos, required: true },
      { key: 'FORMATO', header: 'Formato', kind: 'select', options: formatos, required: true, width: '10rem' },
      { key: 'KG/HA', header: 'KG/HA', kind: 'number', min: 0, max: 100_000, step: 100, required: true },
      { key: 'DPC', header: 'DPC', kind: 'number', min: 0, max: 400, step: 1, required: true },
      { key: 'HA', header: 'HA', kind: 'number', min: 0, max: 10_000, step: 0.5, required: true },
      { key: 'DIA_COSECHA', header: 'Día cosecha', kind: 'number', min: 0, max: 365, step: 1, required: true },
      { key: '%INDUS', header: '%INDUS', kind: 'number', min: 0, max: 100, step: 0.5, help: 'Opcional' },
      { key: 'P/BAYA', header: 'P/BAYA (g)', kind: 'number', min: 0, max: 100, step: 0.1, help: 'Opcional' },
      {
        key: 'HORAS_EFECTIVAS',
        header: 'Horas efect.',
        kind: 'number',
        min: 0,
        max: 24,
        step: 0.5,
        help: 'Opcional → KGJN',
      },
      { key: 'EXTERNAL_ID', header: 'ID externo', kind: 'text', help: 'Opcional' },
    ],
    [allNames, fundos, formatos],
  );

  /** Celdas a resaltar: `fila` de un issue es 1-based sobre las filas limpias. */
  const invalidCells = useMemo(() => {
    const clean = coerceGrid(rows);
    const keys = new Set<string>();
    for (const issue of issues) {
      const row = clean[issue.fila - 1];
      if (row) keys.add(cellKey(row.rowId, issue.columna));
    }
    return keys;
  }, [issues, rows]);

  const summary = useMemo(() => preSummaryText(coerceGrid(rows)), [rows]);

  const handlePredict = () => {
    setIssues([]);
    setResult(null);

    const clean = coerceGrid(rows);
    if (clean.length === 0) {
      toast.warning('La grilla está vacía — agregá al menos una fila con VARIEDAD y KG/HA.');
      return;
    }

    let valid: GridRow[];
    try {
      valid = validateBatch(clean, { catalogs, validVarieties: allNames });
    } catch (error) {
      if (error instanceof BatchValidationError) {
        setIssues(error.issues);
        return;
      }
      toast.danger(`Error inesperado de validación: ${errorMessage(error)}`);
      return;
    }

    setProgress({ value: 0, text: 'Procesando...' });
    runBatch.mutate(
      {
        rows: valid,
        onProgress: (value, text) => setProgress({ value, text }),
      },
      {
        onSettled: () => setProgress(null),
        onSuccess: (batchResult) => {
          for (const message of batchResult.errors) toast.danger(message);
          if (batchResult.preds.length > 0) setResult(batchResult);
        },
        onError: (error) => toast.danger(errorMessage(error)),
      },
    );
  };

  return (
    <div className="flex flex-col gap-3">
      <DefaultsSection
        allNames={allNames}
        fundos={fundos}
        formatos={formatos}
        defaults={defaults}
        onChange={setDefaults}
      />

      <ModelConfidence variety={defaults.variety} />

      <UploadSection onLoaded={replaceRows} defaults={defaults} />

      <SectionTitle aside="1 fila = pronóstico individual · N filas = lote">
        Datos a pronosticar
      </SectionTitle>

      <Expander title="Cómo se usa la grilla">
        <ul className="flex list-disc flex-col gap-1 pl-5 text-sm leading-relaxed">
          <li>
            Pegá desde Excel con <strong>Ctrl+V</strong> sobre cualquier celda: se crean las filas
            que hagan falta.
          </li>
          <li>
            <strong>%INDUS</strong>, <strong>P/BAYA</strong> y <strong>HORAS_EFECTIVAS</strong> son
            opcionales; el resto de las columnas son obligatorias.
          </li>
          <li>
            Nada se guarda hasta apretar <strong>Predecir y guardar</strong>. Para corregir o borrar
            algo ya guardado, andá a <strong>Historial</strong>.
          </li>
        </ul>
      </Expander>
      <EditableGrid
        caption="Grilla de pronósticos a generar"
        rows={rows}
        columns={columns}
        selectedIds={selectedIds}
        invalidCells={invalidCells}
        onCellChange={(rowId, key, value: CellValue) => setCell(rowId, key, value)}
        onToggleRow={toggleSelected}
        onToggleAll={toggleSelectAll}
        onPaste={(anchor, table) =>
          replaceRows(
            applyPaste({
              rows,
              columns,
              anchor,
              table,
              createRow: () => ({
                ...rows[0],
                rowId: `p${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`,
              }),
            }),
          )
        }
        footer={
          <div className="flex flex-wrap gap-2">
            <Button onClick={addRow}>
              <Icon name="plus" size={15} />
              Agregar fila
            </Button>
            <Button disabled={selectedIds.length === 0} onClick={deleteSelected}>
              <Icon name="trash" size={15} />
              Borrar seleccionadas ({selectedIds.length})
            </Button>
          </div>
        }
      />

      {summary ? <Banner variant="info" message={summary} /> : null}

      {issues.length > 0 ? (
        <div>
          <SectionTitle>Errores que impiden predecir</SectionTitle>
          <Banner
            variant="danger"
            message={`**${issues.length} problema(s)** encontrados. Corregí las celdas marcadas abajo y volvé a predecir.`}
          />
          <p className="caption my-1">
            Columnas afectadas: {richText(affectedColumns(issues).map((c) => `**${c}**`).join(', '))}
          </p>
          <DataTable
            rows={issues}
            columns={ISSUE_COLUMNS}
            rowKey={(issue, index) => `${issue.fila}-${issue.columna}-${index}`}
            caption="Errores de validación"
          />
        </div>
      ) : null}

      <div>
        <Button
          variant="primary"
          loading={runBatch.isPending}
          onClick={handlePredict}
          disabled={rows.length === 0}
        >
          <Icon name="target" size={16} />
          Predecir y guardar
        </Button>
      </div>

      {progress ? <ProgressBar value={progress.value} text={progress.text} /> : null}

      {result ? <ResultsSection result={result} /> : null}
    </div>
  );
}

/**
 * Con que precision viene trabajando el modelo de la variedad elegida, ANTES de
 * apretar predecir. Sin esto el numero que sale despues no tiene escala: 5.1
 * kg/jornal-hora no dice nada si no se sabe que el modelo se equivoca ~0.7.
 */
function ModelConfidence({ variety }: { variety: string }) {
  const { data: varieties } = useVarieties();
  const model = varieties.find((item) => item.name === variety);
  if (!model || !model.modelLoaded || !Number.isFinite(model.mape)) return null;

  const tone = model.mape < MAPE_APTO ? 'success' : model.mape < MAPE_LIMITE ? 'warning' : 'danger';

  return (
    <div className="card card-pad">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="metric-label">Precisión conocida del modelo · {model.name}</div>
        <span className={`badge ${tone}`}>
          {model.mape < MAPE_LIMITE ? 'Apto para planificar' : 'Usar con reservas'}
        </span>
      </div>

      <p className="mt-2 text-sm leading-relaxed text-[var(--color-ink-secondary)]">
        En validación se equivoca <strong>{fmt(model.mae)} kg por jornal-hora</strong> (
        {fmt(model.mae * JORNADA_HORAS)} kg por jornada), un <strong>{fmtPct(model.mape)}</strong> del
        valor real. Ese es el margen con el que hay que leer los números de abajo.
      </p>

      <div className="mt-3">
        <Bullet
          value={Math.min(model.mape, 30)}
          max={30}
          bands={[
            { to: MAPE_APTO, tone: 'good', label: `Apto (<${MAPE_APTO}%)` },
            { to: MAPE_LIMITE, tone: 'warn', label: `Con monitoreo (<${MAPE_LIMITE}%)` },
            { to: 30, tone: 'bad', label: `No apto (≥${MAPE_LIMITE}%)` },
          ]}
          target={MAPE_LIMITE}
          ticks={[0, MAPE_APTO, MAPE_LIMITE, 30]}
          formatTick={(v) => `${v}%`}
          ariaLabel={`Error de validación ${fmtPct(model.mape)} frente a los umbrales de aptitud`}
        />
      </div>
      <FigureNote>
        Métrica <strong>out-of-fold</strong>: cada predicción de la validación la hizo un modelo que
        no vio esa cosecha al entrenar. Al predecir, cada fila se contrasta además contra el rango
        histórico de sus variables (abajo, en confiabilidad).
      </FigureNote>
    </div>
  );
}

function DefaultsSection({
  allNames,
  fundos,
  formatos,
  defaults,
  onChange,
}: {
  allNames: readonly string[];
  fundos: readonly string[];
  formatos: readonly string[];
  defaults: { variety: string; fundo: string; formato: string };
  onChange: (patch: Partial<{ variety: string; fundo: string; formato: string }>) => void;
}) {
  return (
    <div>
      <SectionTitle aside="Se aplican a las filas nuevas y a la plantilla">
        Valores por defecto
      </SectionTitle>
      <div className="grid grid-cols-1 items-end gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Select
          label="Variedad"
          value={defaults.variety}
          options={allNames}
          onChange={(variety) => onChange({ variety })}
        />
        <Select
          label="Fundo"
          value={defaults.fundo}
          options={fundos}
          onChange={(fundo) => onChange({ fundo })}
        />
        <Select
          label="Formato"
          value={defaults.formato}
          options={formatos}
          onChange={(formato) => onChange({ formato })}
        />
        <Button
          fullWidth
          onClick={() =>
            void downloadForecastTemplate(defaults.variety, defaults.fundo, defaults.formato)
          }
        >
          <Icon name="download" size={15} />
          Plantilla Excel
        </Button>
      </div>
    </div>
  );
}

function UploadSection({
  onLoaded,
  defaults,
}: {
  onLoaded: (rows: GridRow[]) => void;
  defaults: { variety: string; fundo: string; formato: string };
}) {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    if (!file) return;
    setBusy(true);
    try {
      const sheet = await readSpreadsheet(file);
      onLoaded(rowsFromSheet(sheet, defaults));
      toast.success(`${sheet.length} fila(s) cargadas a la grilla.`);
    } catch (error) {
      toast.danger(`No se pudo leer el archivo: ${errorMessage(error)}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Expander title="Cargar un Excel con los datos a pronosticar (sin KG/JR_H)">
      <div className="flex flex-col gap-3">
        <FileInput
          label="Excel de pronósticos (a predecir)"
          accept=".xlsx,.csv"
          onSelect={setFile}
          selectedName={file?.name ?? null}
        />
        <div>
          <Button disabled={!file} loading={busy} onClick={() => void load()}>
            Cargar a la grilla
          </Button>
        </div>
      </div>
    </Expander>
  );
}
