/**
 * Presenter de **Seguimiento / Precision**.
 *
 * Agrega los pares proyectado↔real (`AccuracyPoint`) en los view-models de la
 * pagina: KPIs + veredicto, diagnostico datos-vs-modelo, series de graficos,
 * cierre semanal y tabla de detalle. Tambien expone los helpers puros de
 * filtrado y de la grilla de datos reales.
 */

import type { Variant } from '@/core/constants';
import { fmtPctSigned, isoDate, isoWeek, round } from '@/core/format';
import type { AccuracyPoint, HistoricalObservation } from '@/schemas/models';
import { mean, meanAvailable, readAccuracy, type AccuracyReading } from '@/services/business';
import { nextRowId, type RealRow } from '@/services/gridSchema';
import { weeklyAggregate } from '@/services/trackingService';

/* ─────────────────────────────── Filtros ──────────────────────────────── */

export interface FilterOptions {
  fundos: string[];
  weeks: string[];
}

/** Valores unicos de FUNDO y SEMANA ISO presentes en los puntos. */
export function filterOptions(points: readonly AccuracyPoint[]): FilterOptions {
  const fundos = [...new Set(points.map((p) => p.fundo))].sort((a, b) => a.localeCompare(b));
  const weeks = [...new Set(points.map((p) => isoWeek(p.fecha)))].sort((a, b) => a.localeCompare(b));
  return { fundos, weeks };
}

export const applyFilters = (
  points: readonly AccuracyPoint[],
  selectedFundos: readonly string[],
  selectedWeeks: readonly string[],
): AccuracyPoint[] =>
  points.filter(
    (p) => selectedFundos.includes(p.fundo) && selectedWeeks.includes(isoWeek(p.fecha)),
  );

/* ───────────────────────────── Grilla de reales ───────────────────────── */

export const realGridFromHistory = (observations: readonly HistoricalObservation[]): RealRow[] =>
  observations.map((obs) => ({
    rowId: nextRowId(),
    FUNDO: obs.fundo,
    FORMATO: obs.formato,
    FECHA: isoDate(obs.fecha),
    'KG/HA': obs.kgHa,
    'KG/JR_H': obs.kgJrH,
    DPC: obs.dpc,
    '%INDUS': obs.indusPct,
    'P/BAYA': obs.pBaya,
    HA: obs.ha,
    DIA_COSECHA: obs.diaCosecha,
  }));

/* ──────────────────────────────── KPIs ────────────────────────────────── */

export interface KpiVM {
  nPoints: number;
  hasMape: boolean;
  /** Lectura de negocio (veredicto, direccion del riesgo, confianza). */
  reading: AccuracyReading;
}

/**
 * KPIs de la pagina. La estadistica se calcula aca; su interpretacion la hace
 * `services/business`, para que Seguimiento y la portada digan exactamente lo
 * mismo con los mismos umbrales.
 */
export function buildKpiVM(points: readonly AccuracyPoint[]): KpiVM {
  const errors = points.map((p) => p.errorTotal);
  const mapes = points.map((p) => p.absPctError).filter((v): v is number => v !== null);

  return {
    nPoints: points.length,
    hasMape: mapes.length > 0,
    reading: readAccuracy({
      mape: meanAvailable(mapes),
      nMape: mapes.length,
      mae: mean(errors.map(Math.abs)),
      bias: mean(errors),
      n: points.length,
    }),
  };
}

/* ──────────────────── Diagnostico: datos vs modelo ────────────────────── */

export interface DecompVM {
  available: boolean;
  meanData: number;
  meanModel: number;
  predominant: 'data' | 'model';
  dataVariant: Variant;
  modelVariant: Variant;
}

export function buildDecompVM(points: readonly AccuracyPoint[]): DecompVM {
  const decomposed = points.filter((p) => p.predOnReal !== null);
  if (decomposed.length === 0) {
    return {
      available: false,
      meanData: 0,
      meanModel: 0,
      predominant: 'data',
      dataVariant: 'primary',
      modelVariant: 'primary',
    };
  }
  const meanData = mean(decomposed.map((p) => Math.abs(p.errorData as number)));
  const meanModel = mean(decomposed.map((p) => Math.abs(p.errorModel as number)));
  const dataPredominates = meanData > meanModel;

  return {
    available: true,
    meanData,
    meanModel,
    predominant: dataPredominates ? 'data' : 'model',
    dataVariant: dataPredominates ? 'warning' : 'primary',
    modelVariant: dataPredominates ? 'primary' : 'warning',
  };
}

/* ─────────────────────────────── Graficos ─────────────────────────────── */

export interface ChartsVM {
  fechas: string[];
  pred: number[];
  real: number[];
  err: number[];
  hasDecomp: boolean;
  decompData: number[];
  decompModel: number[];
  decompLabels: string[];
}

