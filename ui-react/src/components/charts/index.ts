/**
 * Barrel de graficos.
 *
 * Tres niveles, de menor a mayor superficie:
 *   - `micro.tsx`  — bala, sparkline, intervalo y dumbbell en HTML/SVG.
 *   - `figures/*`  — figuras analiticas de Plotly.
 *   - `Plot`       — el envoltorio que las monta.
 *
 * Los medidores de aguja ya no existen: un ratio contra un limite se lee mejor
 * en una barra de bala que en un gauge que gasta media pantalla.
 */

export { Plot, type Figure } from './Plot';
export { Bullet, Dumbbell, FigureNote, IntervalBar, Sparkline, type BulletBand } from './micro';
export {
  buildBaselineBox,
  buildResidualBox,
  buildResidualHistogram,
  type GroupedResiduals,
} from './figures/distribution';
export { buildKghoraHistogram } from './figures/histogram';
export { buildMetricsHeatmap } from './figures/models';
export {
  buildDecompScatter,
  buildParityPlot,
  buildPredVsRealLine,
  buildResidualBars,
  buildWeeklyBars,
} from './figures/tracking';
