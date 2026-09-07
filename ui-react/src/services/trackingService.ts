/**
 * Caso de uso: seguimiento de precision de los pronosticos.
 *
 * Empareja lo PROYECTADO (pronosticos almacenados) con lo REAL (observaciones
 * historicas) por `(fundo, formato, fecha)` y, opcionalmente, descompone el
 * error re-prediciendo sobre el KG/HA real (dry-run, sin persistir).
 */

import * as endpoints from '@/client/endpoints';
import { http, timeouts, XLSX_MIME } from '@/client/httpClient';
import { API_BATCH_MAX_ROWS } from '@/core/constants';
import { errorMessage, isApiError } from '@/core/errors';
import { isoDate, isoWeek } from '@/core/format';
import { logger } from '@/core/logger';
import { chunk } from '@/lib/concurrency';
import { writeXlsx } from '@/lib/spreadsheet';
import {
  buildAccuracyPoint,
  buildWeekAggregate,
  parseHistoricalObservation,
  type AccuracyPoint,
  type ForecastRecord,
  type HistoricalObservation,
  type WeekAggregate,
} from '@/schemas/models';
import { listForecasts, predictBatchDry } from './forecastService';
import { REAL_COLUMNS, type RealRow } from './gridSchema';
import { buildForecastPayload, type ApiPayload } from './payloadBuilder';

export interface UploadRealResult {
  inserted: number;
  skippedInvalidRows: number;
  message: string;
}

export async function listHistory(
  variety: string,
  limit = 5000,
  signal?: AbortSignal,
): Promise<HistoricalObservation[]> {
  const rows: HistoricalObservation[] = [];
  const seen = new Set<number>();
  for (let offset = 0; ; ) {
    const data = await http.get<Record<string, unknown>>(endpoints.historyList(variety), {
      timeout: timeouts.read, params: { limit, offset }, signal,
    });
    const items = Array.isArray(data.items) ? data.items.map(parseHistoricalObservation) : [];
    if (items.some(item => seen.has(item.id))) throw new Error('El historial cambió durante la paginación. Actualice la consulta.');
    items.forEach(item => seen.add(item.id));
    rows.push(...items);
    const total = typeof data.total === 'number' ? data.total : null;
    if (total !== null ? rows.length >= total : items.length < limit) return rows;
    if (!items.length) throw new Error('Historial incompleto: no se pudo cargar la siguiente página.');
    offset += items.length;
  }
}

/**
 * Sube el Excel de datos REALES (mismas columnas del pronostico + KG/JR_H).
 * `replace=true` reemplaza el historial de la variedad.
 */
export async function uploadRealExcel(
  variety: string,
  file: Blob,
  filename: string,
  replace = true,
): Promise<UploadRealResult> {
  const data = await http.postFile<Record<string, unknown>>(
    endpoints.historyUpload(variety),
    file,
    filename,
    { timeout: timeouts.batch, params: { replace } },
  );
  return {
    inserted: Number(data.inserted ?? 0),
    skippedInvalidRows: Number(data.skipped_invalid_rows ?? 0),
    message: String(data.message ?? ''),
  };
}

/** Borra TODOS los datos reales de la variedad. Devuelve cuantos borro. */
export async function deleteHistory(variety: string): Promise<number> {
  const data = await http.delete<Record<string, unknown>>(endpoints.historyList(variety), {
    timeout: timeouts.write,
  });
  return Number(data.deleted ?? 0);
}

/**
 * Reemplaza TODO el real de la variedad con las filas editadas.
 *
 * Reconstruye el Excel desde la grilla y lo sube con `replace=true`: el backend
 * no tiene PATCH por fila, editar = reemplazar el set completo.
 */
export async function replaceRealFromRows(
  variety: string,
  rows: readonly RealRow[],
): Promise<UploadRealResult> {
  const blob = await writeXlsx(
    'reales',
    REAL_COLUMNS,
    rows.map((row) => ({
      FUNDO: row.FUNDO,
      FORMATO: row.FORMATO,
      FECHA: row.FECHA,
      'KG/HA': row['KG/HA'],
      'KG/JR_H': row['KG/JR_H'],
      DPC: row.DPC,
      '%INDUS': row['%INDUS'],
      'P/BAYA': row['P/BAYA'],
      HA: row.HA,
      DIA_COSECHA: row.DIA_COSECHA,
    })),
  );
  return uploadRealExcel(variety, blob.slice(0, blob.size, XLSX_MIME), 'reales_editado.xlsx', true);
}

export interface BuildAccuracyOptions {
  dateFrom?: string | null;
  dateTo?: string | null;
  limit?: number;
  withDecomposition?: boolean;
  signal?: AbortSignal;
}

/**
 * Pares (proyectado, real) ordenados por fecha.
 *
 * Solo incluye claves `(fundo, formato, fecha)` que existen en AMBOS lados. Si
 * hay varios pronosticos para la misma clave, gana el mas reciente
 * (`createdAt`). La descomposicion se calcula en lotes para separar error de
 * datos vs error de modelo sin una llamada por punto.
 */
export interface AccuracyReport {
  points: AccuracyPoint[];
  forecasts: number;
  eligible: number;
  excluded: number;
  matched: number;
  history: number;
  ambiguous: number;
}

/** Conservative cut: issued and last updated before target calendar day.
 * Date-only comparison deliberately avoids inventing a timezone or shift hour.
 */
export function isProspective(f: ForecastRecord): boolean {
  return /^\d{4}-\d{2}-\d{2}/.test(f.createdAt) &&
    /^\d{4}-\d{2}-\d{2}/.test(f.updatedAt) &&
    isoDate(f.createdAt) < isoDate(f.fecha) && isoDate(f.updatedAt) < isoDate(f.fecha);
}

