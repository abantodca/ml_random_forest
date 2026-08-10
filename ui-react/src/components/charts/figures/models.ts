/**
 * Comparativo de metricas entre variedades.
 *
 * Es un heatmap y no barras agrupadas a proposito: MAE, R² y MAPE viven en
 * escalas distintas, y ponerlas como barras sobre un mismo eje inventaria una
 * comparacion que no existe. Cada fila del heatmap se normaliza contra si misma
 * y el valor va escrito en la celda, asi que el color solo ordena de menor a
 * mayor dentro de la metrica.
 */

import type { Figure } from '../Plot';
import { AXIS_TEXT, TITLE_TEXT, emptyStateAnnotation, mergeLayout } from '../theme';

export interface HeatmapInput {
  names: readonly string[];
  maeVals: readonly number[];
  r2Vals: readonly number[];
  mapeVals?: readonly number[];
  emptyMessage?: string;
}

/** Normaliza una fila a 0..1 para que el color sea comparable dentro de la metrica. */
function normalizeRow(values: readonly number[]): number[] {
  if (values.length === 0) return [];
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min;
  return values.map((value) => (span === 0 ? 0.5 : (value - min) / span));
}

export function buildMetricsHeatmap({
  names,
  maeVals,
  r2Vals,
  mapeVals,
  emptyMessage,
}: HeatmapInput): Figure {
  const isEmpty = names.length === 0;
  const rows = isEmpty ? [[0], [0]] : [[...maeVals], [...r2Vals], ...(mapeVals ? [[...mapeVals]] : [])];
  const yLabels = isEmpty
    ? ['Error medio', 'R²']
    : ['Error medio', 'R²', ...(mapeVals ? ['Error %'] : [])];
  const xLabels = isEmpty ? ['—'] : [...names];

  return {
    data: [
      {
        type: 'heatmap',
        z: rows.map(normalizeRow),
        x: xLabels,
        y: yLabels,
        // Rampa secuencial de un solo tono (indigo), claro → oscuro.
        colorscale: [
          [0.0, '#EEF2FF'],
          [0.35, '#C7D2FE'],
          [0.7, '#818CF8'],
          [1.0, '#4F46E5'],
        ],
        showscale: false,
        text: rows,
        texttemplate: isEmpty ? '' : '%{text:.2f}',
        textfont: { size: 12, color: TITLE_TEXT, family: 'Inter, sans-serif' },
        hovertemplate: '<b>%{x}</b><br>%{y}: <b>%{text:.3f}</b><extra></extra>',
        xgap: 2, // separacion por superficie, no por borde
        ygap: 2,
      },
    ],
    layout: mergeLayout({
      height: 220,
      margin: { l: 92, r: 20, t: 20, b: 40 },
      xaxis: { title: { text: '' }, tickfont: { size: 11, color: AXIS_TEXT }, side: 'bottom' },
      yaxis: { tickfont: { size: 11, color: AXIS_TEXT }, autorange: 'reversed' },
      ...(emptyMessage ? { annotations: [emptyStateAnnotation(emptyMessage)] } : {}),
    }),
  };
}
