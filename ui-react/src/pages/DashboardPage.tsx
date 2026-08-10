/**
 * Portada ejecutiva.
 *
 * La pregunta que trae un director no es "¿como esta el backend?" sino "¿puedo
 * planificar la cosecha con esto?". La pagina esta ordenada por esa pregunta y
 * cada afirmacion viene con la evidencia que la sostiene:
 *
 *   1. Veredicto — apto / con monitoreo / no apto, con LA cifra y la barra de
 *      bala que muestra contra que umbrales se juzga.
 *   2. Que significa — desvio del plan, kg por jornada, direccion del riesgo.
 *   3. Sobre que evidencia — cosechas comparadas, o la validacion del
 *      entrenamiento cuando todavia no hay cosecha real cargada.
 *   4. Donde esta el riesgo — variedades ordenadas por error.
 *   5. El rigor, subordinado — MAE/R²/MAPE/sesgo en el detalle tecnico.
 */

import { useMemo } from 'react';
import { Link } from 'react-router-dom';

import {
  Banner,
  CardGrid,
  Metric,
  Meter,
  PageHeader,
  RiskList,
  SectionTitle,
  TechnicalDetails,
  Verdict,
  type MetricStatus,
  type VerdictTone,
} from '@/components/layout/primitives';
import { Icon } from '@/components/layout/icons';
import {
  Bullet,
  FigureNote,
  Plot,
  Sparkline,
  buildPredVsRealLine,
  buildResidualBars,
  buildResidualHistogram,
} from '@/components/charts';
import { fmt, fmtPct, fmtSigned } from '@/core/format';
import { useLiveAccuracy } from '@/hooks/useAccuracy';
import { useForecastTotal } from '@/hooks/useForecasts';
import { useHealth } from '@/hooks/useHealth';
import { useVarieties } from '@/hooks/useVarieties';
import { buildAccuracyVM, buildQualityVM, buildSystemVM } from '@/presenters/home';
import {
  JORNADA_HORAS,
  MAPE_APTO,
  MAPE_LIMITE,
  type ReadingStatus,
} from '@/services/business';
import { trendSlope } from '@/services/statistics';

/** El estado de la lectura decide el tono; nunca se elige color a mano. */
const TONE: Record<ReadingStatus, VerdictTone> = {
  ok: 'ok',
  warning: 'warning',
  alert: 'alert',
  unknown: 'neutral',
};

const METRIC_STATUS: Record<ReadingStatus, MetricStatus> = {
  ok: 'success',
  warning: 'warning',
  alert: 'danger',
  unknown: 'muted',
};

/** Escala de la barra de bala del error: los umbrales del veredicto. */
const ERROR_SCALE_MAX = 30;
const ERROR_BANDS = [
  { to: MAPE_APTO, tone: 'good' as const, label: `Apto (<${MAPE_APTO}%)` },
  { to: MAPE_LIMITE, tone: 'warn' as const, label: `Con monitoreo (<${MAPE_LIMITE}%)` },
  { to: ERROR_SCALE_MAX, tone: 'bad' as const, label: `No apto (≥${MAPE_LIMITE}%)` },
];

