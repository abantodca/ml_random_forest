/**
 * Seguimiento / Precision: proyectado vs real, error y descomposicion.
 *
 * Responde las preguntas del dia a dia con pronosticos: ¿le atina? ¿esta
 * sesgado? ¿es culpa de los datos o del modelo? ¿como cierra la semana?
 *
 * Vista delgada: la agregacion vive en `presenters/tracking`; aca solo se
 * componen filtros, cards, graficos y la carga de datos reales.
 */

import { useEffect, useMemo, useState } from 'react';

import { useSearchParams } from 'react-router-dom';
import { Tabs } from '@/components/ui/Tabs';
import {
  Banner,
  CardGrid,
  EmptyState,
  Metric,
  PageHeader,
  SectionTitle,
  Verdict,
  type MetricStatus,
  type VerdictTone,
} from '@/components/layout/primitives';
import {
  FigureNote,
  Plot,
  buildDecompScatter,
  buildParityPlot,
  buildPredVsRealLine,
  buildResidualBars,
  buildResidualBox,
  buildResidualHistogram,
  buildWeeklyBars,
  type GroupedResiduals,
} from '@/components/charts';
import { RealDataPanel } from '@/components/tracking/RealDataPanel';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { Expander } from '@/components/ui/Expander';
import { MultiSelect, Select, Spinner } from '@/components/ui/controls';
import { fmt, fmtPct, fmtPctSigned, fmtSigned } from '@/core/format';
import { JORNADA_HORAS, type ReadingStatus } from '@/services/business';
import { useAccuracy } from '@/hooks/useAccuracy';
import { useHealth } from '@/hooks/useHealth';
import { useVarietyNames } from '@/hooks/useVarieties';
import type { AccuracyPoint } from '@/schemas/models';
import {
  applyFilters,
  buildChartsVM,
  buildDecompVM,
  buildKpiVM,
  buildTableRows,
  buildWeeklyVM,
  filterOptions,
  hasDecomposition,
  type DetailRow,
  type WeeklyTableRow,
} from '@/presenters/tracking';
import { useTrackingStore } from '@/store/trackingStore';

const NO_POINTS: readonly AccuracyPoint[] = [];

