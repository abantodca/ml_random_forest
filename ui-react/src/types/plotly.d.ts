/**
 * Superficie minima de `plotly.js-dist-min` — solo lo que usa la app.
 *
 * Se declara aca en vez de depender de `@types/plotly.js` (paquete enorme y
 * frecuentemente desfasado): las trazas se describen con `PlotlyTrace`, un
 * diccionario laxo, y la forma correcta la garantizan los builders puros de
 * `src/components/charts/figures/*`.
 */
declare module 'plotly.js-dist-min' {
  export type PlotlyTrace = Record<string, unknown>;
  export type PlotlyLayout = Record<string, unknown>;
  export type PlotlyConfig = Record<string, unknown>;

  export function newPlot(
    root: HTMLElement,
    data: PlotlyTrace[],
    layout?: PlotlyLayout,
    config?: PlotlyConfig,
  ): Promise<HTMLElement>;

  export function react(
    root: HTMLElement,
    data: PlotlyTrace[],
    layout?: PlotlyLayout,
    config?: PlotlyConfig,
  ): Promise<HTMLElement>;

  export function register(module: Record<string, unknown>): void;

  export function purge(root: HTMLElement): void;
}
