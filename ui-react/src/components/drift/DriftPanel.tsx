/**
 * Confiabilidad de una prediccion (drift).
 *
 * Traduce una pregunta tecnica —"¿los inputs se parecen a los del
 * entrenamiento?"— a una de negocio: **¿me puedo fiar de ESTE numero?**. El
 * score va en una barra con sus tres tramos, no en un medidor de aguja, y el
 * detalle por variable queda en la tabla de abajo.
 */

import { FigureNote, Plot, buildBaselineBox } from '@/components/charts';
import { Badge, Banner, Meter } from '@/components/layout/primitives';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { Expander } from '@/components/ui/Expander';
import {
  DRIFT_STATUS_HEADER,
  DRIFT_STATUS_LABEL,
  DRIFT_STATUS_MEANING,
  type DriftStatus,
} from '@/core/constants';
import { fmt, fmtGrouped, fmtPct, fmtSigned } from '@/core/format';
import { driftDisplayValue, type DriftPerFeature, type DriftReport } from '@/schemas/models';

const Z_OK = 1.0;

/** Estado → tono del `Badge` (el color nunca va solo: siempre con etiqueta). */
const DRIFT_TONE: Record<DriftStatus, 'success' | 'warning' | 'danger'> = {
  ok: 'success',
  warning: 'warning',
  alert: 'danger',
};

const FEATURE_COLUMNS: ReadonlyArray<Column<DriftPerFeature>> = [
  { key: 'feature', header: 'Variable', render: (f) => f.feature, width: '22%' },
  { key: 'value', header: 'Valor enviado', render: driftDisplayValue, numeric: true },
  { key: 'range', header: 'Rango usual', render: formatBaselineRange },
  {
    key: 'z',
    header: 'Desvíos',
    render: (f) => (f.zScore === null ? '—' : `${fmtSigned(f.zScore)}σ`),
    numeric: true,
  },
  {
    key: 'freq',
    header: 'Frec. histórica',
    render: (f) => (f.baselineFreq === null ? '—' : fmtPct(f.baselineFreq * 100)),
    numeric: true,
  },
  { key: 'status', header: 'Estado', render: featureStatusLabel },
];

function featureStatusLabel(feature: DriftPerFeature): string {
  return feature.valueStr === 'no enviado' ? 'No enviado' : DRIFT_STATUS_LABEL[feature.status];
}

function formatBaselineRange(feature: DriftPerFeature): string {
  if (feature.baselineP05 !== null && feature.baselineP95 !== null) {
    return `${fmtGrouped(feature.baselineP05, 1)} a ${fmtGrouped(feature.baselineP95, 1)}`;
  }
  if (feature.baselineFreq !== null) return `${fmtPct(feature.baselineFreq * 100)} del baseline`;
  return '—';
}

function alertReason(feature: DriftPerFeature): string {
  if (feature.isUnseenCategory) return 'categoría nunca vista en el entrenamiento';
  if (feature.zScore !== null && Math.abs(feature.zScore) >= Z_OK) {
    return `${fmtSigned(feature.zScore)}σ respecto del rango habitual`;
  }
  if (feature.baselineFreq !== null && feature.baselineFreq < 0.01) {
    return `sólo ${fmtPct(feature.baselineFreq * 100)} del histórico`;
  }
  return 'fuera del rango habitual';
}

function formatWindowMeta(drift: DriftReport): string {
  const { nSamples, start, end } = drift.trainingWindow;
  if (nSamples && start && end) {
    return `Comparado contra ${nSamples.toLocaleString('en-US')} cosechas (${start} a ${end})`;
  }
  if (nSamples) return `Comparado contra ${nSamples.toLocaleString('en-US')} cosechas históricas`;
  return '';
}

