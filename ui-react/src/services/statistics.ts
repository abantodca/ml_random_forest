/**
 * Utilidades estadisticas de la interfaz.
 *
 * Todo lo que se muestra como "rango", "intervalo" o "percentil" sale de aca y
 * lleva escrito su supuesto: un numero con banda que nadie puede auditar es
 * peor que un numero solo.
 */

/**
 * Factor que convierte error absoluto medio en desviacion tipica **bajo
 * normalidad**: para una normal centrada, E|X| = sigma * sqrt(2/pi), de donde
 * sigma = MAE / 0.7979 = 1.2533 * MAE.
 *
 * Es una aproximacion, no una medicion: el residuo real puede ser asimetrico o
 * de colas pesadas. Por eso la UI etiqueta el intervalo como "aproximado" y
 * nombra el supuesto donde se muestra.
 */
export const MAE_TO_SIGMA = 1.2533;

/** Cuantil normal estandar para los niveles que usa la interfaz. */
const Z = { 0.5: 0.6745, 0.8: 1.2816, 0.95: 1.96 } as const;

export type IntervalLevel = keyof typeof Z;

export interface PredictionInterval {
  readonly point: number;
  readonly lower: number;
  readonly upper: number;
  readonly halfWidth: number;
  readonly level: IntervalLevel;
  /** Supuesto explicito, para mostrarlo junto al intervalo. */
  readonly assumption: string;
}

/**
 * Intervalo de prediccion alrededor de un pronostico puntual, derivado del
 * error de validacion del modelo (MAE out-of-fold).
 *
 * No es un intervalo bayesiano ni un quantile regression: es la dispersion
 * historica del error del modelo proyectada sobre esta prediccion.
 */
export function predictionInterval(
  point: number,
  mae: number,
  level: IntervalLevel = 0.8,
): PredictionInterval {
  const sigma = mae * MAE_TO_SIGMA;
  const halfWidth = Z[level] * sigma;
  return {
    point,
    lower: Math.max(0, point - halfWidth),
    upper: point + halfWidth,
    halfWidth,
    level,
    assumption: `Banda del ${Math.round(level * 100)}% derivada del error de validación (MAE ${mae.toFixed(2)}), asumiendo error simétrico.`,
  };
}

/** Posicion 0..1 de un valor dentro de un rango, recortada a los extremos. */
export const positionIn = (value: number, min: number, max: number): number =>
  max === min ? 0.5 : Math.min(1, Math.max(0, (value - min) / (max - min)));

/**
 * Lectura de un z-score en lenguaje llano. El corte en 2σ no es arbitrario:
 * bajo normalidad deja fuera al 5% de las observaciones, que es el mismo
 * criterio con el que el backend marca `alert`.
 */
export function describeZ(z: number | null): string {
  if (z === null || !Number.isFinite(z)) return 'sin referencia histórica';
  const abs = Math.abs(z);
  const dir = z > 0 ? 'por encima' : 'por debajo';
  if (abs < 1) return `dentro de lo habitual (${z.toFixed(1)}σ)`;
  if (abs < 2) return `${abs.toFixed(1)}σ ${dir} de lo habitual`;
  if (abs < 4) return `${abs.toFixed(1)}σ ${dir}: inusual`;
  return `${abs.toFixed(0)}σ ${dir}: fuera de todo lo visto`;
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
