/**
 * Envoltorio React sobre plotly.js.
 *
 * Se escribio a mano en vez de usar `react-plotly.js` por dos motivos: ese
 * paquete todavia declara peer-deps de React <=18 (rompe con React 19) y
 * arrastra `plotly.js` completo al chunk inicial. Aca la libreria se carga con
 * `import()` en el primer render de un grafico y se comparte entre todos.
 */

import { memo, useEffect, useRef, useState } from 'react';
import { DataTable } from '@/components/ui/DataTable';
import type * as PlotlyModule from 'plotly.js-dist-min';
import type { PlotlyConfig, PlotlyLayout, PlotlyTrace } from 'plotly.js-dist-min';

export interface Figure {
  data: PlotlyTrace[];
  layout: PlotlyLayout;
}

export interface PlotProps {
  figure: Figure;
  /** Descripcion accesible del grafico (el canvas de Plotly no la aporta). */
  ariaLabel: string;
  className?: string;
  context?: string;
}

const CONFIG: PlotlyConfig = {
  displaylogo: false,
  responsive: false, // el resize lo maneja el ResizeObserver de abajo
  modeBarButtonsToRemove: ['lasso2d', 'select2d', 'autoScale2d', 'toImage'],
  toImageButtonOptions: { format: 'png', scale: 2 },
  locale: 'es',
};

/** Alto usado cuando la figura no declara `layout.height`. */
const DEFAULT_HEIGHT = 360;

/** Promesa unica de carga: el bundle de Plotly se descarga una sola vez. */
let plotlyPromise: Promise<typeof PlotlyModule> | null = null;
const loadPlotly = () => (plotlyPromise ??= import('plotly.js-dist-min').then(module => {
  module.register({moduleType:'locale', name:'es', dictionary:{'Zoom':'Acercar', 'Pan':'Desplazar', 'Reset axes':'Restablecer ejes'}, format:{
    days:['domingo','lunes','martes','miércoles','jueves','viernes','sábado'],
    shortDays:['dom','lun','mar','mié','jue','vie','sáb'],
    months:['enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre'],
    shortMonths:['ene','feb','mar','abr','may','jun','jul','ago','sep','oct','nov','dic'],
    date:'%d/%m/%Y', decimal:'.', thousands:',', grouping:[3],
  }});
  return module;
}));

function PlotImpl({ figure, ariaLabel, className, context = 'Fuente: datos de la vista; periodo y versión no informados en esta figura.' }: PlotProps) {
  const [error, setError] = useState(false);
  const hostRef = useRef<HTMLDivElement>(null);
  const height = typeof figure.layout.height === 'number' ? figure.layout.height : DEFAULT_HEIGHT;

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    let disposed = false;
    let observer: ResizeObserver | undefined;
    let paintedWidth = 0;

    void loadPlotly().then((Plotly) => {
      if (disposed) return;

      /**
       * Repinta con ancho y alto EXPLICITOS. Nunca se usa `Plots.resize()`: como
       * las figuras no fijan `layout.width`, plotly cae en su rama de autosize,
       * toma el alto del contenedor con `getComputedStyle` (que incluye padding y
       * borde de `.chart-card`) y lo escribe en el `.svg-container`. Eso agranda
       * el contenedor, el ResizeObserver vuelve a disparar y el grafico crece
       * ~13px cada ~100ms sin tope (scroll infinito).
       */
      const paint = () => {
        const width = Math.round(host.clientWidth);
        if (width === 0 || width === paintedWidth) return; // ancho 0 = aun oculto
        paintedWidth = width;
        // Copia del layout: plotly muta el objeto que recibe (le borra width/height).
        void Plotly.react(host, structuredClone(figure.data), { ...structuredClone(figure.layout), width, height }, CONFIG).then(() => {if (!disposed) setError(false);}).catch(() => {if (!disposed) setError(true);});
      };

      paint();
      observer = new ResizeObserver(paint);
      observer.observe(host);
    }).catch(() => {if (!disposed) setError(true);});

    return () => {
      disposed = true;
      observer?.disconnect();
      void loadPlotly().then((Plotly) => {
        if (host.isConnected || host.children.length > 0) Plotly.purge(host);
      }).catch(() => undefined);
    };
  }, [figure, height]);

  const rows = figure.data.flatMap((trace, index) => {
    const xs = Array.isArray(trace.x) ? trace.x : [];
    const ys = Array.isArray(trace.y) ? trace.y : [];
    const zs = Array.isArray(trace.z) ? trace.z : null;
    const texts = Array.isArray(trace.text) ? trace.text : [];
    const series = String(trace.name ?? `Serie ${index+1}`);
    if (zs) return ys.flatMap((y,j) => xs.map((x,i) => ({series, x: String(x), y: String(y), value: String((texts[j] as unknown[] | undefined)?.[i] ?? 'No disponible')})));
    return Array.from({length: Math.max(xs.length,ys.length)}, (_,i) => ({series, x: String(xs[i] ?? 'No disponible'), y: String(ys[i] ?? 'No disponible'), value: ''}));
  });
  const exportData = () => {
    const quote = (v: string) => '"' + (/^[-=+@]/.test(v) ? "'" + v : v).replaceAll('"','""') + '"';
    const csv = [[ariaLabel], [context], [`Extraído: ${new Date().toISOString()}`], ['Serie','X','Y','Valor'], ...rows.map(r => [r.series,r.x,r.y,r.value])].map(r => r.map(quote).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob(['\ufeff',csv], {type:'text/csv;charset=utf-8'}));
    const link = document.createElement('a'); link.href=url; link.download='evidencia-grafico.csv'; link.click(); setTimeout(() => URL.revokeObjectURL(url),1000);
  };
  return <section aria-label={ariaLabel} className={className ?? 'chart-card'}>
    <p className="caption">{context}</p>
    {error ? <p role="alert">No se pudo dibujar el gráfico. Los datos siguen disponibles en la tabla.</p> : null}
    <div ref={hostRef} style={{minHeight:height}} />
    <details className="mt-2"><summary>Datos y alternativa accesible: {ariaLabel}</summary>
      <button type="button" className="btn my-2" onClick={exportData}>Exportar datos y contexto (CSV)</button>
      <DataTable rows={rows} rowKey={(_,i)=>i} caption={`${ariaLabel} · ${rows.length} posiciones de trazas; incluye referencias`} maxHeight={320} columns={[
        {key:'series',header:'Serie',render:r=>r.series}, {key:'x',header:'X',render:r=>r.x},
        {key:'y',header:'Y',render:r=>r.y}, {key:'value',header:'Valor',render:r=>r.value},
      ]} />
    </details>
  </section>;
}

/**
 * `memo` con la identidad de `figure`: los builders son puros, asi que las
 * paginas los envuelven en `useMemo` y el grafico solo se repinta si los datos
 * realmente cambiaron.
 */
export const Plot = memo(PlotImpl);
