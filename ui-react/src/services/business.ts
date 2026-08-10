/**
 * Traduccion de la estadistica del modelo al lenguaje de la gerencia.
 *
 * El modelo predice **KG/JR_H** (kilos cosechados por jornal-hora). Un director
 * no decide con un MAE de 0.694: decide con "cuanta gente pongo y cuanto me
 * puedo equivocar". Este modulo es el unico lugar donde vive esa traduccion —
 * las paginas solo pintan lo que devuelve.
 *
 * Las tres lecturas que produce:
 *
 *   1. **Cuanto se desvia el plan.** Para cosechar T kilos hacen falta
 *      H = T / p jornal-horas, con p la productividad. Si se planifica con la
 *      predicha p̂, el desvio relativo de la dotacion es |p - p̂| / p̂ — a primer
 *      orden, el MAPE. Por eso el error porcentual del modelo se lee
 *      directamente como "el plan de dotacion se desvia ~X%".
 *   2. **Hacia donde se equivoca.** El sesgo tiene una consecuencia operativa
 *      asimetrica: si el modelo SOBREESTIMA la productividad, se asignan MENOS
 *      jornales de los necesarios y la cosecha no cierra a tiempo (riesgo de
 *      servicio); si la SUBESTIMA, sobra dotacion (riesgo de costo). No son
 *      igual de graves y la UI no los pinta igual.
 *   3. **Cuanto vale la evidencia.** Un MAPE calculado sobre 3 pares no es una
 *      medicion, es una anecdota. El nivel de confianza sale del numero de
 *      pares proyectado-real disponibles.
 *
 * Los umbrales de #1 son los mismos que usa `forecast_verdict` en el trainer y
 * el reporte gerencial de MLflow, para que las tres superficies digan lo mismo.
 */

import { fmt, fmtPct } from '@/core/format';

/** Horas de una jornada estandar de campo — convierte kg/jornal-hora a kg/jornal. */
export const JORNADA_HORAS = 8;

/** Error porcentual por debajo del cual el pronostico decide solo. */
export const MAPE_APTO = 10;
/** Por encima de este error el pronostico no alcanza para decidir sin criterio agronomico. */
export const MAPE_LIMITE = 20;

/** Pares proyectado-real a partir de los cuales la medicion es representativa. */
export const PARES_CONFIANZA_ALTA = 30;
export const PARES_CONFIANZA_MEDIA = 10;

export type ReadingStatus = 'ok' | 'warning' | 'alert' | 'unknown';
export type Confidence = 'alta' | 'media' | 'baja' | 'ninguna';
export type BiasDirection = 'sobreestima' | 'subestima' | 'equilibrado';

export interface AccuracyInput {
  /** Error porcentual absoluto medio (%). */
  readonly mape: number;
  /** Error absoluto medio en kg/jornal-hora. */
  readonly mae: number;
  /** Sesgo medio con signo (proyectado - real), kg/jornal-hora. */
  readonly bias: number;
  /** Pares proyectado-real usados en la medicion. */
  readonly n: number;
}

export interface AccuracyReading extends AccuracyInput {
  readonly status: ReadingStatus;
  /** Etiqueta corta del veredicto — mismo vocabulario que el reporte de MLflow. */
  readonly verdict: string;
  /** Frase de negocio que responde la pregunta de portada. */
  readonly headline: string;
  /** Consecuencia operativa concreta. */
  readonly detail: string;
  readonly confidence: Confidence;
  readonly confidenceNote: string;
  readonly direction: BiasDirection;
  /** Lectura del sesgo en terminos de riesgo operativo. */
  readonly directionNote: string;
  /** Desvio esperado de la dotacion planificada (%). */
  readonly planDeviationPct: number;
  /** Desvio tipico expresado por jornada completa (kg/jornal). */
  readonly kgPorJornal: number;
}

const VERDICT: Record<Exclude<ReadingStatus, 'unknown'>, string> = {
  ok: 'Apto para decidir',
  warning: 'Apto con monitoreo',
  alert: 'No apto para decidir solo',
};

/** Vacio explicito: no hay cosecha real cargada todavia. */
export const NO_ACCURACY: AccuracyReading = Object.freeze({
  mape: 0,
  mae: 0,
  bias: 0,
  n: 0,
  status: 'unknown',
  verdict: 'Sin medir',
  headline: 'Todavía no se puede medir si el pronóstico acierta',
  detail:
    'Hace falta cargar la cosecha real para compararla contra lo proyectado. ' +
    'Hasta entonces el sistema predice, pero nadie sabe con cuánto error.',
  confidence: 'ninguna',
  confidenceNote: 'Sin pares proyectado-real',
  direction: 'equilibrado',
  directionNote: '',
  planDeviationPct: 0,
  kgPorJornal: 0,
});