export function DashboardPage() {
  const { data: health } = useHealth();
  const { data: varieties } = useVarieties();
  const { data: totalForecasts = 0 } = useForecastTotal();
  const { points } = useLiveAccuracy();

  const system = useMemo(() => buildSystemVM(health, varieties), [health, varieties]);
  const accuracy = useMemo(() => buildAccuracyVM(totalForecasts, points), [totalForecasts, points]);
  const quality = useMemo(() => buildQualityVM(system.loaded), [system.loaded]);

  const { reading, trend, risk } = accuracy;
  const measured = reading.status !== 'unknown';

  /* Sin cosecha real todavia, la mejor evidencia disponible es la validacion
     del entrenamiento (out-of-fold). Se muestra como tal, nunca disfrazada de
     precision en produccion. */
  const shownError = measured ? reading.mape : quality.avgMape;
  const shownStatus: ReadingStatus = measured
    ? reading.status
    : quality.hasModels
      ? shownError < MAPE_APTO
        ? 'ok'
        : shownError < MAPE_LIMITE
          ? 'warning'
          : 'alert'
      : 'unknown';
  const evidence = measured
    ? `${reading.n} cosechas reales comparadas contra lo proyectado`
    : quality.hasModels
      ? `validación cruzada del entrenamiento · ${quality.nLoaded} modelo(s)`
      : 'sin evidencia todavía';

  const errFigure = useMemo(
    () => (trend ? buildResidualHistogram(trend.err) : null),
    [trend],
  );
  const lineFigure = useMemo(
    () => (trend ? buildPredVsRealLine(trend.fechas, trend.pred, trend.real) : null),
    [trend],
  );
  const barsFigure = useMemo(
    () => (trend ? buildResidualBars(trend.fechas, trend.err) : null),
    [trend],
  );
  const slope = trend ? trendSlope(trend.err.map(Math.abs)) : 0;

  return (
    <>
      <PageHeader
        title="Pronóstico de cosecha"
        subtitle="Productividad esperada por jornal-hora (KG/JR_H), qué tan confiable es y sobre qué evidencia."
      />

      {!system.online ? (
        <div className="mb-4">
          <Banner
            variant="danger"
            message="**Backend desconectado.** Los indicadores de esta pantalla pueden estar incompletos o desactualizados."
          />
        </div>
      ) : null}

      <Verdict
        tone={TONE[shownStatus]}
        question="¿Podemos planificar la dotación con el pronóstico?"
        badge={measured ? reading.verdict : quality.hasModels ? 'Validado, sin verificar en producción' : 'Sin evidencia'}
        headline={
          measured
            ? reading.headline
            : quality.hasModels
              ? `El modelo se equivoca ${fmtPct(shownError)} en validación: sirve para planificar, falta confirmarlo contra cosecha real.`
              : 'Todavía no hay modelos entrenados con los que pronosticar.'
        }
        sub={measured ? reading.detail : 'La validación cruzada mide qué tan bien aprendió el modelo; sólo la cosecha real mide si acierta en producción.'}
        figure={
          quality.hasModels || measured
            ? {
                label: measured ? 'Desvío del plan' : 'Error de validación',
                value: fmtPct(shownError),
                foot: evidence,
              }
            : undefined
        }
      >
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
          <div>
            <Bullet
              value={Math.min(shownError, ERROR_SCALE_MAX)}
              max={ERROR_SCALE_MAX}
              bands={ERROR_BANDS}
              target={MAPE_LIMITE}
              targetLabel={`Límite de aptitud: ${MAPE_LIMITE}%`}
              ticks={[0, MAPE_APTO, MAPE_LIMITE, ERROR_SCALE_MAX]}
              formatTick={(v) => `${v}%`}
              ariaLabel={`Error de ${fmtPct(shownError)} sobre una escala donde por debajo de ${MAPE_APTO}% es apto, hasta ${MAPE_LIMITE}% apto con monitoreo y por encima no apto`}
              valueLabel={`Barra = error medido · marca índigo = límite de aptitud (${MAPE_LIMITE}%)`}
            />
          </div>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
            <span className="text-[var(--color-ink-secondary)]">
              <strong className="font-semibold">{accuracy.totalForecasts}</strong>{' '}
              {accuracy.totalForecasts === 1 ? 'pronóstico guardado' : 'pronósticos guardados'}
            </span>
            <Link className="btn ghost" to="/seguimiento">
              <Icon name="monitoring" size={16} />
              Ver precisión
            </Link>
          </div>
        </div>
      </Verdict>

      <SectionTitle
        aside={
          measured
            ? `Medido sobre ${reading.n} cosechas reales`
            : 'Métricas de la validación cruzada del entrenamiento'
        }
      >
        {measured ? 'Qué significa ese error' : 'Qué dice la validación del modelo'}
      </SectionTitle>
      {measured ? (
        <CardGrid columns={4}>
          <Metric
            label="Desvío del plan"
            value={fmtPct(reading.mape)}
            status={METRIC_STATUS[reading.status]}
            icon="target"
            foot="Cuánto se corre la dotación planificada respecto de la necesaria."
          />
          <Metric
            label="Desvío típico"
            value={fmt(reading.mae)}
            unit="kg/jornal-h"
            icon="gauge"
            foot={
              <>
                <strong>{fmt(reading.kgPorJornal)} kg</strong> por jornada de {JORNADA_HORAS} h
              </>
            }
          />
          <Metric
            label="Dirección del error"
            value={
              reading.direction === 'equilibrado'
                ? 'Equilibrado'
                : reading.direction === 'sobreestima'
                  ? 'Optimista'
                  : 'Conservador'
            }
            status={reading.direction === 'sobreestima' ? 'warning' : 'neutral'}
            icon={reading.direction === 'sobreestima' ? 'trend_up' : 'trend_down'}
            foot={reading.directionNote}
          />
          <Metric
            label="Confianza de la medición"
            value={capitalize(reading.confidence)}
            status={
              reading.confidence === 'alta'
                ? 'success'
                : reading.confidence === 'media'
                  ? 'warning'
                  : 'muted'
            }
            icon="check_circle"
            foot={reading.confidenceNote}
          />
        </CardGrid>
      ) : (
        /* Sin cosecha real, las tarjetas muestran la evidencia que SI existe:
           las metricas out-of-fold del entrenamiento. Nunca un guion vacio. */
        <CardGrid columns={4}>
          <Metric
            label="Error de validación"
            value={quality.hasModels ? fmtPct(quality.avgMape) : '—'}
            status={quality.hasModels ? METRIC_STATUS[shownStatus] : 'muted'}
            icon="target"
            foot="Desvío porcentual medio sobre cosechas que el modelo no vio al entrenar."
          />
          <Metric
            label="Error absoluto"
            value={quality.hasModels ? fmt(quality.avgMae) : '—'}
            unit="kg/jornal-h"
            icon="gauge"
            foot={
              quality.hasModels ? (
                <>
                  <strong>{fmt(quality.avgMae * JORNADA_HORAS)} kg</strong> por jornada de{' '}
                  {JORNADA_HORAS} h
                </>
              ) : (
                'Sin modelos entrenados'
              )
            }
          />
          <Metric
            label="Variación explicada"
            value={quality.hasModels ? fmtPct(quality.avgR2 * 100, 0) : '—'}
            status={quality.hasModels && quality.avgR2 >= 0.7 ? 'success' : 'warning'}
            icon="monitoring"
            foot="Qué parte de la diferencia de productividad entre cosechas capta el modelo."
          />
          <Metric
            label="Verificación en producción"
            value="Pendiente"
            status="muted"
            icon="clock"
            foot="Se activa en cuanto haya cosecha real cargada para comparar."
          />
        </CardGrid>
      )}

      {measured && trend ? (
        <>
          <SectionTitle
            aside={`${trend.variety} · ${trend.n} cosechas · tendencia del error ${slope <= 0 ? 'a la baja' : 'al alza'}`}
          >
            Evidencia
          </SectionTitle>

          <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
            <div className="card card-pad">
              <div className="metric-label">Error absoluto por cosecha</div>
              <div className="mt-2">
                <Sparkline
                  values={trend.err.map(Math.abs)}
                  baseline={reading.mae}
                  tone={slope <= 0 ? 'good' : 'warn'}
                  ariaLabel={`Serie de ${trend.n} errores absolutos; la línea de referencia es el error medio ${fmt(reading.mae)}`}
                />
              </div>
              <FigureNote>
                La línea gris es el error medio ({fmt(reading.mae)} kg/jornal-h). La pendiente de los
                últimos {trend.n} puntos es <strong>{fmtSigned(slope, 3)}</strong> por cosecha:{' '}
                {slope <= 0 ? 'el error viene bajando' : 'el error viene subiendo'}.
              </FigureNote>
            </div>
            {errFigure ? (
              <div className="card card-pad">
                <Plot figure={errFigure} ariaLabel="Distribución del error" className="" />
                <FigureNote>
                  Si la masa está centrada en cero el modelo no tiene sesgo; la línea roja marca el
                  sesgo medio observado.
                </FigureNote>
              </div>
            ) : null}
          </div>

          <div className="mt-3 grid grid-cols-1 gap-3 xl:grid-cols-2">
            {lineFigure ? <Plot figure={lineFigure} ariaLabel="Proyectado contra real" /> : null}
            {barsFigure ? <Plot figure={barsFigure} ariaLabel="Error por cosecha" /> : null}
          </div>

          {risk.length > 1 ? (
            <>
              <SectionTitle aside="Error porcentual medio por variedad">
                Dónde está el riesgo
              </SectionTitle>
              <RiskList
                items={risk.map((item) => ({
                  name: item.name,
                  ratio: Math.min(1, item.mape / ERROR_SCALE_MAX),
                  value: `${fmtPct(item.mape)} · ${item.n} cosechas`,
                  status: item.status,
                }))}
              />
            </>
          ) : null}
        </>
      ) : (
        <>
          <SectionTitle aside="Lo que sostiene el pronóstico hoy">Evidencia disponible</SectionTitle>
          <div className="card card-pad grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div>
              <p className="verdict-headline">
                El modelo está validado, pero todavía nadie lo verificó contra la cosecha que
                efectivamente ocurrió.
              </p>
              <p className="verdict-sub">
                La validación cruzada out-of-fold entrena y evalúa en particiones distintas, así que
                la cifra de arriba no es «error sobre los datos que ya vio». Aun así, medir contra la
                cosecha real es lo único que confirma el comportamiento en producción.
              </p>
              <div className="mt-3">
                <Link className="btn primary" to="/seguimiento">
                  <Icon name="upload" size={16} />
                  Cargar cosecha real y activar la medición
                </Link>
              </div>
            </div>
            {quality.hasModels ? (
              <div>
                <div className="metric-label mb-2">Variación explicada (R²)</div>
                <Bullet
                  value={Math.max(0, quality.avgR2) * 100}
                  max={100}
                  bands={[
                    { to: 50, tone: 'bad', label: 'Débil' },
                    { to: 70, tone: 'warn', label: 'Aceptable' },
                    { to: 100, tone: 'good', label: 'Fuerte' },
                  ]}
                  target={70}
                  targetLabel="Referencia 70%"
                  ticks={[0, 50, 70, 100]}
                  formatTick={(v) => `${v}%`}
                  ariaLabel={`R² medio de ${fmtPct(quality.avgR2 * 100, 0)} sobre una escala de 0 a 100%`}
                />
                <FigureNote>
                  Sobre {quality.nLoaded} modelo(s). Un R² de {fmtPct(quality.avgR2 * 100, 0)}{' '}
                  significa que el modelo captura esa parte de la diferencia de productividad entre
                  cosechas; el resto es variabilidad que sus variables no explican.
                </FigureNote>
              </div>
            ) : null}
          </div>
        </>
      )}

      <SectionTitle
        aside={
          <Link className="text-[var(--color-brand-ink)]" to="/modelos">
            Ver detalle de modelos
          </Link>
        }
      >
        Cobertura de modelos
      </SectionTitle>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <div className="card card-pad lg:col-span-2">
          <div className="flex items-baseline justify-between gap-4">
            <div>
              <div className="metric-label">Variedades con modelo entrenado</div>
              <div className="metric-value mt-1">
                {system.withModel}
                <span className="unit">de {system.total}</span>
              </div>
            </div>
            <span className="text-lg font-semibold text-[var(--color-brand-ink)]">
              {fmtPct(system.coveragePct, 0)}
            </span>
          </div>
          <div className="mt-3">
            <Meter value={system.coveragePct} status={system.coveragePct < 60 ? 'warning' : 'brand'} />
          </div>
          <p className="metric-foot mt-2">
            Las variedades sin modelo no se pueden pronosticar: se entrenan con el trainer y los
            modelos se cargan bajo demanda al predecir.
          </p>
        </div>
        <Metric
          label="Error medio de los modelos"
          value={quality.hasModels ? fmtPct(quality.avgMape) : '—'}
          icon="model_training"
          status={quality.hasModels ? 'brand' : 'muted'}
          foot={
            quality.worst ? (
              <>
                El más flojo es <strong>{quality.worst.name}</strong> ({fmtPct(quality.worst.mape)});
                el mejor, <strong>{quality.best?.name}</strong> ({fmtPct(quality.best?.mape ?? 0)}).
              </>
            ) : (
              'Sin modelos cargados todavía.'
            )
          }
        />
      </div>

      <div className="mt-4">
        <TechnicalDetails
          title="Detalle técnico (cómo se calcula todo lo anterior)"
          items={[
            {
              term: 'MAPE',
              value: measured ? fmtPct(reading.mape) : fmtPct(quality.avgMape),
              hint: measured ? 'producción' : 'out-of-fold',
            },
            { term: 'MAE', value: measured ? fmt(reading.mae) : fmt(quality.avgMae), hint: 'kg/jornal-hora' },
            { term: 'Sesgo', value: measured ? fmtSigned(reading.bias) : '—', hint: 'proyectado − real' },
            { term: 'Pares', value: String(reading.n), hint: 'proyectado ↔ real' },
            {
              term: 'R² medio',
              value: quality.hasModels ? fmt(quality.avgR2, 3) : '—',
              hint: 'out-of-fold',
            },
            { term: 'Modelos', value: `${system.withModel}/${system.total}`, hint: 'con modelo / total' },
          ]}
        >
          <p className="caption mt-3">
            <strong>Out-of-fold</strong> significa que cada predicción de la validación se hizo con
            un modelo que no vio esa cosecha al entrenar: es una estimación honesta de generalización,
            no el error sobre datos ya vistos. El <strong>umbral de aptitud</strong> (10% / 20%) es el
            mismo que usa el reporte de entrenamiento, para que las tres superficies —trainer, reporte
            y esta pantalla— den el mismo veredicto.
          </p>
        </TechnicalDetails>
      </div>
    </>
  );
}

const capitalize = (value: string) => value.charAt(0).toUpperCase() + value.slice(1);