export async function buildAccuracy(
  variety: string,
  { dateFrom, dateTo, limit = 2000, withDecomposition = false, signal }: BuildAccuracyOptions = {},
): Promise<AccuracyReport> {
  const forecasts: ForecastRecord[] = [];
  const seen = new Set<number>();
  for (let offset = 0; ; ) {
    const page = await listForecasts({variety, dateFrom, dateTo, limit, offset}, signal);
    if (page.items.some(item => seen.has(item.id))) throw new Error('Los pronósticos cambiaron durante la paginación. Actualice la consulta.');
    page.items.forEach(item => seen.add(item.id));
    forecasts.push(...page.items);
    if (forecasts.length >= page.total) break;
    if (!page.items.length) throw new Error('Pronósticos incompletos: paginación interrumpida.');
    offset += page.items.length;
  }
  const history = await listHistory(variety, 5000, signal);
  const realMap = new Map<string, HistoricalObservation>();
  const ambiguous = new Set<string>();
  for (const obs of history) {
    const key = matchKey(obs.fundo, obs.formato, obs.fecha);
    if (realMap.has(key)) ambiguous.add(key);
    realMap.set(key, obs);
  }
  // No seleccionar una observación por orden ni inventar promedios de razones.
  ambiguous.forEach(key => realMap.delete(key));
  const latest = new Map<string, ForecastRecord>();
  const eligible = forecasts.filter(isProspective);
  for (const forecast of eligible) {
    const key = matchKey(forecast.fundo, forecast.formato, forecast.fecha);
    const previous = latest.get(key);
    if (!previous || forecast.createdAt > previous.createdAt || (forecast.createdAt === previous.createdAt && forecast.id > previous.id)) latest.set(key, forecast);
  }
  const matched: Array<[ForecastRecord, HistoricalObservation]> = [];
  for (const [key, forecast] of latest) {
    const observation = realMap.get(key);
    if (observation) matched.push([forecast, observation]);
  }
  const predOnReal = withDecomposition ? await decompose(variety, matched, signal) : matched.map(() => null);
  const points = matched.map(([forecast, observation], index) => buildAccuracyPoint({
    variety, fundo: forecast.fundo, formato: forecast.formato, fecha: isoDate(forecast.fecha),
    predOriginal: forecast.kghoraPred, real: observation.kgJrH, predOnReal: predOnReal[index],
  })).sort((a,b) => a.fecha.localeCompare(b.fecha));
  return {points, forecasts: forecasts.length, eligible: latest.size, excluded: forecasts.length - eligible.length, matched: matched.length, history: history.length, ambiguous: [...latest.keys()].filter(key => ambiguous.has(key)).length};
}

const matchKey = (fundo: string, formato: string, fecha: string): string =>
  `${fundo}\u0000${formato}\u0000${isoDate(fecha)}`;

/** Re-predice sobre los inputs reales, por lotes; un lote que falle deja `null`. */
async function decompose(
  variety: string,
  matched: ReadonlyArray<[ForecastRecord, HistoricalObservation]>,
  signal?: AbortSignal,
): Promise<Array<number | null>> {
  const output = new Array<number | null>(matched.length).fill(null);
  let offset = 0;

  for (const batch of chunk(matched, API_BATCH_MAX_ROWS)) {
    const start = offset;
    offset += batch.length;
    const payloads = batch.map(([forecast, observation]) =>
      predictionPayloadOnReal(forecast, observation),
    );
    try {
      const predictions = await predictBatchDry(variety, payloads, signal);
      predictions.forEach((prediction, index) => {
        output[start + index] = prediction.kghora;
      });
    } catch (error) {
      if (!isApiError(error)) throw error;
      logger.warn(
        'predict_batch_on_real fallo (%s, filas %d-%d): %s',
        variety,
        start + 1,
        start + batch.length,
        errorMessage(error),
      );
    }
  }
  return output;
}

/**
 * Inputs reales para descomponer el error: cada feature usa su valor real si
 * el Excel de reales lo trae; si no, cae al valor proyectado del pronostico.
 */
function predictionPayloadOnReal(
  forecast: ForecastRecord,
  observation: HistoricalObservation,
): ApiPayload {
  return buildForecastPayload({
    fecha: isoDate(forecast.fecha),
    kgHa: observation.kgHa,
    dpc: observation.dpc ?? forecast.dpc,
    ha: observation.ha ?? forecast.ha,
    diaCosecha: observation.diaCosecha ?? forecast.diaCosecha,
    fundo: forecast.fundo,
    formato: forecast.formato,
    indusPct: observation.indusPct ?? forecast.indusPct,
    pBaya: observation.pBaya ?? forecast.pBaya,
  });
}

/** Media por observación, sin ponderación por horas-persona, por semana ISO. */
export function weeklyAggregate(points: readonly AccuracyPoint[]): WeekAggregate[] {
  const buckets = new Map<string, { proj: number; real: number; n: number }>();

  for (const point of points) {
    const week = isoWeek(point.fecha, '');
    if (!week) continue;
    const bucket = buckets.get(week) ?? { proj: 0, real: 0, n: 0 };
    bucket.proj += point.predOriginal;
    bucket.real += point.real;
    bucket.n += 1;
    buckets.set(week, bucket);
  }

  return [...buckets.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([week, bucket]) => buildWeekAggregate(week, bucket.proj / bucket.n, bucket.real / bucket.n, bucket.n));
}
