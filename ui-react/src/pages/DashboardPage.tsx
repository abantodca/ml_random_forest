import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Banner, CardGrid, Metric, PageHeader, SectionTitle, Verdict } from '@/components/layout/primitives';
import { Plot, buildPredVsRealLine } from '@/components/charts';
import { Select, Spinner } from '@/components/ui/controls';
import { DataTable } from '@/components/ui/DataTable';
import { fmt, fmtPct, fmtSigned } from '@/core/format';
import { useLiveAccuracy } from '@/hooks/useAccuracy';
import { useVarieties } from '@/hooks/useVarieties';
import { buildExecutiveVM } from '@/presenters/home';

export function DashboardPage() {
  const live = useLiveAccuracy();
  const varieties = useVarieties();
  const [variety, setVariety] = useState('Todas');
  const [fundo, setFundo] = useState('Todos');
  const [formato, setFormato] = useState('Todos');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const {filtered,reading,daily,risk,eligible,matched,excluded,ambiguous,coverage,realMean,context} = useMemo(() => buildExecutiveVM(live.points,live.reports,{variety,fundo,formato,from,to}), [live.points,live.reports,variety,fundo,formato,from,to]);
  const figure = useMemo(() => buildPredVsRealLine(daily.map(p=>p.date),daily.map(p=>p.pred),daily.map(p=>p.real)),[daily]);
  return <>
    <PageHeader title="Resumen ejecutivo" subtitle="Evidencia del pronóstico, cobertura y excepciones que requieren revisión." actions={<Link className="btn" to="/modelos">Validación del modelo</Link>} />
    <section className="card card-pad" aria-label="Contexto de evaluación">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <Select label="Variedad" value={variety} options={['Todas', ...varieties.data.map(v => v.name)]} onChange={setVariety} />
        <Select label="Fundo" value={fundo} options={['Todos', ...new Set(live.points.map(p => p.fundo))]} onChange={setFundo} />
        <Select label="Formato" value={formato} options={['Todos', ...new Set(live.points.map(p => p.formato))]} onChange={setFormato} />
        <label>Desde<input className="input block w-full" aria-label="Desde" type="date" value={from} onChange={e => setFrom(e.target.value)} /></label>
        <label>Hasta<input className="input block w-full" aria-label="Hasta" type="date" value={to} onChange={e => setTo(e.target.value)} /></label>
      </div>
      <p className="caption mt-3">Actualización: {live.updatedAt ? new Date(live.updatedAt).toLocaleString('es-CO') : 'Pendiente'} · Fuente: pronósticos persistidos y cosechas reales · Versión de emisión: no disponible.</p>
    </section>
    {live.isFetching || varieties.isFetching ? <Spinner text="Actualizando evidencia…" /> : null}
    {varieties.isError || live.failed.length > 0 ? <Banner variant="danger" message={`Consulta incompleta. Variedades con error: ${live.failed.join(', ') || 'catálogo'}. Las cifras disponibles no representan el conjunto completo.`} /> : null}
    {from && to && from > to ? <Banner variant="warning" message="El inicio del periodo debe preceder al final." /> : null}
    <div className="mt-4"><Verdict tone={reading.status === 'unknown' ? 'neutral' : reading.status} question="¿Qué evidencia hay para revisar el pronóstico?" badge={reading.verdict} headline={reading.headline} sub={reading.detail} /></div>
    <p className="caption mt-2">{reading.confidenceNote} Se excluyen emisiones o revisiones del día objetivo o posteriores. Este corte conservador no acredita por sí solo validación prospectiva.</p>
    <div className="mt-4"><CardGrid columns={4}>
      <Metric label="Productividad real media" value={fmt(realMean)} unit="kg/jornal-hora" foot={`Misma población de ${filtered.length} pares; sin ponderación por exposición.`} />
      <Metric label="Error absoluto" value={filtered.length ? fmt(reading.mae) : '—'} unit="kg/jornal-hora" foot="MAE del periodo y filtros seleccionados." />
      <Metric label="Sesgo" value={filtered.length ? fmtSigned(reading.bias) : '—'} unit="kg/jornal-hora" foot="Proyectado menos real; positivo = sobreestimación." />
      <Metric label="Cobertura de reales · catálogo" value={fmtPct(coverage)} foot={`${matched}/${eligible} claves elegibles en consultas cargadas, antes de filtros; ${excluded} emisiones/revisiones excluidas por corte; ${ambiguous} claves ambiguas excluidas.`} />
    </CardGrid></div>
    <SectionTitle>Tendencia de la población seleccionada</SectionTitle>
    <Plot figure={figure} ariaLabel="Productividad diaria media proyectada y real" context={context} />
    <p className="caption">Medias diarias por observación de pares comparables; composición variable por fecha. Consulte el detalle antes de interpretar cambios de mezcla como mejora del modelo.</p>
    <SectionTitle>Excepciones por variedad</SectionTitle>
    <DataTable rows={risk} rowKey={r => r.name} caption="Variedades ordenadas por MAE; distinta población puede limitar la comparación" columns={[
      {key:'name',header:'Variedad',render:r=>r.name}, {key:'n',header:'Pares',numeric:true,render:r=>r.n},
      {key:'mae',header:'MAE (kg/jornal-hora)',numeric:true,render:r=>fmt(r.mae)}, {key:'mape',header:'MAPE',numeric:true,render:r=>fmtPct(r.mape)},
      {key:'action',header:'Revisión',render:r=><Link to={`/seguimiento?variety=${encodeURIComponent(r.name)}&fundo=${encodeURIComponent(fundo)}&formato=${encodeURIComponent(formato)}&from=${from}&to=${to}`}>Examinar evidencia</Link>},
    ]} />
    {!filtered.length && !live.isLoading ? <Banner variant="info" message="Sin pares elegibles para estos filtros. La validación de entrenamiento se consulta por separado en Modelos." /> : null}
  </>;
}
