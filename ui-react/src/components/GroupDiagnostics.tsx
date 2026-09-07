import { useQuery } from '@tanstack/react-query';
import { http, timeouts } from '@/client/httpClient';
import { DataTable } from '@/components/ui/DataTable';
import { fmt } from '@/core/format';

interface GroupRow {
  group: Record<string, string | number>;
  n: number;
  low_support: boolean;
  mae: number;
  rmse: number;
  bias: number;
}
interface Diagnostic {
  model_version: string;
  model_run_id: string;
  model_type: string;
  weight_policy: string | null;
  available: boolean;
  report: {unit: string; period: string; n_oof: number; groups: GroupRow[]; interpretation: string} | null;
}

export function GroupDiagnostics({variety, version}: {variety: string; version: number | null}) {
  const query = useQuery({queryKey:['group-diagnostics',variety,version],
    queryFn:({signal})=>http.get<Diagnostic>(`/varieties/${encodeURIComponent(variety)}/diagnostics`,{timeout:timeouts.batch,signal}),
    staleTime:60000, retry:false});
  if (query.isPending) return <p>Cargando evaluación por grupo…</p>;
  if (query.isError) return <p role="alert">No se pudo cargar la evaluación por grupo.</p>;
  const data=query.data;
  if (!data?.available || !data.report) return <p>Este modelo no tiene diagnóstico OOF por grupo registrado.</p>;
  const report=data.report;
  return <section aria-label="Evaluación OOF por fundo y formato">
    <p>Modelo {data.model_type} · versión {data.model_version} · run {data.model_run_id}.</p>
    <p>Pesos: {data.weight_policy ?? 'política no registrada'}. {report.n_oof} filas OOF · {report.period} · {report.unit}.</p>
    <p className="caption">{report.interpretation}. MAE, RMSE y sesgo no son MAPE. Esta población no es Seguimiento.</p>
    <DataTable rows={report.groups} rowKey={r=>JSON.stringify(r.group)} caption="Errores de evaluación externa por grupo" columns={[
      {key:'group',header:'Año / fundo / formato',render:r=>Object.entries(r.group).map(([k,v])=>`${k}: ${v}`).join(' · ')},
      {key:'n',header:'Filas',render:r=>r.n},
      {key:'mae',header:'MAE',render:r=>fmt(r.mae,3)},
      {key:'rmse',header:'RMSE',render:r=>fmt(r.rmse,3)},
      {key:'bias',header:'Sesgo',render:r=>fmt(r.bias,3)},
      {key:'support',header:'Soporte',render:r=>r.low_support?'Insuficiente':'Suficiente para descripción'},
    ]}/>
  </section>;
}