/** Cabecera compartida por el drift de una fila y el de un lote. */
export function DriftSummary({
  status,
  score,
  scoreMax = 1,
  scoreLabel,
  verdict,
  meta,
}: {
  status: DriftStatus;
  score: number;
  scoreMax?: number;
  scoreLabel: string;
  verdict: string;
  meta?: string;
}) {
  return (
    <div className="card card-pad">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="metric-label">{DRIFT_STATUS_HEADER[status]}</div>
          <p className="mt-1 text-sm leading-relaxed text-[var(--color-ink-secondary)]">
            {verdict || DRIFT_STATUS_MEANING[status]}
          </p>
        </div>
        <Badge tone={DRIFT_TONE[status]} icon={status === 'ok' ? 'check' : 'alert'}>
          {DRIFT_STATUS_LABEL[status]}
        </Badge>
      </div>

      <div className="mt-3">
        <Meter
          value={score}
          max={scoreMax}
          status={status === 'ok' ? 'brand' : status === 'warning' ? 'warning' : 'danger'}
        />
        <div className="mt-1 flex justify-between">
          <span className="caption">{scoreLabel}</span>
          <span className="caption font-semibold">
            {fmt(score, 3)} <span className="font-normal">de {fmt(scoreMax, 0)}</span>
          </span>
        </div>
      </div>

      {meta ? <p className="caption mt-2">{meta}</p> : null}
    </div>
  );
}

/**
 * Caja y bigotes de cada variable enviada contra su historico. Es la figura
 * que responde "¿por que este pronostico es (o no es) confiable?" sin pedirle
 * a nadie que interprete un z-score.
 */
function BaselineComparison({ features }: { features: readonly DriftPerFeature[] }) {
  const figure = buildBaselineBox(features);
  if (!figure) return null;

  return (
    <div className="mt-3 card card-pad">
      <Plot figure={figure} ariaLabel="Distribución histórica de cada variable con el valor enviado" className="" />
      <FigureNote>
        La caja cubre el rango intercuartílico del histórico de entrenamiento y los bigotes van del
        percentil 5 al 95; el rombo es el valor enviado. Todo está en{' '}
        <strong>desvíos respecto de la mediana medidos en IQR</strong>, para poder comparar
        variables de escalas distintas en un mismo eje. La caja se dibuja simétrica porque el
        backend expone el IQR, no los cuartiles por separado.
      </FigureNote>
    </div>
  );
}

export function DriftPanel({
  drift,
  title = 'Confiabilidad de la predicción',
  defaultOpen = false,
}: {
  drift: DriftReport | null;
  title?: string;
  defaultOpen?: boolean;
}) {
  if (!drift) {
    return (
      <p className="caption">
        Esta variedad no tiene reporte de confiabilidad: su modelo se entrenó antes de que existiera
        la detección de drift.
      </p>
    );
  }

  const alerts = drift.perFeature.filter((feature) => feature.status === 'alert');

  return (
    <Expander
      defaultOpen={defaultOpen}
      title={`${title} · ${DRIFT_STATUS_LABEL[drift.status]}`}
    >
      <DriftSummary
        status={drift.status}
        score={drift.score}
        scoreLabel="Distancia respecto de los datos de entrenamiento (0 = idénticos)"
        verdict={drift.verdict}
        meta={formatWindowMeta(drift)}
      />

      <BaselineComparison features={drift.perFeature} />

      <div className="mt-3">
        {drift.perFeature.length === 0 ? (
          <p className="caption">Sin variables evaluables para drift en este registro.</p>
        ) : (
          <DataTable
            rows={drift.perFeature}
            columns={FEATURE_COLUMNS}
            rowKey={(feature) => feature.feature}
            caption="Drift por variable"
          />
        )}
      </div>

      {alerts.length > 0 ? (
        <div className="mt-3">
          <Banner variant="warning">
            <p className="font-semibold">Variables fuera de rango:</p>
            <ul className="mt-1 list-disc pl-5">
              {alerts.map((feature) => (
                <li key={feature.feature}>
                  <strong>{feature.feature}</strong> = {feature.valueStr ?? feature.value}:{' '}
                  {alertReason(feature)}
                </li>
              ))}
            </ul>
          </Banner>
        </div>
      ) : null}
    </Expander>
  );
}
