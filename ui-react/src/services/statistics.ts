/** Posicion 0..1 de un valor dentro de un rango, recortada a los extremos. */
export const positionIn = (value: number, min: number, max: number): number =>
  max === min ? 0.5 : Math.min(1, Math.max(0, (value - min) / (max - min)));

/** Distancia reportada; no se atribuye normalidad ni una probabilidad. */
export function describeZ(z: number | null): string {
  return z === null || !Number.isFinite(z) ? 'sin referencia histórica' : `Distancia estandarizada reportada: ${z.toFixed(1)}; consultar método del servicio`;
}

/** Media, desviacion y error estandar de la media (para "±" honestos). */
export interface Summary {
  readonly n: number;
  readonly mean: number;
  readonly sd: number;
  readonly sem: number;
}

export function summarize(values: readonly number[]): Summary {
  const n = values.length;
  if (n === 0) return { n: 0, mean: 0, sd: 0, sem: 0 };
  const mean = values.reduce((a, b) => a + b, 0) / n;
  const variance = n < 2 ? 0 : values.reduce((acc, v) => acc + (v - mean) ** 2, 0) / (n - 1);
  const sd = Math.sqrt(variance);
  return { n, mean, sd, sem: n === 0 ? 0 : sd / Math.sqrt(n) };
}

/** Pendiente de la recta de minimos cuadrados: ¿mejora o empeora con el tiempo? */
export function trendSlope(values: readonly number[]): number {
  const n = values.length;
  if (n < 3) return 0;
  const meanX = (n - 1) / 2;
  const meanY = values.reduce((a, b) => a + b, 0) / n;
  let num = 0;
  let den = 0;
  values.forEach((y, x) => {
    num += (x - meanX) * (y - meanY);
    den += (x - meanX) ** 2;
  });
  return den === 0 ? 0 : num / den;
}
