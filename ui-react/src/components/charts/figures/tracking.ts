/**
 * Graficos del seguimiento de precision.
 *
 * Pocos y con proposito: cada figura responde una pregunta concreta del dia a
 * dia con pronosticos. Funciones puras (reciben listas, devuelven `Figure`).
 *
 * Reglas de marca aplicadas en todas: linea de 2px, marcador >=8px con anillo
 * de superficie, barras con extremo de dato redondeado, cero como hairline
 * solido, y color de serie solo en las marcas (nunca en el texto).
 */

import { fmt } from '@/core/format';
import type { Figure } from '../Plot';
import {
  AXIS_TEXT,
  SERIE_1,
  SERIE_2,
  SERIE_MUTED,
  SERIE_NEG,
  TITLE_TEXT,
  axes,
  chartTitle,
  emptyStateAnnotation,
  hexToRgb,
  horizontalLegend,
  mergeLayout,
  ringedMarker,
} from '../theme';

/** Media movil centrada con ventana `window` (`NaN` en los extremos sin datos). */
function movingAverage(values: readonly number[], window: number): number[] {

  return values.map((_, index) => {
    const segment = values.slice(Math.max(0, index - window + 1), index + 1);
    return segment.length ? segment.reduce((a, b) => a + b, 0) / segment.length : Number.NaN;
  });
}

/**
 * ¿Le atina el pronostico en el tiempo? Dos lineas: proyectado vs real.
 * El hover unificado muestra tambien el error absoluto (proyectado − real).
 */
export function buildPredVsRealLine(
  fechas: readonly string[],
  proyectado: readonly number[],
  real: readonly number[],
  emptyMessage?: string,
): Figure {
  const hasErrors = proyectado.length === real.length && proyectado.length > 0;
  const errors = hasErrors ? proyectado.map((p, i) => p - real[i]) : [];

  return {
    data: [
      {
        type: 'scatter',
        x: [...fechas],
        y: [...proyectado],
        mode: 'markers',
        name: 'Proyectado',
        line: { color: SERIE_1, width: 2, shape: 'linear' },
        marker: ringedMarker(SERIE_1, 8),
        customdata: hasErrors ? errors.map((error) => [error]) : undefined,
        hovertemplate:
          '%{x}<br>Proyectado: <b>%{y:.2f}</b> kg/jornal-h' +
          (hasErrors ? '<br>Error: <b>%{customdata[0]:+.2f}</b>' : '') +
          '<extra></extra>',
      },
      {
        type: 'scatter',
        x: [...fechas],
        y: [...real],
        mode: 'markers',
        name: 'Real',
        line: { color: SERIE_2, width: 2, dash: 'dash' },
        marker: {...ringedMarker(SERIE_2, 8), symbol: 'diamond'},
        hovertemplate: '%{x}<br>Real: <b>%{y:.2f}</b> kg/jornal-h<extra></extra>',
      },
    ],
    layout: mergeLayout(axes('', 'kg / jornal-hora'), {
      title: chartTitle('Proyectado vs real'),
      height: 340,
      hovermode: 'x unified',
      legend: horizontalLegend(),
      ...(emptyMessage ? { annotations: [emptyStateAnnotation(emptyMessage)] } : {}),
    }),
  };
}

/**
 * ¿Que tan preciso es? Paridad real (x) vs proyectado (y) con la recta y=x.
 *
 * Puntos sobre la diagonal = pronostico perfecto; dispersion = error. La banda
 * ±MAE muestra que tan lejos es "demasiado lejos" para este modelo.
 */
