/**
 * Distribucion de la productividad predicha en un lote.
 *
 * Responde "¿que rango de kg/jornal-hora me esta prometiendo este lote?", que
 * es lo que se traduce en dotacion. Se muestran hasta 3 variedades con las
 * ranuras de serie validadas; el resto se pliega en "Otras variedades" en el
 * tono de contexto, en vez de generar colores nuevos que nadie puede distinguir.
 */

import { fmt } from '@/core/format';
import type { HistogramPoint } from '@/presenters/forecast';
import type { Figure } from '../Plot';
import {
  AXIS_TEXT,
  SERIE_1,
  SERIE_2,
  SERIE_3,
  SERIE_MUTED,
  emptyStateAnnotation,
  horizontalLegend,
  mergeLayout,
} from '../theme';

const SLOTS: readonly string[] = [SERIE_1, SERIE_2, SERIE_3];
const MAX_SERIES = SLOTS.length;

interface HistogramSeries {
  name: string;
  values: number[];
  color: string;
}

export function buildKghoraHistogram(
  points: readonly HistogramPoint[],
  emptyMessage?: string,
): Figure {
  const byVariety = new Map<string, number[]>();
  for (const point of points) {
    const bucket = byVariety.get(point.variedad);
    if (bucket) bucket.push(point.kghoraPred);
    else byVariety.set(point.variedad, [point.kghoraPred]);
  }

  // Las variedades con mas filas se quedan con las ranuras de color.
  const ordered = [...byVariety.entries()].sort((a, b) => b[1].length - a[1].length);
  const shown = ordered.slice(0, MAX_SERIES);
  const rest = ordered.slice(MAX_SERIES);

  const series: HistogramSeries[] = shown.map(([variedad, values], index) => ({
    name: variedad,
    values,
    color: SLOTS[index],
  }));
  if (rest.length > 0) {
    series.push({
      name: `Otras variedades (${rest.length})`,
      values: rest.flatMap(([, values]) => values),
      color: SERIE_MUTED,
    });
  }

  const data = series.map(({ name, values, color }) => {
    const meanValue = values.length ? values.reduce((a, b) => a + b, 0) / values.length : 0;
    return {
      type: 'histogram',
      x: values,
      nbinsx: 15,
      opacity: series.length > 1 ? 0.72 : 0.92,
      name,
      marker: { color },
      hovertemplate:
        `<b>${name}</b><br>` +
        'Productividad: %{x:.2f} kg/jornal-h<br>' +
        'Cosechas en el rango: <b>%{y}</b><br>' +
        `Media: <b>${fmt(meanValue)}</b><extra></extra>`,
    };
  });

  const message = emptyMessage ?? (points.length === 0 ? 'Sin predicciones para mostrar' : null);

  return {
    data,
    layout: mergeLayout({
      xaxis: {
        title: { text: 'Productividad predicha (kg/jornal-hora)', font: { size: 11, color: AXIS_TEXT } },
        gridcolor: '#ECEEF4',
        tickfont: { size: 10, color: AXIS_TEXT },
      },
      yaxis: {
        title: { text: 'Cosechas', font: { size: 11, color: AXIS_TEXT } },
        gridcolor: '#ECEEF4',
        tickfont: { size: 10, color: AXIS_TEXT },
      },
      barmode: 'overlay',
      bargap: 0.06,
      height: 320,
      margin: { l: 54, r: 20, t: 16, b: 44 },
      showlegend: data.length > 1,
      legend: horizontalLegend(),
      ...(message ? { annotations: [emptyStateAnnotation(message)] } : {}),
    }),
  };
}