export function buildChartsVM(points: readonly AccuracyPoint[]): ChartsVM {
  const decomposed = points.filter((p) => p.predOnReal !== null);
  return {
    fechas: points.map((p) => p.fecha),
    pred: points.map((p) => p.predOriginal),
    real: points.map((p) => p.real),
    err: points.map((p) => p.errorTotal),
    hasDecomp: decomposed.length > 0,
    decompData: decomposed.map((p) => p.errorData as number),
    decompModel: decomposed.map((p) => p.errorModel as number),
    decompLabels: decomposed.map((p) => `${p.fecha} · ${p.fundo}`),
  };
}

/* ───────────────────────────── Cierre semanal ─────────────────────────── */

export interface WeeklyTableRow {
  semaforo: string;
  semana: string;
  proyectado: number;
  real: number;
  cumplimiento: string;
  puntos: number;
}

export interface WeeklyVM {
  hasWeeks: boolean;
  weeks: string[];
  projSums: number[];
  realSums: number[];
  tableRows: WeeklyTableRow[];
  cumplimiento: number | null;
  cumplVariant: Variant;
  mejorWeek: string;
  mejorPct: number;
  mejorN: number;
  peorWeek: string;
  peorPct: number;
  peorN: number;
}

/** Estado de la semana por su desvio; texto, no color: la tabla lo lee igual. */
const weeklySemaforo = (pctDiff: number | null): string => {
  if (pctDiff === null) return '—';
  const absPct = Math.abs(pctDiff);
  return absPct <= 10 ? 'En línea' : absPct <= 20 ? 'Atención' : 'Desviada';
};

export function buildWeeklyVM(points: readonly AccuracyPoint[]): WeeklyVM {
  const weeks = weeklyAggregate(points);
  const empty: WeeklyVM = {
    hasWeeks: false,
    weeks: [],
    projSums: [],
    realSums: [],
    tableRows: [],
    cumplimiento: null,
    cumplVariant: 'success',
    mejorWeek: '',
    mejorPct: 0,
    mejorN: 0,
    peorWeek: '',
    peorPct: 0,
    peorN: 0,
  };
  if (weeks.length === 0) return empty;

  const base: WeeklyVM = {
    ...empty,
    hasWeeks: true,
    weeks: weeks.map((w) => w.week),
    projSums: weeks.map((w) => w.projSum),
    realSums: weeks.map((w) => w.realSum),
    tableRows: weeks.map((w) => ({
      semaforo: weeklySemaforo(w.pctDiff),
      semana: w.week,
      proyectado: round(w.projSum, 1),
      real: round(w.realSum, 1),
      cumplimiento: fmtPctSigned(w.pctDiff),
      puntos: w.n,
    })),
  };

  const withDiff = weeks.filter((w) => w.pctDiff !== null);
  if (withDiff.length === 0) return base;

  const totalProj = weeks.reduce((acc, w) => acc + w.projSum * w.n, 0);
  const totalReal = weeks.reduce((acc, w) => acc + w.realSum * w.n, 0);
  const cumplimiento = totalProj ? (totalReal / totalProj) * 100 : null;
  const mejor = withDiff.reduce((best, w) =>
    Math.abs(w.pctDiff as number) < Math.abs(best.pctDiff as number) ? w : best,
  );
  const peor = withDiff.reduce((worst, w) =>
    Math.abs(w.pctDiff as number) > Math.abs(worst.pctDiff as number) ? w : worst,
  );

  return {
    ...base,
    cumplimiento,
    cumplVariant: cumplimiento !== null && Math.abs(100 - cumplimiento) < 10 ? 'success' : 'warning',
    mejorWeek: mejor.week,
    mejorPct: mejor.pctDiff as number,
    mejorN: mejor.n,
    peorWeek: peor.week,
    peorPct: peor.pctDiff as number,
    peorN: peor.n,
  };
}

/* ─────────────────────────────── Detalle ──────────────────────────────── */

export interface DetailRow {
  fecha: string;
  fundo: string;
  formato: string;
  proyectado: number;
  real: number;
  error: number;
  errorPct: number | null;
  errDatos: number | null;
  errModelo: number | null;
}

export const buildTableRows = (points: readonly AccuracyPoint[]): DetailRow[] =>
  points.map((p) => ({
    fecha: p.fecha,
    fundo: p.fundo,
    formato: p.formato,
    proyectado: round(p.predOriginal, 2),
    real: round(p.real, 2),
    error: round(p.errorTotal, 2),
    errorPct: p.absPctError === null ? null : round(p.absPctError, 1),
    errDatos: p.errorData === null ? null : round(p.errorData, 2),
    errModelo: p.errorModel === null ? null : round(p.errorModel, 2),
  }));

/** `true` si algun punto trae descomposicion (define si se muestran esas columnas). */
export const hasDecomposition = (points: readonly AccuracyPoint[]): boolean =>
  points.some((p) => p.predOnReal !== null);