export function buildParityPlot(
  real: readonly number[],
  proyectado: readonly number[],
  emptyMessage?: string,
): Figure {
  const n = real.length;
  let r2: number | null = null;
  let mape: number | null = null;
  let mae = 0;
  let lo = 0;
  let hi = 1;

  if (n > 0) {
    const meanReal = real.reduce((a, b) => a + b, 0) / n;
    const ssTot = real.reduce((acc, value) => acc + (value - meanReal) ** 2, 0);
    const ssRes = real.reduce((acc, value, i) => acc + (value - proyectado[i]) ** 2, 0);
    r2 = n >= 2 && ssTot > 0 ? 1 - ssRes / ssTot : null;

    const pcts = real
      .map((value, i) => (value ? Math.abs(value - proyectado[i]) / value : null))
      .filter((value): value is number => value !== null);
    mape = pcts.length ? (pcts.reduce((a, b) => a + b, 0) / pcts.length) * 100 : null;
    mae = real.reduce((acc, value, i) => acc + Math.abs(value - proyectado[i]), 0) / n;
    lo = Math.min(...real, ...proyectado);
    hi = Math.max(...real, ...proyectado);
  }

  const customdata = real.map((value, i) => [
    proyectado[i] - value,
    value ? ((proyectado[i] - value) / value) * 100 : null,
  ]);

  const traces = [];
  if (n > 0 && mae > 0) {
    traces.push({
      type: 'scatter',
      x: [lo, hi, hi, lo, lo],
      y: [lo + mae, hi + mae, hi - mae, lo - mae, lo + mae],
      fill: 'toself',
      fillcolor: `rgba(${hexToRgb(SERIE_1)},0.07)`,
      line: { width: 0 },
      name: `Referencia descriptiva ±MAE (±${fmt(mae)})`,
      hoverinfo: 'skip',
      showlegend: true,
    });
  }
  traces.push(
    {
      type: 'scatter',
      x: [lo, hi],
      y: [lo, hi],
      mode: 'lines',
      name: 'Pronóstico perfecto',
      line: { color: SERIE_MUTED, width: 1.5 },
      hoverinfo: 'skip',
    },
    {
      type: 'scatter',
      x: [...real],
      y: [...proyectado],
      mode: 'markers',
      name: 'Cosechas',
      marker: ringedMarker(SERIE_1, 10),
      customdata,
      hovertemplate:
        'Real: <b>%{x:.2f}</b><br>' +
        'Proyectado: <b>%{y:.2f}</b><br>' +
        'Error: <b>%{customdata[0]:+.2f}</b> kg/jornal-h<extra></extra>',
    },
  );

  return {
    data: traces,
    layout: mergeLayout(axes('Real (kg/jornal-hora)', 'Proyectado (kg/jornal-hora)'), {
      title: chartTitle(`Paridad · R² ${fmt(r2)} · error ${fmt(mape, 1)}%`),
      height: 440,
      xaxis: {range: [lo - Math.max((hi-lo)*0.1,0.1), hi + Math.max((hi-lo)*0.1,0.1)]},
      yaxis: {range: [lo - Math.max((hi-lo)*0.1,0.1), hi + Math.max((hi-lo)*0.1,0.1)], scaleanchor: 'x', scaleratio: 1},
      legend: horizontalLegend(),
      ...(emptyMessage ? { annotations: [emptyStateAnnotation(emptyMessage)] } : {}),
    }),
  };
}

/**
 * ¿Esta sesgado / empeora? Barras de error (proyectado − real) con el par
 * divergente: por encima de cero el modelo SOBREESTIMA (riesgo de asignar
 * menos jornales de los necesarios), por debajo subestima.
 *
 * La media movil revela la tendencia sistematica que las barras sueltas ocultan.
 */
export function buildResidualBars(
  fechas: readonly string[],
  residuals: readonly number[],
  options: { emptyMessage?: string; rollingWindow?: number } = {},
): Figure {
  const traces: Record<string, unknown>[] = [
    {
      type: 'scatter',
      mode: 'markers',
      x: [...fechas],
      y: [...residuals],
      marker: {
        color: residuals.map((value) => (value > 0 ? SERIE_NEG : SERIE_1)),
        cornerradius: 4,
      },
      hovertemplate: '%{x}<br>Error: <b>%{y:+.2f}</b> kg/jornal-h<extra></extra>',
      name: 'Error por cosecha',
      showlegend: false,
    },
  ];

  const shapes: Record<string, unknown>[] = [
    { type: 'line', xref: 'paper', x0: 0, x1: 1, y0: 0, y1: 0, line: { color: AXIS_TEXT, width: 1 } },
  ];
  const annotations: Record<string, unknown>[] = [];
  let showLegend = false;

  if (residuals.length > 0) {
    const bias = residuals.reduce((a, b) => a + b, 0) / residuals.length;
    const sd = Math.sqrt(
      residuals.reduce((acc, value) => acc + (value - bias) ** 2, 0) / residuals.length,
    );

    shapes.push({
      type: 'rect',
      xref: 'paper',
      x0: 0,
      x1: 1,
      y0: bias - sd,
      y1: bias + sd,
      fillcolor: 'rgba(107,116,136,0.07)',
      line: { width: 0 },
      layer: 'below',
    });
    annotations.push({
      xref: 'paper',
      x: 1,
      y: bias,
      xanchor: 'right',
      yanchor: 'bottom',
      showarrow: false,
      text: `sesgo ${bias >= 0 ? '+' : ''}${fmt(bias)} · desvío ${fmt(sd)}`,
      font: { size: 10, color: AXIS_TEXT },
    });

    const window = options.rollingWindow ?? 0;
    if (window >= 3) {
      traces.push({
        type: 'scatter',
        x: [...fechas],
        y: movingAverage(residuals, window),
        mode: 'lines',
        name: `Media retrospectiva (${window} observaciones)`,
        line: { color: TITLE_TEXT, width: 2 },
        hovertemplate: '%{x}<br>Tendencia: <b>%{y:+.2f}</b><extra></extra>',
      });
      showLegend = true;
    }
  }

  if (options.emptyMessage) annotations.push(emptyStateAnnotation(options.emptyMessage));

  return {
    data: traces,
    layout: mergeLayout(axes('', 'Error (kg/jornal-hora)'), {
      title: chartTitle('Error por cosecha · arriba = sobreestima'),
      height: 340,
      shapes,
      annotations,
      showlegend: showLegend,
      ...(showLegend ? { legend: horizontalLegend() } : {}),
    }),
  };
}

