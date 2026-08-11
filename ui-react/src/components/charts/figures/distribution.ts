/**
 * Figuras de distribucion — el sustento estadistico del modelo. Tres preguntas
 * que no contesta un promedio:
 *
 *   1. ¿Lo que mando a predecir se parece al entrenamiento? → `buildBaselineBox`.
 *   2. ¿Como se reparte el error (centrado, sesgado, con cola)? → `buildResidualHistogram`.
 *   3. ¿Hay un fundo/formato que arrastra al resto? → `buildResidualBox`.
 */

import { fmt, fmtGrouped } from '@/core/format';
import type { DriftPerFeature } from '@/schemas/models';
import type { Figure } from '../Plot';
import {
  AXIS_TEXT,
  SERIE_1,
  SERIE_2,
  SERIE_MUTED,
  SERIE_NEG,
  axes,
  chartTitle,
  emptyStateAnnotation,
  hexToRgb,
  horizontalLegend,
  mergeLayout,
  ringedMarker,
} from '../theme';

/* ───────────────── 1. Entradas contra su distribucion historica ────────── */

/**
 * Caja y bigotes por variable de entrada, con el valor enviado encima.
 *
 * Usa los estadisticos precalculados del backend (mediana, IQR, p05, p95) en vez
 * de mandar 8.000 puntos al navegador. Como las variables viven en escalas
 * incompatibles (KG/HA en miles, DPC en decenas), todo se estandariza a
 * `(x - mediana) / IQR`: cada caja ocupa [-0.5, +0.5] y lo comparable pasa a ser
 * cuan lejos cae el valor enviado.
 *
 * Supuesto: sin Q1/Q3 por separado, la caja se asume simetrica.
 */
export function buildBaselineBox(features: readonly DriftPerFeature[]): Figure | null {
  const numeric = features.filter(
    (feature) =>
      feature.baselineMedian !== null && feature.baselineIqr !== null && feature.baselineIqr > 0,
  );
  if (numeric.length === 0) return null;

  const names = numeric.map((feature) => feature.feature);
  const std = (feature: DriftPerFeature, value: number) =>
    (value - (feature.baselineMedian as number)) / (feature.baselineIqr as number);

  const lower = numeric.map((f) => (f.baselineP05 !== null ? std(f, f.baselineP05) : -1.5));
  const upper = numeric.map((f) => (f.baselineP95 !== null ? std(f, f.baselineP95) : 1.5));

  const sent = numeric.map((f) => (f.value !== null ? std(f, f.value) : null));
  const sentCustom = numeric.map((f) => [
    f.value !== null ? fmtGrouped(f.value, 2) : 'no enviado',
    f.baselineMedian !== null ? fmtGrouped(f.baselineMedian, 2) : '—',
    f.baselineP05 !== null ? fmtGrouped(f.baselineP05, 2) : '—',
    f.baselineP95 !== null ? fmtGrouped(f.baselineP95, 2) : '—',
    f.zScore !== null ? fmt(f.zScore, 1) : '—',
  ]);

  const outOfRange = numeric.map((f) => f.status === 'alert');

  return {
    data: [
      {
        type: 'box',
        y: names,
        orientation: 'h',
        // Estadisticos precalculados: no se envian las observaciones crudas.
        q1: numeric.map(() => -0.5),
        median: numeric.map(() => 0),
        q3: numeric.map(() => 0.5),
        lowerfence: lower,
        upperfence: upper,
        name: 'Rango histórico',
        marker: { color: SERIE_MUTED },
        fillcolor: `rgba(${hexToRgb(SERIE_MUTED)},0.22)`,
        line: { color: SERIE_MUTED, width: 1.5 },
        hoverinfo: 'skip',
        showlegend: true,
      },
      {
        type: 'scatter',
        x: sent,
        y: names,
        mode: 'markers',
        name: 'Valor enviado',
        marker: {
          size: 13,
          symbol: 'diamond',
          color: outOfRange.map((bad) => (bad ? SERIE_NEG : SERIE_1)),
          line: { width: 2, color: '#FFFFFF' },
        },
        customdata: sentCustom,
        hovertemplate:
          '<b>%{y}</b><br>' +
          'Enviado: <b>%{customdata[0]}</b><br>' +
          'Mediana histórica: %{customdata[1]}<br>' +
          'Rango habitual (p05–p95): %{customdata[2]} a %{customdata[3]}<br>' +
          'Desvíos: <b>%{customdata[4]}σ</b><extra></extra>',
      },
    ],
    layout: mergeLayout(axes('Desvío respecto de la mediana histórica (en IQR)', ''), {
      title: chartTitle('¿Los datos enviados se parecen a los del entrenamiento?'),
      height: Math.max(220, 60 + names.length * 42),
      margin: { l: 110, r: 24, t: 46, b: 46 },
      legend: horizontalLegend(),
      shapes: [
        {
          type: 'line',
          yref: 'paper',
          y0: 0,
          y1: 1,
          x0: 0,
          x1: 0,
          line: { color: AXIS_TEXT, width: 1 },
        },
      ],
    }),
  };
}