export function TrackingPage() {
  const names = useVarietyNames();
  const [params, setParams] = useSearchParams();
  const [retrospective, setRetrospective] = useState(false);
  const [format, setFormat] = useState(params.get('formato') ?? 'Todos');
  const [from, setFrom] = useState(params.get('from') ?? '');
  const [to, setTo] = useState(params.get('to') ?? '');
  const { data: health } = useHealth();
  const { variety, selectedFundos, selectedWeeks, setVariety, setSelectedFundos, setSelectedWeeks } =
    useTrackingStore();

  // Selecciona la primera variedad en cuanto el listado llega.
  useEffect(() => {
    const requested = params.get('variety');
    if (requested && names.includes(requested) && requested !== variety) setVariety(requested);
    else if (!variety && names.length > 0) setVariety(names[0]);
  }, [names, params, variety, setVariety]);

  const { data: report, isFetching, isError, dataUpdatedAt } = useAccuracy(variety, { withDecomposition: retrospective, dateFrom: from || null, dateTo: to || null });
  // Identidad estable mientras no llega la data: evita recalcular filtros en cada render.
  const allPoints = useMemo(() => report?.points ?? NO_POINTS, [report]);

  const options = useMemo(() => filterOptions(allPoints), [allPoints]);
  // `null` = "todavia no tocó el filtro" → equivale al default=todos de Streamlit.
  const fundos = useMemo(() => selectedFundos ?? (params.get('fundo') && params.get('fundo') !== 'Todos' ? [params.get('fundo') as string] : options.fundos), [selectedFundos, params, options.fundos]);
  const weeks = selectedWeeks ?? options.weeks;
  const filtered = useMemo(
    () => applyFilters(allPoints, fundos, weeks).filter(p => format === 'Todos' || p.formato === format),
    [allPoints, fundos, weeks, format],
  );

  if (names.length === 0) {
    return (
      <>
        <Header />
        {health === null ? (
          <Banner
            variant="danger"
            message="No se puede conectar al backend. Verifica que el servicio esté corriendo."
          />
        ) : (
          <EmptyState
            title="Aún no hay modelos entrenados"
            icon="model_training"
            help="El backend responde, pero todavía no hay variedades con modelo en el registry. Entrená al menos una para poder seguir su precisión."
          />
        )}
      </>
    );
  }

  return (
    <>
      <Header />

      <SectionTitle>Variedad</SectionTitle>
      <div className="max-w-sm">
        <Select
          label="Variedad"
          hideLabel
          value={variety ?? ''}
          options={names}
          onChange={value => {setParams(prev => {prev.set('variety',value); prev.delete('fundo'); return prev;}); setVariety(value);}}
        />
      </div>

      <div className="grid gap-3 sm:grid-cols-3 mt-3">
        <Select label="Formato" value={format} options={['Todos', ...new Set(allPoints.map(p => p.formato))]} onChange={setFormat} />
        <label>Desde<input type="date" className="input block" value={from} onChange={e => setFrom(e.target.value)} /></label>
        <label>Hasta<input type="date" className="input block" value={to} onChange={e => setTo(e.target.value)} /></label>
      </div>
      <p className="caption mt-3">Actualización: {dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleString('es-CO') : 'Pendiente'}. Corte conservador: emisión y última revisión anteriores al día objetivo. No se reconstruyen versiones históricas sobrescritas.</p>
      {report ? <p className="caption">{report.matched}/{report.eligible} claves elegibles con real; {report.excluded} emisiones/revisiones excluidas; {report.forecasts} pronósticos cargados. {report.ambiguous} claves excluidas por múltiples reales. Fuente: emisiones e históricos persistidos.</p> : null}
      {isError ? <Banner variant="danger" message="No se pudo completar la consulta. Si aparecen datos previos, no están actualizados." /> : null}
      <label className="block mt-3 text-sm"><input type="checkbox" checked={retrospective} onChange={e => setRetrospective(e.target.checked)} /> Calcular sensibilidad retrospectiva con modelo actual (no causal)</label>
      {isFetching ? <Spinner text="Comparando proyectado vs real..." /> : null}

      {allPoints.length > 0 ? (
        <>
          <SectionTitle>Filtros</SectionTitle>
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            <MultiSelect label="Fundo" options={options.fundos} selected={fundos} onChange={setSelectedFundos} />
            <MultiSelect label="Semana ISO" options={options.weeks} selected={weeks} onChange={setSelectedWeeks} />
          </div>

          {filtered.length === 0 ? (
            <div className="mt-3">
              <Banner
                variant="warning"
                message="Sin datos para los filtros seleccionados — ajustá fundo/semana."
              />
            </div>
          ) : (
            <>
              <KpiSection points={filtered} />
              <Tabs tabs={[
                {id:'residuals',label:'Residuos y segmentos',render:()=> <DistributionSection points={filtered} />},
                {id:'series',label:'Paridad y tiempo',render:()=> <ChartsSection points={filtered} />},
                {id:'weekly',label:'Medias semanales',render:()=> <WeeklySection points={filtered} />},
                {id:'sensitivity',label:'Sensibilidad retrospectiva',render:()=> <DecompSection points={filtered} />},
                {id:'detail',label:'Detalle',render:()=> <DetailSection points={filtered} />},
              ]} />
            </>
          )}
        </>
      ) : (
        !isFetching && !isError && (
          <EmptyState
            title="Todavía no hay cosechas comparables para esta variedad"
            icon="upload"
            help={
              <>
                Cargá datos reales (abajo) cuyo <strong>(fundo, formato, fecha)</strong> coincida con
                pronósticos ya almacenados para empezar a medir la precisión.
              </>
            }
          />
        )
      )}

      <div className="mt-4">
        <Expander title="Cargar o actualizar cosecha real" defaultOpen={allPoints.length === 0}>
          {variety ? <RealDataPanel variety={variety} /> : null}
        </Expander>
      </div>
    </>
  );
}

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

