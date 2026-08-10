/**
 * Estado de modelos.
 *
 * Dos lecturas en la misma pagina, en este orden:
 *   - **Gerencia**: cuantas variedades puedo pronosticar y que tan bien
 *     aprendio el modelo de cada una, dicho en kg y en porcentaje.
 *   - **MLOps**: metricas out-of-fold, brecha train/test e hiperparametros del
 *     campeon, subordinadas al detalle tecnico.
 *
 * La cobertura se muestra con una barra y no con un medidor de aguja: un ratio
 * contra un limite no necesita media pantalla para decir "1 de 1".
 */

import { useMemo, useState } from 'react';

import {
  Badge,
  Banner,
  CardGrid,
  EmptyState,
  Metric,
  Meter,
  PageHeader,
  SectionTitle,
  TechnicalDetails,
  type MetricStatus,
} from '@/components/layout/primitives';
import { Bullet, Dumbbell, FigureNote, Plot, buildMetricsHeatmap } from '@/components/charts';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { Select, Spinner } from '@/components/ui/controls';
import type { Variant } from '@/core/constants';
import { fmt, fmtPct, fmtPctSigned } from '@/core/format';
import { useVarieties } from '@/hooks/useVarieties';
import { buildCoverageVM, buildDetailVM, type ParamRow } from '@/presenters/models';
import { JORNADA_HORAS, MAPE_APTO, MAPE_LIMITE, readQuality } from '@/services/business';

const PARAM_COLUMNS: ReadonlyArray<Column<ParamRow>> = [
  { key: 'hp', header: 'Hiperparámetro', render: (row) => row.hiperparametro },
  { key: 'valor', header: 'Valor', render: (row) => row.valor },
];

/** Las variantes del presenter son de la paleta vieja; aca se reducen a estado. */
const toStatus = (variant: Variant): MetricStatus =>
  variant === 'success' || variant === 'warning' || variant === 'danger' ? variant : 'brand';

