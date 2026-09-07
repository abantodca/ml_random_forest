/**
 * Resultados del lote: KPIs, tabla ordenada, histograma y los dos niveles de
 * drift (estadistico del lote y por registro). Port de `_render_results`.
 */

import { useMemo, useState } from 'react';

import { FigureNote, IntervalBar, Plot, buildKghoraHistogram } from '@/components/charts';
import { BatchDriftPanel } from '@/components/drift/BatchDriftPanel';
import { DriftPanel } from '@/components/drift/DriftPanel';
import { Banner, CardGrid, Metric, SectionTitle } from '@/components/layout/primitives';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { Select } from '@/components/ui/controls';
import { DRIFT_BADGE } from '@/core/constants';
import { fmt, fmtGrouped } from '@/core/format';
import { buildResultsVM, type BatchRunResult, type PredRow } from '@/presenters/forecast';
import { JORNADA_HORAS } from '@/services/business';

function SinglePrediction({ rows }: { rows: readonly PredRow[] }) {
  const [scenarioHours, setScenarioHours] = useState(JORNADA_HORAS);
  if (rows.length !== 1) return null;
  const row = rows[0];
  const lo = row.kghoraLo;
  const hi = row.kghoraHi;
  const validBand = lo !== null && hi !== null && lo <= row.kghoraPred && hi >= row.kghoraPred;
  const hours = row.horasEfectivas ?? scenarioHours;
  return <section className="card card-pad" aria-label="Predicción individual">
    <div className="metric-label">Productividad pronosticada</div>
    <p className="caption">{row.variedad} · {row.fundo} · {row.formato} · {row.fecha}</p>
    <p className="metric-value">{fmt(row.kghoraPred)} <span className="unit">kg/jornal-hora</span></p>
    {validBand ? <IntervalBar point={row.kghoraPred} lower={lo} upper={hi} format={v => fmt(v)} ariaLabel={`Límites entregados: ${fmt(lo)} a ${fmt(hi)} kg/jornal-hora`} /> : <p>Intervalo no disponible.</p>}
    <FigureNote>Método: {row.uncertaintyMethod ?? "no disponible"}. {row.uncertaintyScope ?? "Cobertura no disponible."} Versión de emisión: {row.modelVersion ?? "no disponible"}. Run: {row.modelRunId ?? "no disponible"}.</FigureNote>
    <label className="mt-3 block text-sm">Horas del escenario por jornal
      <input className="input ml-2 w-24" type="number" min="0.5" max="24" step="0.5" value={hours} disabled={row.horasEfectivas !== null}
        onChange={e => {const v = Number(e.target.value); if (v > 0 && v <= 24) setScenarioHours(v);}} />
    </label>
    <p className="metric-foot">Escenario de {hours} h: {fmt(row.kghoraPred * hours)} kg/jornal{validBand ? `; límites ${fmt(lo * hours)}–${fmt(hi * hours)}` : ''}. No equivale a dotación óptima.</p>
  </section>;
}

const RESULT_COLUMNS: ReadonlyArray<Column<PredRow>> = [
  { key: 'confiabilidad', header: 'Drift de entradas', render: (row) => row.confiabilidad },
  { key: 'variedad', header: 'Variedad', render: (row) => row.variedad },
  { key: 'fecha', header: 'Fecha', render: (row) => row.fecha },
  { key: 'kghora', header: 'KGHORA pred', render: (row) => fmt(row.kghoraPred, 3), numeric: true },
  { key: 'kgjn', header: 'KGJN pred', render: (row) => fmt(row.kgjnPred, 3), numeric: true },
  { key: 'fundo', header: 'Fundo', render: (row) => row.fundo },
  { key: 'formato', header: 'Formato', render: (row) => row.formato },
  { key: 'kgha', header: 'KG/HA', render: (row) => fmtGrouped(row.kgHa, 0), numeric: true },
  { key: 'id', header: 'ID', render: (row) => row.id, numeric: true },
];

