/**
 * Presenter de la **portada ejecutiva**.
 *
 * Responde, en este orden, las tres preguntas que trae un director:
 *
 *   1. ¿Puedo planificar con el pronostico? → `reading` (veredicto de negocio).
 *   2. ¿Donde esta el riesgo? → `risk` (variedades ordenadas por error).
 *   3. ¿Con que estoy trabajando? → `coverage` (modelos disponibles).
 *
 * Funciones puras: reciben lo que ya resolvieron los hooks y devuelven
 * view-models; ninguna decision de color vive aca (eso es del componente) y
 * ninguna traduccion a negocio tampoco (eso es de `services/business`).
 */

import type { AccuracyPoint, ServiceHealth, VarietyViewModel } from '@/schemas/models';
import { mean, readAccuracy, riskLevel, type AccuracyReading } from '@/services/business';

/* ─────────────────────────── Estado del sistema ───────────────────────── */

export interface SystemVM {
  readonly online: boolean;
  readonly mlflowOk: boolean;
  readonly dbOk: boolean;
  readonly total: number;
  readonly withModel: number;
  readonly coveragePct: number;
  readonly loaded: VarietyViewModel[];
}

export function buildSystemVM(
  health: ServiceHealth | null | undefined,
  varieties: readonly VarietyViewModel[],
): SystemVM {
  const loaded = varieties.filter((variety) => variety.modelLoaded);
  const total = varieties.length;
  return {
    online: Boolean(health?.isHealthy),
    mlflowOk: Boolean(health?.mlflowConnected),
    dbOk: Boolean(health?.databaseConnected),
    total,
    withModel: loaded.length,
    coveragePct: total === 0 ? 0 : (loaded.length / total) * 100,
    loaded,
  };
}

/* ────────────────────────── Precision en vivo ─────────────────────────── */

export interface TrendVM {
  readonly variety: string;
  readonly n: number;
  readonly fechas: string[];
  readonly pred: number[];
  readonly real: number[];
  readonly err: number[];
}

export interface VarietyRisk {
  readonly name: string;
  readonly mape: number;
  readonly n: number;
  readonly status: 'ok' | 'warning' | 'alert';
}

export interface AccuracyVM {
  readonly reading: AccuracyReading;
  readonly totalForecasts: number;
  readonly risk: VarietyRisk[];
  readonly trend: TrendVM | null;
}

function groupByVariety(points: readonly AccuracyPoint[]): Map<string, AccuracyPoint[]> {
  const byVariety = new Map<string, AccuracyPoint[]>();
  for (const point of points) {
    const bucket = byVariety.get(point.variety);
    if (bucket) bucket.push(point);
    else byVariety.set(point.variety, [point]);
  }
  return byVariety;
}

const absPctErrors = (points: readonly AccuracyPoint[]): number[] =>
  points.map((point) => point.absPctError).filter((value): value is number => value !== null);

/**
 * Precision medida con los pares proyectado-real ya cargados (sin dry-run).
 * El detalle de la tendencia se toma de la variedad con mas pares: es la que
 * mejor representa el comportamiento del sistema en la portada.
 */
export function buildAccuracyVM(
  totalForecasts: number,
  points: readonly AccuracyPoint[],
): AccuracyVM {
  const errors = points.map((point) => point.errorTotal);
  const reading = readAccuracy({
    mape: mean(absPctErrors(points)),
    mae: mean(errors.map(Math.abs)),
    bias: mean(errors),
    n: points.length,
  });

  if (points.length === 0) {
    return { reading, totalForecasts, risk: [], trend: null };
  }

  const byVariety = groupByVariety(points);

  const risk: VarietyRisk[] = [...byVariety.entries()]
    .map(([name, bucket]) => {
      const mape = mean(absPctErrors(bucket));
      return { name, mape, n: bucket.length, status: riskLevel(mape) };
    })
    .sort((a, b) => b.mape - a.mape);

  const [variety, bucket] = [...byVariety.entries()].reduce((best, current) =>
    current[1].length > best[1].length ? current : best,
  );
  const sorted = [...bucket].sort((a, b) => a.fecha.localeCompare(b.fecha));

  return {
    reading,
    totalForecasts,
    risk,
    trend: {
      variety,
      n: sorted.length,
      fechas: sorted.map((point) => point.fecha),
      pred: sorted.map((point) => point.predOriginal),
      real: sorted.map((point) => point.real),
      err: sorted.map((point) => point.errorTotal),
    },
  };
}

/* ─────────────────────────── Calidad de modelos ───────────────────────── */

export interface QualityVM {
  readonly hasModels: boolean;
  readonly nLoaded: number;
  readonly avgMape: number;
  readonly avgR2: number;
  readonly avgMae: number;
  readonly worst: { name: string; mape: number } | null;
  readonly best: { name: string; mape: number } | null;
}

const EMPTY_QUALITY: QualityVM = {
  hasModels: false,
  nLoaded: 0,
  avgMape: 0,
  avgR2: 0,
  avgMae: 0,
  worst: null,
  best: null,
};

/** Calidad declarada por los modelos entrenados (metricas OOF del registry). */
export function buildQualityVM(loaded: readonly VarietyViewModel[]): QualityVM {
  if (loaded.length === 0) return EMPTY_QUALITY;

  const worst = loaded.reduce((acc, current) => (current.mape > acc.mape ? current : acc));
  const best = loaded.reduce((acc, current) => (current.mape < acc.mape ? current : acc));

  return {
    hasModels: true,
    nLoaded: loaded.length,
    avgMape: mean(loaded.map((variety) => variety.mape)),
    avgR2: mean(loaded.map((variety) => variety.r2)),
    avgMae: mean(loaded.map((variety) => variety.mae)),
    worst: { name: worst.name, mape: worst.mape },
    best: { name: best.name, mape: best.mape },
  };
}
