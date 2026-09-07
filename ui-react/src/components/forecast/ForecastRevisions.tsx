import { useQuery } from '@tanstack/react-query';
import { http, timeouts } from '@/client/httpClient';
import { parseForecast, type ForecastRecord } from '@/schemas/models';
import { DataTable } from '@/components/ui/DataTable';
import { fmt } from '@/core/format';

export function ForecastRevisions({id, updatedAt}: {id:number; updatedAt:string}) {
  const query=useQuery({queryKey:['forecast-revisions',id,updatedAt],queryFn:async ({signal})=>{
    const data=await http.get<{items:Array<{id:number;revised_at:string;snapshot:unknown}>}>(`/forecasts/${id}/revisions`,{timeout:timeouts.read,signal});
    if (!Array.isArray(data.items)) throw new Error('Respuesta de revisiones inválida');
    return data.items.map(item=>({...parseForecast(item.snapshot),revisionId:item.id,revisedAt:item.revised_at}));
  },retry:false});
  if(query.isPending) return <p>Cargando revisiones…</p>;
  if(query.isError) return <p role="alert">No se pudieron cargar las revisiones.</p>;
  return <DataTable<ForecastRecord & {revisionId:number;revisedAt:string}> rows={query.data ?? []} rowKey={r=>r.revisionId} caption="Emisiones anteriores a cada edición" columns={[
    {key:'date',header:'Revisado',render:r=>r.revisedAt},
    {key:'model',header:'Modelo / versión',render:r=>`${r.modelName ?? 'desconocido'} / ${r.modelVersion ?? 'desconocida'}`},
    {key:'run',header:'Run',render:r=>r.modelRunId ?? 'desconocido'},
    {key:'pred',header:'KG/JR_H',render:r=>fmt(r.kghoraPred,4)},
    {key:'band',header:'Banda',render:r=>`${fmt(r.kghoraLo,4)} — ${fmt(r.kghoraHi,4)}`},
  ]}/>;
}