function KpiSection({ points }: { points: readonly AccuracyPoint[] }) {
  const vm = useMemo(() => buildKpiVM(points), [points]);
  const { reading } = vm;

  return (
    <>
      <div className="mt-4">
        <Verdict
          tone={TONE[reading.status]}
          question="¿Qué error se observa en esta población?"
          badge={reading.verdict}
          headline={reading.headline}
          sub={reading.detail}
          figure={{
            label: 'MAPE observado',
            value: vm.hasMape ? fmtPct(reading.mape) : '—',
            foot: reading.confidenceNote,
          }}
        />
      </div>

      <SectionTitle aside={`${vm.nPoints} cosechas comparadas`}>
        Precisión del pronóstico
      </SectionTitle>
      <CardGrid columns={4}>
        <Metric
          label="Error porcentual"
          value={vm.hasMape ? fmtPct(reading.mape) : '—'}
          icon="target"
          status={METRIC_STATUS[reading.status]}
          foot="Error porcentual medio; excluye reales iguales a cero."
        />
        <Metric
          label="Error absoluto"
          value={fmt(reading.mae)}
          unit="kg/jornal-h"
          icon="gauge"
          foot={
            <>
              <strong>{fmt(reading.kgPorJornal)} kg</strong> en escenario de {JORNADA_HORAS} h
            </>
          }
        />
        <Metric
          label="Sesgo"
          value={fmtSigned(reading.bias)}
          unit="kg/jornal-h"
          icon={reading.direction === 'sobreestima' ? 'trend_up' : 'trend_down'}
          status={reading.direction === 'sobreestima' ? 'warning' : 'neutral'}
          foot={reading.directionNote}
        />
        <Metric
          label="Cosechas comparadas"
          value={String(vm.nPoints)}
          icon="link"
          foot={reading.confidenceNote}
        />
      </CardGrid>
    </>
  );
}

/**
 * Distribucion del error: la forma que el promedio esconde.
 *
 * El histograma dice si el modelo esta centrado o sesgado; la caja por fundo
 * dice si el error es parejo o si hay un fundo arrastrando al resto — que es
 * la pregunta que sigue siempre a "el error medio es 15%".
 */
function DistributionSection({ points }: { points: readonly AccuracyPoint[] }) {
  const residuals = useMemo(() => points.map((point) => point.errorTotal), [points]);

  const histogram = useMemo(() => buildResidualHistogram(residuals), [residuals]);

  const byFundo = useMemo<GroupedResiduals[]>(() => {
    const map = new Map<string, number[]>();
    for (const point of points) {
      const bucket = map.get(point.fundo);
      if (bucket) bucket.push(point.errorTotal);
      else map.set(point.fundo, [point.errorTotal]);
    }
    return [...map.entries()]
      .filter(([, values]) => values.length >= 2)
      .sort((a, b) => b[1].length - a[1].length)
      .slice(0, 8)
      .map(([group, values]) => ({ group, values }));
  }, [points]);

  const boxFigure = useMemo(() => buildResidualBox(byFundo, 'fundo'), [byFundo]);

  if (points.length < 3) return <p className="caption mt-3">Menos de tres pares: consulte las observaciones en Detalle; no se estima una distribución estable.</p>;

  return (
    <>
      <SectionTitle aside={`${points.length} cosechas comparadas`}>
        Distribución del error
      </SectionTitle>
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
        <div className="card card-pad">
          <Plot figure={histogram} context={pointContext(points)} ariaLabel="Histograma del error" className="" />
          <FigureNote>
            Si la masa se concentra en cero el modelo no tira para ningún lado. La línea roja es el
            sesgo medio: cuanto más lejos del cero, más sistemático es el desvío.
          </FigureNote>
        </div>
        {byFundo.length > 0 ? (
          <div className="card card-pad">
            <Plot figure={boxFigure} context={pointContext(points)} ariaLabel="Error por fundo" className="" />
            <FigureNote>
              Cada caja cubre el 50% central de las cosechas de ese fundo y los puntos son las
              cosechas individuales. Sólo se muestran fundos con al menos 2 cosechas comparadas.
            </FigureNote>
          </div>
        ) : null}
      </div>
    </>
  );
}