/* ─────────────────────── 2. Distribucion del error ─────────────────────── */

/**
 * Histograma de residuos (proyectado − real) con cero y media marcados: muestra
 * si el modelo esta centrado y si tiene cola, dos cosas que el MAE esconde.
 */
export function buildResidualHistogram(residuals: readonly number[]): Figure {
  const n = residuals.length;
  const mean = n === 0 ? 0 : residuals.reduce((a, b) => a + b, 0) / n;

  return {
    data: [
      {
        type: 'histogram',
        x: [...residuals],
        nbinsx: Math.min(24, Math.max(6, Math.ceil(Math.sqrt(n) * 1.5))),
        marker: { color: `rgba(${hexToRgb(SERIE_1)},0.75)` },
        name: 'Cosechas',
        hovertemplate: 'Error entre %{x}<br>Cosechas: <b>%{y}</b><extra></extra>',
      },
    ],
    layout: mergeLayout(axes('Error (kg/jornal-hora)', 'Cosechas'), {
      title: chartTitle('Cómo se reparte el error'),
      height: 300,
      showlegend: false,
      shapes: [
        {
          type: 'line',
          yref: 'paper',
          y0: 0,
          y1: 1,
          x0: 0,
          x1: 0,
          line: { color: AXIS_TEXT, width: 1 },
        },
        {
          type: 'line',
          yref: 'paper',
          y0: 0,
          y1: 1,
          x0: mean,
          x1: mean,
          line: { color: SERIE_NEG, width: 2 },
        },
      ],
      annotations:
        n === 0
          ? [emptyStateAnnotation('Sin cosechas comparadas')]
          : [
              {
                x: mean,
                yref: 'paper',
                y: 1,
                yanchor: 'bottom',
                showarrow: false,
                text: `sesgo medio ${mean >= 0 ? '+' : ''}${fmt(mean)}`,
                font: { size: 10, color: SERIE_NEG },
              },
            ],
    }),
  };
}

/* ────────────────── 3. Error por grupo (donde duele mas) ───────────────── */

export interface GroupedResiduals {
  readonly group: string;
  readonly values: number[];
}

/**
 * Caja y bigotes del error por grupo (fundo, formato o variedad) con los puntos
 * encima: un promedio esconde que un solo grupo arrastre al resto. La caja da la
 * dispersion; los puntos, cuantas cosechas la sostienen.
 */
export function buildResidualBox(groups: readonly GroupedResiduals[], groupLabel: string): Figure {
  const data = groups.map((group, index) => ({
    type: 'box',
    x: group.values,
    name: group.group,
    orientation: 'h',
    boxpoints: 'all',
    jitter: 0.4,
    pointpos: 0,
    marker: { ...ringedMarker(index % 2 === 0 ? SERIE_1 : SERIE_2, 7), opacity: 0.85 },
    fillcolor: `rgba(${hexToRgb(index % 2 === 0 ? SERIE_1 : SERIE_2)},0.12)`,
    line: { color: index % 2 === 0 ? SERIE_1 : SERIE_2, width: 1.5 },
    hovertemplate: `<b>%{y}</b><br>Error: <b>%{x:+.2f}</b> kg/jornal-h<extra></extra>`,
    showlegend: false,
  }));

  return {
    data,
    layout: mergeLayout(axes('Error (kg/jornal-hora)', ''), {
      title: chartTitle(`Error por ${groupLabel}`),
      height: Math.max(240, 70 + groups.length * 54),
      margin: { l: 110, r: 24, t: 46, b: 46 },
      shapes: [
        {
          type: 'line',
          yref: 'paper',
          y0: 0,
          y1: 1,
          x0: 0,
          x1: 0,
          line: { color: AXIS_TEXT, width: 1 },
        },
      ],
      annotations: groups.length === 0 ? [emptyStateAnnotation('Sin datos por grupo')] : [],
    }),
  };
}
