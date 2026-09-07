import type { AccuracyPoint } from '@/schemas/models';
import { mean, meanAvailable, readAccuracy } from '@/services/business';
export function buildAccuracyVM(_total: number, points: readonly AccuracyPoint[]) {
  const pct = points.map(p => p.absPctError).filter((v): v is number => v !== null);
  const reading = readAccuracy({mape: meanAvailable(pct), mae: mean(points.map(p => Math.abs(p.errorTotal))), bias: mean(points.map(p => p.errorTotal)), n: points.length, nMape: pct.length});
  return { reading };
}

export interface ExecutiveFilters { variety: string; fundo: string; formato: string; from: string; to: string }
export function buildExecutiveVM(points: readonly AccuracyPoint[], reports: readonly {eligible:number;matched:number;excluded:number;ambiguous?:number}[], filters: ExecutiveFilters) {
  const {variety,fundo,formato,from,to} = filters;
  const filtered = points.filter(p => (variety === 'Todas' || p.variety === variety) && (fundo === 'Todos' || p.fundo === fundo) && (formato === 'Todos' || p.formato === formato) && (!from || p.fecha >= from) && (!to || p.fecha <= to));
  const {reading} = buildAccuracyVM(0,filtered);
  const dates = [...new Set(filtered.map(p=>p.fecha))].sort();
  const daily = dates.map(date=>{const rows=filtered.filter(p=>p.fecha===date); return {date,pred:mean(rows.map(p=>p.predOriginal)),real:mean(rows.map(p=>p.real)),n:rows.length};});
  const risk = [...new Set(filtered.map(p=>p.variety))].map(name=>{const rows=filtered.filter(p=>p.variety===name); return {name,n:rows.length,mae:mean(rows.map(p=>Math.abs(p.errorTotal))),mape:meanAvailable(rows.map(p=>p.absPctError))};}).sort((a,b)=>b.mae-a.mae);
  const eligible=reports.reduce((s,r)=>s+r.eligible,0);
  const matched=reports.reduce((s,r)=>s+r.matched,0);
  return {filtered,reading,daily,risk,eligible,matched,ambiguous:reports.reduce((s,r)=>s+(r.ambiguous ?? 0),0),excluded:reports.reduce((s,r)=>s+r.excluded,0),coverage:eligible?matched/eligible*100:null,realMean:meanAvailable(filtered.map(p=>p.real)),
    context:`${variety} · fundo ${fundo} · formato ${formato} · ${from || dates[0] || 'sin fecha'} / ${to || dates.at(-1) || 'sin fecha'} · n=${filtered.length} · medias por observación · corte: antes del día objetivo`};
}