function DecompSection({ points }: { points: readonly AccuracyPoint[] }) {
  const vm = useMemo(() => buildDecompVM(points), [points]);
  return <section className="card card-pad mt-3">
    <h2>Sensibilidad retrospectiva a las entradas disponibles</h2>
    <p className="caption">Usa el modelo actualmente servido, no una versión histórica fija. Las entradas reales faltantes se sustituyen por las originales. Cambios de versión, entradas incompletas y condiciones temporales impiden atribuir causas.</p>
    {vm.available ? <CardGrid columns={2}>
      <Metric label="Cambio absoluto de predicción" value={fmt(vm.meanData)} unit="kg/jornal-hora" foot="Diferencia entre predicción original y reconstrucción actual." />
      <Metric label="Residuo de la reconstrucción" value={fmt(vm.meanModel)} unit="kg/jornal-hora" foot="Reconstrucción con entradas disponibles menos resultado real." />
    </CardGrid> : <p>No calculada o sin resultados disponibles. Active la opción retrospectiva para consultar el modelo actual.</p>}
    <p className="caption">Reconstrucciones disponibles: {points.filter(p => p.predOnReal !== null).length}/{points.length}. No permite concluir si conviene reentrenar.</p>
  </section>;
}

function ChartsSection({ points }: { points: readonly AccuracyPoint[] }) {
  const vm = useMemo(() => buildChartsVM(points), [points]);
  const lineFigure = useMemo(
    () => buildPredVsRealLine(vm.fechas, vm.pred, vm.real),
    [vm.fechas, vm.pred, vm.real],
  );
  const residualFigure = useMemo(() => buildResidualBars(vm.fechas, vm.err), [vm.fechas, vm.err]);
  const parityFigure = useMemo(() => buildParityPlot(vm.real, vm.pred), [vm.real, vm.pred]);
  const decompFigure = useMemo(
    () => buildDecompScatter(vm.decompData, vm.decompModel, vm.decompLabels),
    [vm.decompData, vm.decompModel, vm.decompLabels],
  );

  return (
    <>
      <SectionTitle>Proyectado contra real</SectionTitle>
      <div className="flex flex-col gap-3">
        <Plot figure={lineFigure} context={pointContext(points)} ariaLabel="Proyectado vs real en el tiempo" />
        <Plot figure={residualFigure} context={pointContext(points)} ariaLabel="Error del pronóstico en el tiempo" />
      </div>

      <SectionTitle aside="Cada punto es una cosecha; la diagonal es el pronóstico perfecto">
        Dispersión del error
      </SectionTitle>
      <Plot figure={parityFigure} context={pointContext(points)} ariaLabel="Gráfico de paridad real vs proyectado" />

      {vm.hasDecomp ? (
        <>
          <SectionTitle>Diagnóstico del error</SectionTitle>
          <Plot figure={decompFigure} context={pointContext(points)} ariaLabel="Diagnóstico de error de datos vs error de modelo" />
        </>
      ) : null}
    </>
  );
}

const WEEKLY_COLUMNS: ReadonlyArray<Column<WeeklyTableRow>> = [
  { key: 'semana', header: 'Semana', render: (row) => row.semana },
  { key: 'semaforo', header: 'Estado', render: (row) => row.semaforo, width: '7rem' },
  { key: 'proyectado', header: 'Media proyectada (kg/jornal-h)', render: (row) => fmt(row.proyectado, 1), numeric: true },
  { key: 'real', header: 'Media real (kg/jornal-h)', render: (row) => fmt(row.real, 1), numeric: true },
  { key: 'cumpl', header: 'Desvío', render: (row) => row.cumplimiento, numeric: true },
  { key: 'puntos', header: 'Cosechas', render: (row) => row.puntos, numeric: true },
];