function readConfidence(n: number): { level: Confidence; note: string } {
  if (n === 0) return { level: 'ninguna', note: 'Sin pares proyectado-real' };
  if (n >= PARES_CONFIANZA_ALTA)
    return { level: 'alta', note: `Medido sobre ${n} cosechas comparadas` };
  if (n >= PARES_CONFIANZA_MEDIA)
    return {
      level: 'media',
      note: `Sólo ${n} cosechas comparadas — la cifra todavía puede moverse`,
    };
  return {
    level: 'baja',
    note: `Apenas ${n} cosecha(s) comparada(s) — tomarlo como indicio, no como medición`,
  };
}

/**
 * El sesgo importa por su DIRECCION, no por su magnitud: se considera relevante
 * cuando supera la mitad del error absoluto medio (por debajo, los desvios se
 * compensan y el modelo no tira sistematicamente para ningun lado).
 */
function readDirection(bias: number, mae: number): { direction: BiasDirection; note: string } {
  const material = Math.abs(bias) > Math.max(mae * 0.5, 1e-9);
  if (!material) {
    return {
      direction: 'equilibrado',
      note: 'Los desvíos se compensan: el modelo no tira sistemáticamente para ningún lado.',
    };
  }
  const magnitud = `${fmt(Math.abs(bias))} kg/jornal-hora`;
  return bias > 0
    ? {
        direction: 'sobreestima',
        note:
          `El modelo es optimista (${magnitud} de más): planificar con él asigna MENOS ` +
          'jornales de los necesarios. Riesgo de no cerrar la cosecha en fecha.',
      }
    : {
        direction: 'subestima',
        note:
          `El modelo es conservador (${magnitud} de menos): planificar con él asigna MÁS ` +
          'jornales de los necesarios. Riesgo de costo, no de incumplimiento.',
      };
}

/** Lectura completa de la precision en produccion. */
export function readAccuracy({ mape, mae, bias, n }: AccuracyInput): AccuracyReading {
  if (n === 0) return NO_ACCURACY;

  const status: Exclude<ReadingStatus, 'unknown'> =
    mape < MAPE_APTO ? 'ok' : mape < MAPE_LIMITE ? 'warning' : 'alert';
  const { level, note } = readConfidence(n);
  const { direction, note: directionNote } = readDirection(bias, mae);

  const headline =
    status === 'ok'
      ? `El plan de dotación se desvía ~${fmtPct(mape)}: el pronóstico alcanza para decidir.`
      : status === 'warning'
        ? `El plan de dotación se desvía ~${fmtPct(mape)}: útil para planificar, con revisión agronómica en las decisiones grandes.`
        : `El plan de dotación se desvía ~${fmtPct(mape)}: demasiado para decidir sólo con el modelo.`;

  const detail =
    `Desvío típico de ${fmt(mae)} kg por jornal-hora — ` +
    `${fmt(mae * JORNADA_HORAS)} kg por jornada de ${JORNADA_HORAS} h. ${directionNote}`;

  return {
    mape,
    mae,
    bias,
    n,
    status,
    verdict: VERDICT[status],
    headline,
    detail,
    confidence: level,
    confidenceNote: note,
    direction,
    directionNote,
    planDeviationPct: mape,
    kgPorJornal: mae * JORNADA_HORAS,
  };
}

/** Semaforo de una variedad por su error porcentual (mismo corte que el veredicto). */
export function riskLevel(mape: number): Exclude<ReadingStatus, 'unknown'> {
  return mape < MAPE_APTO ? 'ok' : mape < MAPE_LIMITE ? 'warning' : 'alert';
}

export interface QualityInput {
  /** Varianza explicada out-of-fold. */
  readonly r2: number;
  /** Error porcentual out-of-fold (%). */
  readonly mape: number;
  /** Error absoluto medio out-of-fold (kg/jornal-hora). */
  readonly mae: number;
}

export interface QualityReading {
  readonly status: Exclude<ReadingStatus, 'unknown'>;
  readonly verdict: string;
  /** Que significa el R2 en lenguaje de negocio. */
  readonly explained: string;
  /** Que significa el error en lenguaje de negocio. */
  readonly errorNote: string;
}

/**
 * Lectura de la calidad de un modelo entrenado (metricas OOF del registry).
 * Es la validacion del modelo, no la del pronostico en produccion: responde
 * "que tan bien aprendio", no "cuanto acerto la semana pasada".
 */
export function readQuality({ r2, mape, mae }: QualityInput): QualityReading {
  const status = riskLevel(mape);
  return {
    status,
    verdict: VERDICT[status],
    explained: `Explica el ${fmtPct(r2 * 100, 0)} de la variación de productividad entre cosechas.`,
    errorNote:
      `Se equivoca ${fmt(mae)} kg/jornal-hora en promedio ` +
      `(${fmt(mae * JORNADA_HORAS)} kg por jornada), un ${fmtPct(mape)} del valor real.`,
  };
}

/** Promedio simple; 0 para lista vacia. */
export const mean = (values: readonly number[]): number =>
  values.length === 0 ? 0 : values.reduce((acc, value) => acc + value, 0) / values.length;
