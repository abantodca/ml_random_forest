/**
 * Tema compartido por todas las figuras de Plotly.
 *
 * Paleta y marcas siguen el metodo de visualizacion del proyecto:
 *
 * - **Series validadas.** `SERIE_1/2/3` pasaron el validador de paleta (modo
 *   claro, superficie #ffffff, todos los pares): peor par CVD ΔE 9.2 y vision
 *   normal 27.6. Tope de 3 series; la tercera queda por debajo de 3:1 de
 *   contraste, asi que solo se usa con leyenda + tabla equivalente.
 * - **Los colores de estado no son series.** Verde/ambar/rojo significan
 *   bueno/atencion/malo en la interfaz; usarlos para "la serie Real" haria que
 *   el verde mienta. Real va en la ranura 2 (naranja).
 * - **Par divergente** `SERIE_1 ↔ SERIE_NEG` (frio/calido) con cero neutro,
 *   para magnitudes con signo (errores por encima/por debajo).
 * - **Marcas finas y cromo recesivo**: lineas de 2px, marcadores >=8px con
 *   anillo de superficie, grilla hairline SOLIDA (nunca punteada), ejes sin
 *   linea propia.
 */

import type { PlotlyLayout } from 'plotly.js-dist-min';

/* ── Series (validadas) ──────────────────────────────────────────────────── */

export const SERIE_1 = '#4F46E5'; // identidad principal — proyectado
export const SERIE_2 = '#EB6834'; // segunda serie — real
export const SERIE_3 = '#1BAF7A'; // tercera serie (con leyenda + tabla)
export const SERIE_NEG = '#E34948'; // polo calido del par divergente
export const SERIE_MUTED = '#94A3B8'; // contexto / de-enfasis

/* ── Cromo ───────────────────────────────────────────────────────────────── */

export const GRID_COLOR = '#ECEEF4';
export const AXIS_TEXT = '#6B7488';
export const TITLE_TEXT = '#0B1220';
export const SURFACE = '#FFFFFF';

const AXIS_BASE = {
  gridcolor: GRID_COLOR,
  griddash: 'solid',
  zeroline: false,
  showline: false,
  ticks: '',
  tickfont: { size: 10, color: AXIS_TEXT },
  title: { font: { size: 11, color: AXIS_TEXT } },
  automargin: true,
};

export const BASE_LAYOUT: PlotlyLayout = {
  paper_bgcolor: SURFACE,
  plot_bgcolor: SURFACE,
  font: { family: 'Inter, sans-serif', color: '#1F2739', size: 12 },
  margin: { l: 54, r: 20, t: 46, b: 38 },
  title: {
    font: { family: 'Inter, sans-serif', size: 13, color: TITLE_TEXT },
    x: 0,
    xref: 'paper',
    xanchor: 'left',
    y: 0.98,
    yanchor: 'top',
    pad: { l: 4, b: 10 },
  },
  legend: {
    font: { size: 11, color: '#414C63' },
    bgcolor: 'rgba(0,0,0,0)',
    bordercolor: 'rgba(0,0,0,0)',
    borderwidth: 0,
  },
  xaxis: AXIS_BASE,
  yaxis: AXIS_BASE,
  hoverlabel: {
    bgcolor: '#0B1220',
    font: { family: 'Inter, sans-serif', size: 12, color: 'white' },
    bordercolor: 'rgba(0,0,0,0)',
  },
  colorway: [SERIE_1, SERIE_2, SERIE_3],
  // 2px de superficie entre barras adyacentes: separa sin dibujar bordes.
  bargap: 0.42,
  bargroupgap: 0.12,
};

/** Merge superficial-recursivo del layout base con el especifico de la figura. */
export function mergeLayout(...layers: PlotlyLayout[]): PlotlyLayout {
  return layers.reduce<PlotlyLayout>((acc, layer) => deepMerge(acc, layer), { ...BASE_LAYOUT });
}

function deepMerge(target: PlotlyLayout, source: PlotlyLayout): PlotlyLayout {
  const output: PlotlyLayout = { ...target };
  for (const [key, value] of Object.entries(source)) {
    const current = output[key];
    output[key] =
      isPlainObject(current) && isPlainObject(value)
        ? deepMerge(current as PlotlyLayout, value as PlotlyLayout)
        : value;
  }
  return output;
}

const isPlainObject = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === 'object' && !Array.isArray(value);

/** Convierte `'#4F46E5'` → `'79,70,229'` (para componer `rgba(...,alpha)`). */
export function hexToRgb(hexColor: string): string {
  const hex = hexColor.replace('#', '');
  return [0, 2, 4].map((offset) => parseInt(hex.slice(offset, offset + 2), 16)).join(',');
}

/** Titulo interno de la figura (solo cuando la seccion no lo dice ya). */
export const chartTitle = (text: string) => ({
  text,
  font: { size: 13, color: TITLE_TEXT, weight: 600 },
  x: 0.01,
});

/** Leyenda horizontal bajo el grafico — presente siempre que haya 2+ series. */
export const horizontalLegend = () => ({
  orientation: 'h',
  y: -0.2,
  x: 0,
  xanchor: 'left',
  font: { size: 11, color: '#414C63' },
  bgcolor: 'rgba(0,0,0,0)',
});

/** Ejes con titulo. */
export const axes = (xtitle = '', ytitle = ''): PlotlyLayout => ({
  xaxis: { ...AXIS_BASE, title: { text: xtitle, font: { size: 11, color: AXIS_TEXT } } },
  yaxis: { ...AXIS_BASE, title: { text: ytitle, font: { size: 11, color: AXIS_TEXT } } },
});

/** Anotacion central de "sin datos". */
export const emptyStateAnnotation = (message: string) => ({
  text: message,
  xref: 'paper',
  yref: 'paper',
  x: 0.5,
  y: 0.5,
  showarrow: false,
  font: { size: 13, color: AXIS_TEXT },
  bgcolor: 'rgba(255,255,255,0.9)',
  borderpad: 10,
});

/** Marcador con anillo de superficie (legible al solaparse o cruzar una linea). */
export const ringedMarker = (color: string, size = 9) => ({
  size,
  color,
  line: { width: 2, color: SURFACE },
});
