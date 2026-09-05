import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
const output=process.env.UI_SCREENSHOT_DIR || '/tmp/rnd-ui-review';
await mkdir(output,{recursive:true});
const base=process.env.UI_BASE_URL || 'http://127.0.0.1:5173';
if (!['localhost','127.0.0.1'].includes(new URL(base).hostname)) throw new Error('Se requiere servidor local');
let mode='normal'; let band=true; let dryCalls=0;
const browser=await chromium.launch({headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}});
const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',async route=>{
 const url=new URL(route.request().url());const p=url.pathname;
 const names=mode==='empty'?[]:['VENTURA','BILOXI'];
 const variety=url.searchParams.get('variety')??'VENTURA';
 const records=Array.from({length:36},(_,i)=>({id:i+1,variety,fecha:`2026-08-${String(i%18+1).padStart(2,'0')}`,fundo:i<18?'NORTE':'SUR',formato:'FRESCO',kg_ha:1400,dpc:20,ha:2,dia_cosecha:2,kghora_pred:10+i%7,created_at:'2026-07-30T10:00:00',updated_at:'2026-07-30T10:00:00'}));
 let body={};
 if(mode==='error' && p.includes('/history/')) return route.fulfill({status:503,json:{detail:'Fallo simulado'}});
 if(p.endsWith('/predict-batch')) {dryCalls++; return route.fulfill({json:{predictions:[]}});}
 if(p.endsWith('/batch') && route.request().method()==='POST') return route.fulfill({json:{items:[{...records[0],id:100,kghora_pred:10,kghora_lo:band?3:null,kghora_hi:band?18:null,horas_efectivas:6}],total:1}});
 if(p==='/api/varieties/catalogs') return route.fulfill({json:{fundos:['NORTE','SUR'],formatos:['FRESCO'],formato_default:'FRESCO'}});

 if(p==='/api/health') body={status:'healthy',mlflow_connected:true,database_connected:true,models_loaded:2,models_available:2,total_varieties:2};
 else if(p==='/api/varieties'||p==='/api/varieties/available') body={varieties:names};
 else if(p.endsWith('/dashboard')) return route.fulfill({contentType:'text/html',body:'<h1>Reporte de prueba</h1><p>Validación temporal de prueba</p>'});
 else if(p.startsWith('/api/varieties/')) body={name:p.split('/').at(-1),model_loaded:true,version:3,best_params:{model_type:'random_forest'},metrics:{test_mae:1.5,test_mape:12,test_r2:.7,train_mae:1.2,train_r2:.82}};
 else if(p==='/api/forecasts') body={items:records,total:records.length,limit:2000,offset:0};
 else if(p.startsWith('/api/history/')) body={items:records.map(r=>({...r,kg_jr_h:r.kghora_pred+(r.id%5-2)})),total:records.length};
 else if(p==='/api/catalogs') body={fundos:['NORTE','SUR'],formatos:['FRESCO'],formato_default:'FRESCO'};
 return route.fulfill({json:body});
});
for(const path of ['/','/modelos','/seguimiento','/sistema','/dashboard','/pronosticar']) {
 await page.goto(base+path);
 await page.waitForTimeout(1200);
 assert.equal(await page.getByText('No se pudo dibujar el gráfico.').count(),0,path);
 await page.screenshot({path:join(output,(path==='/'?'home':path.slice(1))+'.png'),fullPage:true});
 console.log(path,'h1=',await page.locator('h1').textContent(),'overflow=',await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth));
}
assert.equal(dryCalls,0,'No recalcular al leer seguimiento');
await page.goto(base+'/modelos');
await page.getByRole('tab',{name:'Resumen',exact:true}).focus();await page.keyboard.press('ArrowRight');
assert.equal(await page.getByRole('tab',{name:'Validación temporal'}).getAttribute('aria-selected'),'true');
await page.setViewportSize({width:390,height:844});await page.goto(base+'/');await page.waitForTimeout(500);
await page.getByRole('button',{name:'Menú',exact:true}).click();assert.equal(await page.locator('dialog').evaluate(e=>e.open),true);
await page.keyboard.press('Escape');assert.equal(await page.locator('dialog').evaluate(e=>e.open),false);
await page.screenshot({path:join(output,'mobile.png'),fullPage:true});
console.log('mobile overflow',await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth));
console.log('errors',errors);assert.equal(errors.length,0);
for (const width of [1024,720,390]) {
 await page.setViewportSize({width,height:900});
 for (const path of ['/','/modelos','/seguimiento','/sistema','/dashboard','/pronosticar']) {
  await page.goto(base+path); await page.waitForTimeout(400);
  if (await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) {console.log(await page.evaluate(()=>[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,15).map(e=>({tag:e.tagName,cls:e.className,width:e.getBoundingClientRect().width,text:e.textContent?.slice(0,70)})))); await page.screenshot({path:join(output,'overflow.png'),fullPage:true});}
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,`${path} at ${width}`);
 }
}
await page.setViewportSize({width:1440,height:1000});
await page.goto(base+'/pronosticar');
await page.getByRole('tab',{name:'Historial',exact:true}).click();
await page.getByRole('button',{name:'Buscar',exact:true}).click();
const selectRow=page.getByRole('button',{name:'Ver registro 1',exact:true});
await selectRow.focus(); await page.keyboard.press('Enter');
await page.getByRole('button',{name:'Detalle',exact:true}).waitFor();
for (const hasBand of [true,false]) {
 band=hasBand; await page.goto(base+'/pronosticar');
 await page.getByLabel('Fundo, fila 1',{exact:true}).selectOption('NORTE');
 await page.getByLabel('Formato, fila 1',{exact:true}).selectOption('FRESCO');
 await page.getByRole('button',{name:'Predecir y guardar',exact:true}).click();
 const result=page.getByRole('region',{name:'Predicción individual'});
 await result.waitFor();
 if(hasBand) assert.equal(await result.getByRole('img').getAttribute('aria-label'),'Límites entregados: 3.00 a 18.00 kg/jornal-hora');
 else await result.getByText('Intervalo no disponible.',{exact:true}).waitFor();
 assert.equal(await result.getByRole('spinbutton').inputValue(),'6');
 await page.screenshot({path:join(output,hasBand?'band-api.png':'band-legacy.png'),fullPage:true});
}
mode='empty'; await page.goto(base+'/'); await page.getByText('No hay pares elegibles en este periodo',{exact:true}).waitFor();
assert.equal(await page.getByText('Error observado bajo',{exact:true}).count(),0);
mode='error'; await page.goto(base+'/'); await page.getByText(/Consulta incompleta/).waitFor({timeout:15000});
assert.equal(errors.length,0);
await writeFile(join(output,'checks.json'),JSON.stringify({routes:6,widths:[1440,1024,720,390],keyboard:['tabs','dialog Escape','table selection'],contracts:['API band','legacy no band','empty','partial failure','no automatic dry-run'],pageErrors:errors},null,2));
console.log('Browser checks passed:',output);
await browser.close();