function WeeklySection({ points }: { points: readonly AccuracyPoint[] }) {
  const vm = useMemo(() => buildWeeklyVM(points), [points]);
  const figure = useMemo(
    () => buildWeeklyBars(vm.weeks, vm.projSums, vm.realSums),
    [vm.weeks, vm.projSums, vm.realSums],
  );

  if (!vm.hasWeeks) return null;

  return (
    <>
      <SectionTitle>Medias semanales</SectionTitle>

      {vm.cumplimiento !== null ? (
        <CardGrid columns={3}>
          <Metric
            label="Razón real / proyectado"
            value={fmtPct(vm.cumplimiento)}
            icon="check_circle"
            status={vm.cumplVariant === 'success' ? 'success' : 'warning'}
            foot="Razón de medias por observación; no mide cumplimiento de volumen ni pondera horas-persona."
          />
          <Metric
            label="Semana más ajustada"
            value={vm.mejorWeek}
            icon="calendar"
            status="success"
            foot={`Desvío ${fmtPctSigned(vm.mejorPct)} · ${vm.mejorN} cosecha(s)`}
          />
          <Metric
            label="Semana más desviada"
            value={vm.peorWeek}
            icon="calendar"
            status="warning"
            foot={`Desvío ${fmtPctSigned(vm.peorPct)} · ${vm.peorN} cosecha(s)`}
          />
        </CardGrid>
      ) : null}

      <div className="mt-3 flex flex-col gap-3">
        <Plot figure={figure} context={pointContext(points)} ariaLabel="Medias semanales proyectado vs real" />
        <DataTable
          rows={vm.tableRows}
          columns={WEEKLY_COLUMNS}
          rowKey={(row) => row.semana}
          caption="Medias semanales"
        />
      </div>
    </>
  );
}

function DetailSection({ points }: { points: readonly AccuracyPoint[] }) {
  const rows = useMemo(() => buildTableRows(points), [points]);
  const withDecomp = useMemo(() => hasDecomposition(points), [points]);

  const columns = useMemo<ReadonlyArray<Column<DetailRow>>>(() => {
    const base: Array<Column<DetailRow>> = [
      { key: 'fecha', header: 'Fecha', render: (row) => row.fecha },
      { key: 'fundo', header: 'Fundo', render: (row) => row.fundo },
      { key: 'formato', header: 'Formato', render: (row) => row.formato },
      { key: 'proy', header: 'Proyectado', render: (row) => fmt(row.proyectado), numeric: true },
      { key: 'real', header: 'Real', render: (row) => fmt(row.real), numeric: true },
      { key: 'error', header: 'Error', render: (row) => fmtSigned(row.error), numeric: true },
      { key: 'errorPct', header: 'Error %', render: (row) => fmt(row.errorPct, 1), numeric: true },
    ];
    if (withDecomp) {
      base.push(
        { key: 'errDatos', header: 'Err datos', render: (row) => fmtSigned(row.errDatos), numeric: true },
        { key: 'errModelo', header: 'Err modelo', render: (row) => fmtSigned(row.errModelo), numeric: true },
      );
    }
    return base;
  }, [withDecomp]);

  return (
    <>
      <SectionTitle aside="Una fila por cosecha comparada">Detalle</SectionTitle>
      <DataTable
        rows={rows}
        columns={columns}
        rowKey={(row, index) => `${row.fecha}-${row.fundo}-${index}`}
        caption="Detalle de pares proyectado vs real"
      />
    </>
  );
}

const Header = () => (
  <PageHeader
    title="Precisión del pronóstico"
    subtitle="Qué tanto se acercó lo proyectado a la cosecha real, y de dónde viene la diferencia."
  />
);

function pointContext(points: readonly AccuracyPoint[]) {
  const dates = points.map(p=>p.fecha).sort();
  return `Históricos persistidos · ${[...new Set(points.map(p=>p.variety))].join(', ')} · fundos ${[...new Set(points.map(p=>p.fundo))].join(', ')} · formatos ${[...new Set(points.map(p=>p.formato))].join(', ')} · ${dates[0] ?? '—'} / ${dates.at(-1) ?? '—'} · n=${points.length} · versión de emisión no disponible`;
}