export function ModelsPage() {
  const { data: varieties, isPending } = useVarieties();
  const [selectedName, setSelectedName] = useState<string | null>(null);

  const coverage = useMemo(() => buildCoverageVM(varieties), [varieties]);
  const withModel = useMemo(() => varieties.filter((v) => v.modelLoaded), [varieties]);
  const sortedNames = useMemo(
    () => withModel.map((v) => v.name).sort((a, b) => a.localeCompare(b)),
    [withModel],
  );

  const selected = withModel.find((v) => v.name === selectedName) ?? withModel[0];
  const detail = useMemo(() => (selected ? buildDetailVM(selected) : null), [selected]);
  const quality = useMemo(
    () => (selected ? readQuality({ r2: selected.r2, mape: selected.mape, mae: selected.mae }) : null),
    [selected],
  );

  const heatmapFigure = useMemo(
    () =>
      buildMetricsHeatmap({
        names: withModel.map((v) => v.name),
        maeVals: withModel.map((v) => v.mae),
        r2Vals: withModel.map((v) => v.r2),
        mapeVals: withModel.map((v) => v.mape),
      }),
    [withModel],
  );

  if (isPending && varieties.length === 0) {
    return (
      <>
        <Header />
        <Spinner text="Cargando modelos…" />
      </>
    );
  }

  if (varieties.length === 0) {
    return (
      <>
        <Header />
        <Banner variant="warning" message="No se pudo obtener información de variedades." />
      </>
    );
  }

  return (
    <>
      <Header />

      <SectionTitle>Cobertura</SectionTitle>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <div className="card card-pad lg:col-span-2">
          <div className="flex items-baseline justify-between gap-4">
            <div className="metric-label">Variedades que se pueden pronosticar</div>
            <span className="text-sm font-semibold text-[var(--color-brand-ink)]">
              {fmtPct(coverage.coveragePct, 0)}
            </span>
          </div>
          <div className="metric-value mt-1">
            {coverage.nWithModel}
            <span className="unit">de {coverage.total}</span>
          </div>
          <div className="mt-3">
            <Meter
              value={coverage.coveragePct}
              status={coverage.coveragePct >= 80 ? 'brand' : coverage.coveragePct >= 50 ? 'warning' : 'danger'}
            />
          </div>
          <p className="metric-foot mt-2">
            {coverage.pending === 0
              ? 'Todas las variedades del catálogo tienen modelo entrenado en el registry.'
              : `${coverage.pending} variedad(es) sin modelo: no se pueden pronosticar hasta entrenarlas con el trainer.`}
          </p>
        </div>
        <Metric
          label="Pendientes de entrenar"
          value={String(coverage.pending)}
          icon="clock"
          status={coverage.pending ? 'warning' : 'success'}
          foot="Los modelos se cargan bajo demanda al predecir; entrenar es una corrida del trainer."
        />
      </div>

      {withModel.length === 0 ? (
        <div className="mt-4">
          <EmptyState
            icon="model_training"
            title="Aún no hay modelos entrenados"
            help="Entrená al menos una variedad con el trainer para ver calidad, salud e hiperparámetros."
          />
        </div>
      ) : null}

      {withModel.length >= 2 ? (
        <>
          <SectionTitle aside="Color = posición relativa dentro de cada métrica">
            Comparativo entre variedades
          </SectionTitle>
          <div className="card card-pad">
            <Plot figure={heatmapFigure} ariaLabel="Comparativo de métricas por variedad" className="" />
            <p className="caption mt-2">
              Cada fila se normaliza contra sí misma: el color ordena dentro de la métrica y el
              número escrito en la celda es el valor real. Error medio en kg/jornal-hora; R² es la
              variación explicada; Error % es el desvío porcentual.
            </p>
          </div>
        </>
      ) : null}

      {detail && selected && quality ? (
        <>
          <SectionTitle
            aside={
              <Badge
                tone={quality.status === 'ok' ? 'success' : quality.status === 'warning' ? 'warning' : 'danger'}
                icon={quality.status === 'ok' ? 'check' : 'alert'}
              >
                {quality.verdict}
              </Badge>
            }
          >
            Detalle por variedad
          </SectionTitle>

          <div className="max-w-xs">
            <Select
              label="Variedad"
              value={selected.name}
              options={sortedNames}
              onChange={setSelectedName}
            />
          </div>

          <div className="mt-3 card card-pad">
            <p className="verdict-headline">{quality.errorNote}</p>
            <p className="verdict-sub">
              {quality.explained} Modelo <strong>{selected.modelType.toUpperCase()}</strong>, versión{' '}
              <strong>v{selected.version ?? '—'}</strong> del registry.
            </p>

            <div className="mt-4 grid grid-cols-1 gap-5 lg:grid-cols-2">
              <div>
                <div className="metric-label mb-2">Error porcentual contra los umbrales</div>
                <Bullet
                  value={Math.min(selected.mape, 30)}
                  max={30}
                  bands={[
                    { to: MAPE_APTO, tone: 'good', label: `Apto (<${MAPE_APTO}%)` },
                    { to: MAPE_LIMITE, tone: 'warn', label: `Con monitoreo (<${MAPE_LIMITE}%)` },
                    { to: 30, tone: 'bad', label: `No apto (≥${MAPE_LIMITE}%)` },
                  ]}
                  target={MAPE_LIMITE}
                  targetLabel={`Límite de aptitud ${MAPE_LIMITE}%`}
                  ticks={[0, MAPE_APTO, MAPE_LIMITE, 30]}
                  formatTick={(v) => `${v}%`}
                  ariaLabel={`Error de ${fmtPct(selected.mape)} frente a los umbrales de aptitud`}
                />
              </div>
              <div>
                <div className="metric-label mb-2">Variación explicada (R²)</div>
                <Bullet
                  value={Math.max(0, selected.r2) * 100}
                  max={100}
                  bands={[
                    { to: 50, tone: 'bad', label: 'Débil (<50%)' },
                    { to: 70, tone: 'warn', label: 'Aceptable (<70%)' },
                    { to: 100, tone: 'good', label: 'Fuerte (≥70%)' },
                  ]}
                  target={70}
                  targetLabel="Referencia 70%"
                  ticks={[0, 50, 70, 100]}
                  formatTick={(v) => `${v}%`}
                  ariaLabel={`R² de ${fmtPct(selected.r2 * 100, 0)} sobre una escala de 0 a 100%`}
                />
              </div>
            </div>
            <FigureNote>
              Las bandas son los umbrales con los que el trainer decide el veredicto; la marca
              índigo es el límite. Métricas <strong>out-of-fold</strong>: cada predicción de la
              validación se hizo con un modelo que no vio esa cosecha al entrenar.
            </FigureNote>
          </div>

          <div className="mt-3">
            <CardGrid columns={4}>
              <Metric
                label="Error porcentual"
                value={fmtPct(selected.mape)}
                icon="target"
                status={toStatus(detail.mapeVariant)}
                foot="Desvío medio sobre el valor real (validación out-of-fold)."
              />
              <Metric
                label="Error absoluto"
                value={fmt(selected.mae, 3)}
                unit="kg/jornal-h"
                icon="gauge"
                foot={
                  <>
                    <strong>{fmt(selected.mae * JORNADA_HORAS)} kg</strong> por jornada de{' '}
                    {JORNADA_HORAS} h
                  </>
                }
              />
              <Metric
                label="Variación explicada"
                value={fmtPct(selected.r2 * 100, 0)}
                icon="monitoring"
                status={toStatus(detail.r2Variant)}
                foot="Qué parte de la diferencia de productividad entre cosechas captura el modelo."
              />
              <Metric
                label="Salud del entrenamiento"
                value={detail.badgeLabel}
                icon="check_circle"
                status={toStatus(detail.badgeVariant)}
                foot="Compara el error en datos vistos contra datos nuevos."
              />
            </CardGrid>
          </div>

          <div className="mt-4 flex flex-col gap-3">
            {detail.gaps.hasTrain &&
            detail.gaps.trainMae !== null &&
            detail.gaps.testMae !== null ? (
              <div className="card card-pad">
                <div className="metric-label">Entrenamiento contra datos nuevos</div>
                <div className="mt-3">
                  <Dumbbell
                    label="Error medio"
                    from={detail.gaps.trainMae}
                    to={detail.gaps.testMae}
                    min={0}
                    max={Math.max(detail.gaps.trainMae, detail.gaps.testMae) * 1.35}
                    fromLabel="entrenamiento"
                    toLabel="datos nuevos"
                    format={(v) => fmt(v, 3)}
                  />
                  {detail.gaps.trainR2 !== null && detail.gaps.testR2 !== null ? (
                    <Dumbbell
                      label="Variación explicada"
                      from={detail.gaps.trainR2}
                      to={detail.gaps.testR2}
                      min={0}
                      max={1}
                      fromLabel="entrenamiento"
                      toLabel="datos nuevos"
                      format={(v) => fmt(v, 3)}
                    />
                  ) : null}
                  <div className="dumbbell-legend">
                    <span>
                      <i style={{ background: 'var(--series-muted)' }} /> entrenamiento
                    </span>
                    <span>
                      <i style={{ background: 'var(--series-1)' }} /> datos nuevos
                    </span>
                  </div>
                </div>
                <FigureNote>
                  El punto gris es el desempeño sobre los datos que el modelo ya vio; el índigo,
                  sobre datos nuevos. Cuanto más corta la línea, menos sobreajuste: acá la brecha es
                  de{' '}
                  <strong>
                    {detail.gaps.maeGapRel !== null
                      ? fmtPctSigned(detail.gaps.maeGapRel * 100)
                      : '—'}
                  </strong>{' '}
                  y el trainer la acepta hasta 40%.
                </FigureNote>
              </div>
            ) : null}

            <TechnicalDetails
              title="Brecha train vs test (números)"
              items={
                detail.gaps.hasTrain
                  ? [
                      {
                        term: 'MAE train',
                        value: fmt(detail.gaps.trainMae, 3),
                        hint: `test: ${fmt(detail.gaps.testMae, 3)}`,
                      },
                      {
                        term: 'R² train',
                        value: fmt(detail.gaps.trainR2, 3),
                        hint: `test: ${fmt(detail.gaps.testR2, 3)}`,
                      },
                      {
                        term: 'Gap MAE relativo',
                        value:
                          detail.gaps.maeGapRel !== null
                            ? fmtPctSigned(detail.gaps.maeGapRel * 100)
                            : '—',
                        hint: 'positivo → el error crece en datos nuevos',
                      },
                    ]
                  : undefined
              }
            >
              {!detail.gaps.hasTrain ? (
                <p className="caption">
                  Este registro no expone <code>train_mae</code>/<code>train_r2</code>, así que no se
                  puede medir la brecha. Requiere que el trainer publique métricas de entrenamiento.
                </p>
              ) : null}
            </TechnicalDetails>

            <TechnicalDetails title="Hiperparámetros del campeón">
              {detail.params.hasAny ? (
                <div className="flex flex-col gap-3">
                  {detail.params.regRows.length > 0 ? (
                    <DataTable
                      rows={detail.params.regRows}
                      columns={PARAM_COLUMNS}
                      rowKey={(row) => row.hiperparametro}
                      caption="Hiperparámetros del regresor"
                    />
                  ) : null}
                  {detail.params.prepRows.length > 0 ? (
                    <div>
                      <p className="mb-1 text-xs font-semibold text-[var(--color-ink-secondary)]">
                        Preprocesador
                      </p>
                      <DataTable
                        rows={detail.params.prepRows}
                        columns={PARAM_COLUMNS}
                        rowKey={(row) => row.hiperparametro}
                        caption="Hiperparámetros del preprocesador"
                      />
                    </div>
                  ) : null}
                </div>
              ) : (
                <p className="caption">Sin hiperparámetros registrados para este modelo.</p>
              )}
            </TechnicalDetails>
          </div>
        </>
      ) : null}
    </>
  );
}

const Header = () => (
  <PageHeader
    title="Estado de modelos"
    subtitle="Qué variedades se pueden pronosticar y qué tan bien aprendió cada modelo."
  />
);
