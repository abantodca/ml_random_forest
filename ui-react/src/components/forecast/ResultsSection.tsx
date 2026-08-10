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
import { useVarieties } from '@/hooks/useVarieties';
import { buildResultsVM, type BatchRunResult, type PredRow } from '@/presenters/forecast';
import { JORNADA_HORAS } from '@/services/business';
import { predictionInterval } from '@/services/statistics';

/**
 * Cuando el lote es UNA fila, el pronostico se lee como decision individual:
 * el numero puntual solo no alcanza para dotar gente, hace falta el rango
 * probable. La banda sale del error de validacion del modelo de esa variedad.
 */
function SinglePrediction({ rows }: { rows: readonly PredRow[] }) {
  const { data: varieties } = useVarieties();
  if (rows.length !== 1) return null;

  const row = rows[0];
  const variety = varieties.find((item) => item.name === row.variedad);
  if (!variety || !Number.isFinite(variety.mae) || variety.mae <= 0) return null;

  const interval = predictionInterval(row.kghoraPred, variety.mae, 0.8);

  return (
    <div className="card card-pad">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="metric-label">Rango probable de productividad</div>
        <span className="caption">
          {row.variedad} · {row.fundo} · {row.fecha}
        </span>
      </div>

      <div className="mt-1 flex flex-wrap items-baseline gap-x-3">
        <span className="hero-figure text-[var(--color-brand-ink)]">{fmt(row.kghoraPred, 2)}</span>
        <span className="text-sm text-[var(--color-ink-muted)]">kg por jornal-hora</span>
      </div>

      <div className="mt-3">
        <IntervalBar
          point={interval.point}
          lower={interval.lower}
          upper={interval.upper}
          format={(value) => fmt(value, 2)}
          ariaLabel={`Pronóstico ${fmt(row.kghoraPred, 2)} kg por jornal-hora, con rango probable de ${fmt(interval.lower, 2)} a ${fmt(interval.upper, 2)}`}
        />
      </div>

      <p className="metric-foot mt-2">
        En una jornada de {JORNADA_HORAS} h eso son{' '}
        <strong>{fmt(interval.lower * JORNADA_HORAS, 0)} a {fmt(interval.upper * JORNADA_HORAS, 0)} kg</strong>{' '}
        por jornal, con centro en {fmt(row.kghoraPred * JORNADA_HORAS, 0)} kg.
      </p>
      <FigureNote>{interval.assumption} No es una garantía: es la dispersión histórica del error del modelo proyectada sobre este pronóstico.</FigureNote>
    </div>
  );
}

const RESULT_COLUMNS: ReadonlyArray<Column<PredRow>> = [
  { key: 'confiabilidad', header: 'Confiabilidad', render: (row) => row.confiabilidad },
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
      <SectionTitle>Confiabilidad del lote</SectionTitle>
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
      <SectionTitle>Confiabilidad por pronóstico</SectionTitle>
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