export function ResultsSection({ result }: { result: BatchRunResult }) {
  const vm = useMemo(() => buildResultsVM(result.preds, result.records), [result]);
  const histogram = useMemo(() => buildKghoraHistogram(vm.histogram), [vm.histogram]);

  return (
    <div className="mt-4 flex flex-col gap-3">
      <Banner variant="success" message={`${vm.nPreds} pronósticos generados y guardados`} />

      <CardGrid columns={4}>
        <Metric
          label="Pronósticos generados"
          value={String(vm.nPreds)}
          icon="check_circle"
          foot="Ya guardados: aparecen en Historial."
        />
        <Metric
          label="Productividad media"
          value={fmt(vm.avgKghora)}
          unit="kg/jornal-h"
          icon="gauge"
          status="brand"
          foot="Promedio del lote; la distribución completa está abajo."
        />
        <Metric
          label="Dentro de lo conocido"
          value={String(vm.nOk)}
          icon="check"
          status="success"
          foot="Datos parecidos a los del entrenamiento."
        />
        <Metric
          label="A revisar"
          value={String(vm.flagged)}
          icon="alert"
          status={vm.flaggedVariant === 'success' ? 'success' : 'warning'}
          foot="Datos inusuales: el modelo puede estar extrapolando."
        />
      </CardGrid>

      <p className="caption">Bandas disponibles: {vm.rows.filter(r => r.kghoraLo !== null && r.kghoraHi !== null).length}/{vm.nPreds}. Sin reporte de drift: {vm.nPreds - vm.nOk - vm.flagged}. Fallos por variedad: {result.errors.length}.</p>
      <SinglePrediction rows={vm.rows} />

      {vm.alertMsg ? <Banner variant="danger" message={vm.alertMsg} /> : null}
      {vm.warningMsg ? <Banner variant="warning" message={vm.warningMsg} /> : null}

      <div>
        <SectionTitle>Resultados</SectionTitle>
        <DataTable
          rows={vm.rows}
          columns={RESULT_COLUMNS}
          rowKey={(row) => row.id}
          caption="Pronósticos generados"
        />
      </div>

      {vm.histogram.length > 0 ? (
        <Plot figure={histogram} ariaLabel="Distribución de predicciones KGHORA" />
      ) : null}

      {result.batchDrifts.length > 0 ? <BatchDriftSection result={result} /> : null}
      {result.records.length > 0 ? <RecordDriftSection result={result} /> : null}
    </div>
  );
}

function BatchDriftSection({ result }: { result: BatchRunResult }) {
  const [selected, setSelected] = useState(result.batchDrifts[0].variety);
  const current =
    result.batchDrifts.find((entry) => entry.variety === selected) ?? result.batchDrifts[0];

  return (
    <div>
      <SectionTitle>Drift del lote</SectionTitle>
      {result.batchDrifts.length === 1 ? (
        <p className="caption mb-2">
          <strong>Variedad:</strong> <code>{current.variety}</code>
        </p>
      ) : (
        <div className="mb-2 max-w-md">
          <Select
            label="Variedad"
            value={selected}
            options={result.batchDrifts.map(
              (entry) => `${entry.variety} (${entry.drift.nRows} filas · ${DRIFT_BADGE[entry.drift.status]})`,
            )}
            onChange={(label) => setSelected(label.split(' (')[0])}
          />
        </div>
      )}
      <BatchDriftPanel batchDrift={current.drift} defaultOpen />
    </div>
  );
}

function RecordDriftSection({ result }: { result: BatchRunResult }) {
  const [selectedId, setSelectedId] = useState(result.records[0].id);
  const current = result.records.find((record) => record.id === selectedId) ?? result.records[0];

  const labelOf = (id: number): string => {
    const record = result.records.find((item) => item.id === id);
    if (!record) return String(id);
    const badge = record.drift ? DRIFT_BADGE[record.drift.status] : '—';
    return `#${record.id} — ${record.variety} — ${record.fecha} (${badge})`;
  };

  return (
    <div>
      <SectionTitle>Drift por pronóstico</SectionTitle>
      <div className="mb-2 max-w-xl">
        <Select
          label="Registro"
          value={labelOf(current.id)}
          options={result.records.map((record) => labelOf(record.id))}
          onChange={(label) => setSelectedId(Number(label.slice(1).split(' —')[0]))}
        />
      </div>
      <DriftPanel drift={current.drift} defaultOpen />
    </div>
  );
}
