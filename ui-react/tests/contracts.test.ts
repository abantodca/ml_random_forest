import test from 'node:test';
import assert from 'node:assert/strict';
import { parseForecast, parseVariety, buildAccuracyPoint, parseDriftReport } from '../src/schemas/models';
import { buildAccuracyVM } from '../src/presenters/home';
import { buildKpiVM, buildWeeklyVM } from '../src/presenters/tracking';
import { readAccuracy, readQuality } from '../src/services/business';
import { buildAccuracy, isProspective, listHistory } from '../src/services/trackingService';
import { buildBaselineBox } from '../src/components/charts/figures/distribution';
import { buildParityPlot } from '../src/components/charts/figures/tracking';
import { buildMetricsHeatmap } from '../src/components/charts/figures/models';
import { queryKeys } from '../src/hooks/queryKeys';

const point = (real:number,pred:number,fecha='2026-08-01') => buildAccuracyPoint({real,predOriginal:pred,variety:'A',fundo:'F',formato:'FRESCO',fecha,predOnReal:null});
const rawForecast = (id=1) => ({id,variety:'A',fundo:'F',formato:'FRESCO',fecha:'2026-08-01',created_at:'2026-07-30T10:00:00',updated_at:'2026-07-30T10:00:00',kghora_pred:10});
const observation = {id:1,variety:'A',fundo:'F',formato:'FRESCO',fecha:'2026-08-01',kg_jr_h:12};
test('missing metrics stay null and full-model R² is not an evaluation fallback',()=>{
 const vm=parseVariety({metrics:{full_model_r2:.99}},'A');
 assert.equal(vm.mape,null);assert.equal(vm.mae,null);assert.equal(vm.r2,null);
 assert.equal(readQuality(vm).status,'unknown');
});
test('zero real is excluded from MAPE in both dashboards, never perfect accuracy',()=>{
 const points=[point(0,10)];
 assert.equal(buildAccuracyVM(1,points).reading.mape,null);
 assert.equal(buildKpiVM(points).reading.nMape,0);
 assert.equal(buildKpiVM(points).reading.status,'unknown');
});
test('one accurate observation never authorizes planning',()=>{
 const result=readAccuracy({mape:0,mae:0,bias:0,n:1});
 assert.doesNotMatch(result.verdict,/apto|decidir/i);
 assert.match(result.confidenceNote,/no acredita/);
});
test('bands are preserved verbatim and legacy records have no bands',()=>{
 const f=parseForecast({...rawForecast(),kghora_lo:3,kghora_hi:18});
 assert.deepEqual([f.kghoraLo,f.kghoraHi],[3,18]);
 assert.equal(parseForecast(rawForecast()).kghoraLo,null);
});
test('temporal cut excludes later edits, same-day predictions and missing timestamps',()=>{
 assert.equal(isProspective(parseForecast(rawForecast())),true);
 for (const changed of [{updated_at:'2026-08-02'}, {created_at:'2026-08-01'},{updated_at:null}]) assert.equal(isProspective(parseForecast({...rawForecast(),...changed})),false);
});
test('weekly values are means, and global ratio accounts for differing sample sizes',()=>{
 const vm=buildWeeklyVM([point(10,20),point(20,40),point(100,100,'2026-08-10')]);
 assert.deepEqual(vm.realSums,[15,100]);assert.deepEqual(vm.projSums,[30,100]);
 assert.ok(Math.abs(vm.cumplimiento! - 130/160*100)<1e-9);
});
test('parity avoids spurious R² for constant targets and locks equal axis scale',()=>{
 const figure=buildParityPlot([0,0],[1,2]);
 assert.match(JSON.stringify(figure.layout.title),/R² —/);
 assert.equal((figure.layout.yaxis as Record<string,unknown>).scaleanchor,'x');
});
test('historical range does not invent quartiles or missing percentiles',()=>{
 const drift=parseDriftReport({per_feature:[{feature:'KG/HA',value:12,baseline_median:10,baseline_iqr:4}]})!;
 const figure=buildBaselineBox(drift.perFeature)!;
 assert.equal(figure.data.some(t=>t.type==='box'),false);
 assert.deepEqual(figure.data[0].x,[null,0,null]);
});
test('heatmap preserves missing metrics and higher quality shares color direction',()=>{
 const f=buildMetricsHeatmap({names:['A','B'],maeVals:[1,3],r2Vals:[.3,.9],mapeVals:[null,10]});
 assert.deepEqual(f.data[0].z,[[1,0],[0,1],[null,.5]]);
});
test('date filters are in query cache identity',()=>{
 assert.notDeepEqual(queryKeys.accuracyOf('A',false,'2026-01-01'),queryKeys.accuracyOf('A',false,'2026-02-01'));
});
test('pages are all read and only latest eligible revision is evaluated', async()=>{
 const original=globalThis.fetch;const requests:string[]=[];
 globalThis.fetch=async input=>{
  const url=new URL(String(input),'http://test');requests.push(url.href);
  const offset=Number(url.searchParams.get('offset')??0);
  if(url.pathname.includes('/history/')) return Response.json({items:[observation],total:1});
  const all=[rawForecast(),{...rawForecast(2),created_at:'2026-07-31',updated_at:'2026-07-31',kghora_pred:11},{...rawForecast(3),updated_at:'2026-08-02',kghora_pred:12}];
  return Response.json({items:all.slice(offset,offset+1),total:3});
 };
 try {const result=await buildAccuracy('A',{limit:1});assert.equal(result.forecasts,3);assert.equal(result.excluded,1);assert.equal(result.points[0].predOriginal,11);assert.equal(requests.length,4);}finally{globalThis.fetch=original;}
});
test('incomplete pages and network errors propagate, not empty successful samples',async()=>{
 const original=globalThis.fetch;
 try {
  globalThis.fetch=async()=>Response.json({items:[],total:10});
  await assert.rejects(()=>buildAccuracy('A'),/incompletos/);
  globalThis.fetch=async()=>{throw new TypeError('network')};
  await assert.rejects(()=>buildAccuracy('A'));
 }finally{globalThis.fetch=original;}
});
test('history traverses more than one page and rejects repeated pages',async()=>{
 const original=globalThis.fetch;let n=0;
 try {
  globalThis.fetch=async()=>Response.json({items:[{...observation,id:++n}],total:2});
  assert.equal((await listHistory('A',1)).length,2);
  globalThis.fetch=async()=>Response.json({items:[observation],total:2});
  await assert.rejects(()=>listHistory('A',1),/paginación/);
 }finally{globalThis.fetch=original;}
});

