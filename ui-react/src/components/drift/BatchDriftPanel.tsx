/**
 * Panel de drift agregado para lotes (PSI, K-S, Chi²) — port de
 * `render_batch_drift_panel`. Si el lote es chico (<30 filas) o la variedad no
 * tiene baseline, el backend no lo calcula y se muestra un caption neutro.
 */

import { Banner } from '@/components/layout/primitives';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { Expander } from '@/components/ui/Expander';
import { DRIFT_STATUS_LABEL } from '@/core/constants';
import { fmt, fmtPct } from '@/core/format';
import { DriftSummary } from './DriftPanel';
import type { BatchDriftReport, BatchFeatureDrift } from '@/schemas/models';

const PSI_SEVERE = 0.25;
const PVALUE_SIGNIFICANT = 0.05;

const FEATURE_COLUMNS: ReadonlyArray<Column<BatchFeatureDrift>> = [
  { key: 'feature', header: 'Variable', render: (f) => f.feature, width: '22%' },
  { key: 'kind', header: 'Tipo', render: (f) => (f.kind === 'numeric' ? 'Numérica' : 'Categórica') },
  {
    key: 'psi',
    header: 'PSI',
    render: (f) => fmt(f.psi, 3),
    numeric: true,
    help: '<0.10 estable | 0.10–0.25 leve | ≥0.25 severo',
  },
  {
    key: 'ks',
    header: 'K-S p-value',
    render: (f) => fmt(f.ksPvalue, 4),
    numeric: true,
    help: 'Kolmogorov-Smirnov: p<0.05 indica drift significativo',
  },
  {
    key: 'chi2',
    header: 'Chi² p-value',
    render: (f) => fmt(f.chi2Pvalue, 4),
    numeric: true,
    help: 'Chi-cuadrado goodness-of-fit: p<0.05 indica drift',
  },
  { key: 'method', header: 'Tests', render: (f) => f.method.toUpperCase() },
  { key: 'status', header: 'Estado', render: (f) => DRIFT_STATUS_LABEL[f.status] },
];

function alertReasons(feature: BatchFeatureDrift): string {
  const reasons: string[] = [];
  if (feature.psi >= PSI_SEVERE) reasons.push(`PSI=${fmt(feature.psi)}`);
  if (feature.ksPvalue !== null && feature.ksPvalue < PVALUE_SIGNIFICANT) {
    reasons.push(`K-S p=${fmt(feature.ksPvalue, 4)}`);
  }
  if (feature.chi2Pvalue !== null && feature.chi2Pvalue < PVALUE_SIGNIFICANT) {
    reasons.push(`Chi² p=${fmt(feature.chi2Pvalue, 4)}`);
  }
  if (feature.unseenCategories > 0) {
    reasons.push(`${feature.unseenCategories} categoría(s) no vista(s)`);
  }
  return reasons.join(', ');
}

export function BatchDriftPanel({
  batchDrift,
  title = 'Drift estadístico del lote',
  defaultOpen = true,
}: {
  batchDrift: BatchDriftReport | null;
  title?: string;
  defaultOpen?: boolean;
}) {
  if (!batchDrift) {
    return (
      <p className="caption">
        Drift del lote no calculado: el lote es muy chico (&lt;30 filas) o la variedad no tiene
        baseline con el que comparar.
      </p>
    );
  }

  const { rowStatusCounts: counts, trainingWindow } = batchDrift;
  const totalRows = counts.ok + counts.warning + counts.alert;
  const alerts = batchDrift.perFeature.filter((feature) => feature.status === 'alert');

  const metaParts = [`Lote de ${batchDrift.nRows.toLocaleString('en-US')} filas`];
  if (trainingWindow.nSamples && trainingWindow.start && trainingWindow.end) {
    metaParts.push(
      `comparado contra ${trainingWindow.nSamples.toLocaleString('en-US')} cosechas (${trainingWindow.start} a ${trainingWindow.end})`,
    );
  }

  return (
    <Expander
      defaultOpen={defaultOpen}
      title={`${title} · ${DRIFT_STATUS_LABEL[batchDrift.status]}`}
    >
      <DriftSummary
        status={batchDrift.status}
        score={batchDrift.score}
        scoreLabel="PSI promedio del lote (0 = mismas distribuciones que el entrenamiento)"
        verdict={batchDrift.verdict}
        meta={metaParts.join(' · ')}
      />

      <div className="mt-3">
        {batchDrift.perFeature.length === 0 ? (
          <p className="caption">No hay features evaluables en el lote.</p>
        ) : (
          <DataTable
            rows={batchDrift.perFeature}
            columns={FEATURE_COLUMNS}
            rowKey={(feature) => feature.feature}
            caption="Drift estadístico por feature"
          />
        )}
      </div>

      {alerts.length > 0 ? (
        <div className="mt-3">
          <Banner variant="warning">
            <p className="font-semibold">Variables con drift severo:</p>
            <ul className="mt-1 list-disc pl-5">
              {alerts.map((feature) => (
                <li key={feature.feature}>
                  <strong>{feature.feature}</strong>: {alertReasons(feature)}
                </li>
              ))}
            </ul>
          </Banner>
        </div>
      ) : null}

      {totalRows > 0 ? (
        <div className="mt-3">
          <p className="caption mb-2">
            <strong>Cuántas filas del lote caen en cada estado:</strong>
          </p>
          <div className="grid grid-cols-3 gap-3">
            <RowStatusTile label="Confiables" count={counts.ok} total={totalRows} />
            <RowStatusTile label="Atención" count={counts.warning} total={totalRows} />
            <RowStatusTile label="Fuera de rango" count={counts.alert} total={totalRows} />
          </div>
        </div>
      ) : null}

      <div className="mt-3">
        <MethodLegend />
      </div>
    </Expander>
  );
}

const RowStatusTile = ({ label, count, total }: { label: string; count: number; total: number }) => (
  <div className="metric">
    <div className="metric-label">{label}</div>
    <div className="metric-value">{count}</div>
    <div className="metric-foot">{fmtPct((count / total) * 100, 0)} del lote</div>
  </div>
);

const MethodLegend = () => (
  <Expander title="Cómo leer estos números">
    <div className="flex flex-col gap-3 text-sm leading-relaxed">
      <p>
        <strong>PSI (Population Stability Index)</strong> — regla de oro de la industria:
      </p>
      <ul className="list-disc pl-5">
        <li>
          <code>&lt; 0.10</code> → estable, sin cambios
        </li>
        <li>
          <code>0.10 – 0.25</code> → cambio leve, monitorear
        </li>
        <li>
          <code>≥ 0.25</code> → drift severo, considerar reentrenar
        </li>
      </ul>
      <p>
        <strong>K-S (Kolmogorov-Smirnov)</strong> — compara distribuciones numéricas continuas.{' '}
        <code>p-value &lt; 0.05</code> indica que las distribuciones son significativamente
        distintas. Solo se calcula sobre variables con muestras crudas del baseline (KG/HA).
      </p>
      <p>
        <strong>Chi² (chi-cuadrado goodness-of-fit)</strong> — compara frecuencias de categorías.{' '}
        <code>p-value &lt; 0.05</code> indica que la distribución de FORMATO/FUNDO del lote difiere
        significativamente del histórico.
      </p>
      <p>
        <strong>Combinación</strong>: el estado final por variable usa PSI como métrica principal y
        eleva el estado a &laquo;atención&raquo; si K-S o Chi² detectan drift significativo que PSI
        no capturó.
      </p>
    </div>
  </Expander>
);