/**
 * ¿Culpa de los datos o del modelo? Dispersion por cuadrantes.
 *
 * x = error atribuible a la proyeccion de KG/HA; y = error del modelo dado el
 * input real. Lejos del eje X → el dato de entrada fallo; lejos del eje Y → el
 * modelo fallo.
 */
export function buildDecompScatter(
  errData: readonly number[],
  errModel: readonly number[],
  labels: readonly string[],
  emptyMessage?: string,
): Figure {
  const shapes: Record<string, unknown>[] = [
    { type: 'line', xref: 'paper', x0: 0, x1: 1, y0: 0, y1: 0, line: { color: AXIS_TEXT, width: 1 } },
    { type: 'line', yref: 'paper', y0: 0, y1: 1, x0: 0, x1: 0, line: { color: AXIS_TEXT, width: 1 } },
  ];

  return {
    data: [
      {
        type: 'scatter',
        x: [...errData],
        y: [...errModel],
        mode: 'markers',
        text: [...labels],
        marker: ringedMarker(SERIE_1, 11),
        customdata: errData.map((value, index) => [value + errModel[index]]),
        hovertemplate:
          '<b>%{text}</b><br>' +
          'Cambio de predicción: <b>%{x:+.2f}</b><br>' +
          'Residuo con entradas disponibles: <b>%{y:+.2f}</b><br>' +
          'Error total: <b>%{customdata[0]:+.2f}</b> kg/jornal-h<extra></extra>',
      },
    ],
    layout: mergeLayout(
      axes('Cambio de predicción (kg/jornal-h)', 'Residuo con entradas disponibles (kg/jornal-h)'),
      {
        title: chartTitle('Sensibilidad retrospectiva; modelo actual'),
        height: 400,
        showlegend: false,
        shapes,
        ...(emptyMessage ? { annotations: [emptyStateAnnotation(emptyMessage)] } : {}),
      },
    ),
  };
}

/**
 * ¿Como cierra la semana? Barras agrupadas proyectado vs real por semana ISO.
 * La semana de mayor desvio se etiqueta (etiqueta directa selectiva, sin
 * dibujar bordes alrededor de la marca).
 */
export function buildWeeklyBars(
  weeks: readonly string[],
  proyectado: readonly number[],
  real: readonly number[],
  emptyMessage?: string,
): Figure {
  const pct = proyectado.map((value, index) =>
    real[index] ? ((value - real[index]) / real[index]) * 100 : null,
  );
  const worstIndex = pct.reduce<number>(
    (worst, value, index) =>
      value !== null && (worst === -1 || Math.abs(value) > Math.abs(pct[worst] ?? 0))
        ? index
        : worst,
    -1,
  );

  const annotations: Record<string, unknown>[] = [];
  if (worstIndex >= 0) {
    annotations.push({
      x: weeks[worstIndex],
      y: Math.max(proyectado[worstIndex], real[worstIndex]),
      yanchor: 'bottom',
      showarrow: false,
      text: `mayor desvío ${pct[worstIndex]! >= 0 ? '+' : ''}${fmt(pct[worstIndex], 1)}%`,
      font: { size: 10, color: AXIS_TEXT },
    });
  }
  if (emptyMessage) annotations.push(emptyStateAnnotation(emptyMessage));

  const series = (values: readonly number[], name: string, color: string) => ({
    type: 'bar',
    x: [...weeks],
    y: [...values],
    name,
    marker: { color, cornerradius: 4 },
    customdata: values.map((value, index) => [value, pct[index]]),
    hovertemplate:
      `<b>%{x}</b><br>${name}: <b>%{customdata[0]:.1f}</b><br>` +
      'Desvío: <b>%{customdata[1]:+.1f}%</b><extra></extra>',
  });

  return {
    data: [series(proyectado, 'Proyectado', SERIE_1), series(real, 'Real', SERIE_2)],
    layout: mergeLayout(axes('', 'Media kg/jornal-hora por observación'), {
      barmode: 'group',
      title: chartTitle('Productividad semanal media'),
      height: 340,
      legend: horizontalLegend(),
      annotations,
    }),
  };
}