test('heatmap text meets 4.5:1 against every color stop',()=>{
 const f=buildMetricsHeatmap({names:['A'],maeVals:[1],r2Vals:[.5]});
 const luminance=(hex:string)=>{const rgb=[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);return rgb.reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);};
 const ink=luminance('#0B1220');
 for(const [,hex] of f.data[0].colorscale as [number,string][]) assert.ok((luminance(hex)+.05)/(ink+.05)>=4.5);
});

test('ambiguous daily observations are excluded independently of input order', async()=>{
 const original=globalThis.fetch;
 let observations=[{...observation,id:1,kg_jr_h:8},{...observation,id:2,kg_jr_h:12}];
 globalThis.fetch=async input=>Response.json(String(input).includes('/history/')?{items:observations,total:2}:{items:[rawForecast()],total:1});
 try {
  const first=await buildAccuracy('A');observations=observations.reverse();const second=await buildAccuracy('A');
  assert.deepEqual(first.points,[]);assert.deepEqual(second.points,[]);
  assert.equal(first.ambiguous,1);assert.equal(second.ambiguous,1);
 }finally{globalThis.fetch=original;}
});

test('PATCH represents explicit clearing and prediction parsing preserves provenance', async()=>{
 const {buildForecastPatch}=await import('../src/services/payloadBuilder');
 const {parsePrediction}=await import('../src/schemas/models');
 const payload=buildForecastPatch({fecha:'2026-02-02',kgHa:1000,dpc:10,ha:1,diaCosecha:1,formato:'GRANEL',fundo:'LN',indusPct:null,pBaya:null,horasEfectivas:null,externalId:''});
 for(const field of ['%INDUS','P/BAYA','HORAS_EFECTIVAS','EXTERNAL_ID']) assert.equal(payload[field],null);
 assert.throws(()=>parsePrediction({},'POP',payload),/kghora_pred/);
 const prediction=parsePrediction({kghora_pred:3,model_version:'2',model_run_id:'run',uncertainty_method:'empirical_temporal_backtest',uncertainty_scope:'scope'},'POP',payload);
 assert.equal(prediction.modelVersion,'2');assert.equal(prediction.modelRunId,'run');assert.equal(prediction.uncertaintyScope,'scope');
});
