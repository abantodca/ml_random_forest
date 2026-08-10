/**
 * Envoltorio React sobre plotly.js.
 *
 * Se escribio a mano en vez de usar `react-plotly.js` por dos motivos: ese
 * paquete todavia declara peer-deps de React <=18 (rompe con React 19) y
 * arrastra `plotly.js` completo al chunk inicial. Aca la libreria se carga con
 * `import()` en el primer render de un grafico y se comparte entre todos.
 */

import { memo, useEffect, useRef } from 'react';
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
}

const CONFIG: PlotlyConfig = {
  displaylogo: false,
  responsive: false, // el resize lo maneja el ResizeObserver de abajo
  modeBarButtonsToRemove: ['lasso2d', 'select2d', 'autoScale2d'],
  toImageButtonOptions: { format: 'png', scale: 2 },
  locale: 'es',
};

/** Alto usado cuando la figura no declara `layout.height`. */
const DEFAULT_HEIGHT = 360;

/** Promesa unica de carga: el bundle de Plotly se descarga una sola vez. */
let plotlyPromise: Promise<typeof PlotlyModule> | null = null;
const loadPlotly = () => (plotlyPromise ??= import('plotly.js-dist-min'));

function PlotImpl({ figure, ariaLabel, className }: PlotProps) {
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
        void Plotly.react(host, figure.data, { ...figure.layout, width, height }, CONFIG);
      };

      paint();
      observer = new ResizeObserver(paint);
      observer.observe(host);
    });

    return () => {
      disposed = true;
      observer?.disconnect();
      void loadPlotly().then((Plotly) => {
        if (host.isConnected || host.children.length > 0) Plotly.purge(host);
      });
    };
  }, [figure, height]);

  return (
    <div role="img" aria-label={ariaLabel} className={className ?? 'chart-card'}>
      {/* El div medido no lleva padding ni borde: su `clientWidth` es el ancho util. */}
      <div ref={hostRef} style={{ minHeight: height }} />
    </div>
  );
}

/**
 * `memo` con la identidad de `figure`: los builders son puros, asi que las
 * paginas los envuelven en `useMemo` y el grafico solo se repinta si los datos
 * realmente cambiaron.
 */
export const Plot = memo(PlotImpl);
