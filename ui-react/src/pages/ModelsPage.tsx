import { GroupDiagnostics } from '@/components/GroupDiagnostics';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Banner, CardGrid, Metric, PageHeader, SectionTitle, TechnicalDetails } from '@/components/layout/primitives';
import { Dumbbell, Plot, buildMetricsHeatmap } from '@/components/charts';
import { DataTable } from '@/components/ui/DataTable';
import { Tabs } from '@/components/ui/Tabs';
import { Select, Spinner } from '@/components/ui/controls';
import { fmt, fmtPct } from '@/core/format';
import { useVarieties } from '@/hooks/useVarieties';
import { buildDetailVM } from '@/presenters/models';
import { readQuality } from '@/services/business';

export function ModelsPage() {
  const query = useVarieties();
  const [selectedName, setSelectedName] = useState('');
  const selected = query.data.find(v => v.name === selectedName) ?? query.data[0];
  const detail = useMemo(() => selected ? buildDetailVM(selected) : null, [selected]);
  const figure = useMemo(() => buildMetricsHeatmap({names: query.data.map(v=>v.name), maeVals: query.data.map(v=>v.mae), mapeVals: query.data.map(v=>v.mape), r2Vals: query.data.map(v=>v.r2)}), [query.data]);
  const rows = selected ? Object.entries(selected.metrics).map(([key,value]) => ({key,value: String(value)})) : [];
  const context = selected ? `Registro ${selected.name} · versión ${selected.version ?? 'no disponible'} · protocolo/periodo: consultar artefacto · actualizado ${new Date(query.dataUpdatedAt).toLocaleString('es-CO')}` : 'Sin registro';
  const quality = selected ? readQuality(selected) : null;
  return <>
    <PageHeader title="Validación y trazabilidad" subtitle="Data Science · métricas del registro, diagnóstico y límites de la evidencia." />
    {query.isFetching ? <Spinner text="Consultando modelos…" /> : null}
    {query.isError ? <Banner variant="danger" message="No se pudo actualizar el catálogo. Los datos conservados pueden estar desactualizados." /> : null}
    <div className="card card-pad"><Select label="Variedad" value={selected?.name ?? ''} options={query.data.map(v=>v.name)} onChange={setSelectedName} /><p className="caption mt-2">{context}</p></div>
    {selected && detail && quality ? <Tabs tabs={[
      {id:'summary',label:'Resumen',render:()=> <>
        <SectionTitle>Métricas reportadas</SectionTitle>
        <CardGrid columns={4}>
          <Metric label="MAE" value={fmt(selected.mae)} unit="kg/jornal-hora" foot="Error absoluto reportado; ver nombre original en trazabilidad." />
          <Metric label="MAPE" value={fmtPct(selected.mape)} foot={`${quality.verdict}. Referencias descriptivas 10/20%; no autorizan uso.`} />
          <Metric label="R²" value={fmt(selected.r2,3)} foot={quality.explained} />
          <Metric label="Disponibilidad declarada" value={selected.modelLoaded ? 'Con modelo' : 'No disponible'} foot="Disponibilidad y aprobación operativa son estados distintos." />
        </CardGrid>
        <SectionTitle>Comparación entre variedades</SectionTitle>
        <Plot figure={figure} ariaLabel="MAE, MAPE y R² por variedad" context="Métricas del registro; comparación relativa por métrica, protocolos y ventanas no acreditados como equivalentes" />
        <p className="caption">Color oscuro = mejor posición relativa dentro de la métrica. No es una aprobación ni permite comparar protocolos distintos. Valores ausentes se muestran sin celda coloreada.</p>
      </>},
      {id:'validation',label:'Validación temporal',render:()=> <>
        <SectionTitle>Entrenamiento y evaluación reportados</SectionTitle>
        <Banner variant="info" message="Estos gaps son descriptivos. Un gap pequeño no prueba generalización; la comparabilidad depende del protocolo de cada métrica." />
        {detail.gaps.trainMae !== null && detail.gaps.testMae !== null ? <div className="card card-pad mt-3"><Dumbbell label="MAE · kg/jornal-hora" from={detail.gaps.trainMae} to={detail.gaps.testMae} min={0} max={Math.max(detail.gaps.trainMae,detail.gaps.testMae,0.01)*1.2} fromLabel="train" toLabel="test" format={v=>fmt(v)} /></div> : <p>Comparación MAE train/test no disponible.</p>}
        {detail.gaps.trainR2 !== null && detail.gaps.testR2 !== null ? <div className="card card-pad mt-3"><Dumbbell label="R²" from={detail.gaps.trainR2} to={detail.gaps.testR2} min={Math.min(0,detail.gaps.trainR2,detail.gaps.testR2)-0.05} max={1} fromLabel="train" toLabel="test" format={v=>fmt(v,3)} /></div> : null}
        <p className="caption mt-3">Ventanas, folds y baseline no están identificados mediante un contrato específico de esta vista. Consulte las métricas originales y el reporte; no se infieren de nombres alternativos.</p>
        <Link className="btn mt-3" to="/dashboard">Abrir reporte de entrenamiento</Link>
      </>},
      {id:'diagnostics',label:'Residuos e incertidumbre',render:()=> <>
        <SectionTitle>Diagnóstico del pronóstico</SectionTitle>
        <GroupDiagnostics variety={selected.name} version={selected.version} />
        <p>Los residuos de cosechas reales se examinan en Seguimiento. Su población se mantiene separada de la evaluación de entrenamiento.</p>
        <Link className="btn mt-3" to={`/seguimiento?variety=${encodeURIComponent(selected.name)}`}>Residuos y segmentos de esta variedad</Link>
        <SectionTitle>Calibración y explicabilidad</SectionTitle>
        <p>Cobertura observada, amplitud por segmento y explicaciones por run no disponibles como series estructuradas en esta vista. El reporte puede contener artefactos: compruebe versión y periodo antes de interpretarlos.</p>
        <p className="caption mt-2">El drift de entradas está disponible al pronosticar. No equivale a pérdida de precisión ni atribuye causas. SHAP, si está en el artefacto, describe el modelo y no prueba causalidad.</p>
      </>},
      {id:'trace',label:'Trazabilidad',render:()=> <>
        <SectionTitle>Contrato disponible</SectionTitle>
        <p>{selected.name} · modelo {selected.modelType} · versión {selected.version ?? 'no disponible'}. Run: {selected.modelRunId ?? 'no disponible'} · aprobación: {selected.modelApproved ? 'aprobado' : 'sin aprobación'} · versión cargada: {selected.loadedVersion ?? 'no cargada'}. Dataset y commit no expuestos; no se infieren.</p>
        <DataTable rows={rows} rowKey={r=>r.key} caption="Métricas originales del registro; conservar nombre y protocolo al exportar" columns={[{key:'key',header:'Métrica original',render:r=>r.key},{key:'value',header:'Valor',render:r=>r.value}]} />
        <TechnicalDetails title="Hiperparámetros registrados"><DataTable rows={[...detail.params.regRows,...detail.params.prepRows]} rowKey={r=>r.hiperparametro} columns={[{key:'key',header:'Parámetro',render:r=>r.hiperparametro},{key:'value',header:'Valor',render:r=>r.valor}]} /></TechnicalDetails>
      </>},
    ]} /> : <p className="mt-4">Sin registros disponibles.</p>}
  </>;
}
