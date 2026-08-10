/** Casos de uso para pronosticos (CRUD, batch, prediccion dry-run). */

import * as endpoints from '@/client/endpoints';
import { http, timeouts, XLSX_MIME, type QueryParams } from '@/client/httpClient';
import { ApiResponseError } from '@/core/errors';
import {
  parseForecast,
  parseForecastList,
  parsePrediction,
  type ForecastListResult,
  type ForecastRecord,
  type PredictionResult,
} from '@/schemas/models';
import type { ApiPayload } from './payloadBuilder';

export interface ListForecastsQuery {
  variety?: string | null;
  fecha?: string | null;
  dateFrom?: string | null;
  dateTo?: string | null;
  limit?: number;
  offset?: number;
}

export async function listForecasts(
  query: ListForecastsQuery = {},
  signal?: AbortSignal,
): Promise<ForecastListResult> {
  const params: QueryParams = {
    limit: query.limit ?? 100,
    offset: query.offset ?? 0,
    variety: query.variety ?? undefined,
    fecha: query.fecha ?? undefined,
    date_from: query.dateFrom ?? undefined,
    date_to: query.dateTo ?? undefined,
  };
  const data = await http.get<unknown>(endpoints.FORECASTS, {
    timeout: timeouts.read,
    params,
    signal,
  });
  return parseForecastList(data);
}

export async function createForecast(variety: string, payload: ApiPayload): Promise<ForecastRecord> {
  const data = await http.post<unknown>(endpoints.forecastCreate(variety), {
    timeout: timeouts.write,
    json: payload,
  });
  return parseForecast(data);
}

/** Predice + persiste un lote completo de una variedad. */
export async function createForecastBatch(
  variety: string,
  records: readonly ApiPayload[],
): Promise<ForecastListResult> {
  const data = await http.post<unknown>(endpoints.forecastBatch(variety), {
    timeout: timeouts.batch,
    json: { forecasts: records },
  });
  return parseForecastList(data);
}

export async function updateForecast(
  forecastId: number,
  payload: ApiPayload,
): Promise<ForecastRecord> {
  const data = await http.patch<unknown>(endpoints.forecastById(forecastId), {
    timeout: timeouts.write,
    json: payload,
  });
  return parseForecast(data);
}

export async function deleteForecast(forecastId: number): Promise<boolean> {
  const data = await http.delete<Record<string, unknown>>(endpoints.forecastById(forecastId), {
    timeout: timeouts.write,
  });
  return Number(data.deleted ?? 0) > 0;
}

export async function deleteForecastsByFecha(fecha: string): Promise<number> {
  const data = await http.delete<Record<string, unknown>>(endpoints.forecastsByFecha(fecha), {
    timeout: timeouts.write,
  });
  return Number(data.deleted ?? 0);
}

export async function uploadForecastExcel(
  variety: string,
  file: File,
): Promise<ForecastListResult> {
  const blob = file.slice(0, file.size, XLSX_MIME);
  const data = await http.postFile<unknown>(endpoints.forecastUpload(variety), blob, file.name, {
    timeout: timeouts.batch,
  });
  return parseForecastList(data);
}

/**
 * Prediccion dry-run: NO persiste. Se usa para explorar sin ensuciar la tabla
 * y para re-predecir sobre inputs reales en el seguimiento de precision.
 */
export async function predictDry(
  variety: string,
  payload: ApiPayload,
): Promise<PredictionResult> {
  const data = await http.post<unknown>(endpoints.forecastPredict(variety), {
    timeout: timeouts.write,
    json: payload,
  });
  return parsePrediction(data, variety, payload);
}

/** Predice hasta 1000 filas con una llamada y sin persistir. */
export async function predictBatchDry(
  variety: string,
  payloads: readonly ApiPayload[],
  signal?: AbortSignal,
): Promise<PredictionResult[]> {
  if (payloads.length === 0) return [];

  const data = await http.post<Record<string, unknown>>(endpoints.forecastPredictBatch(variety), {
    timeout: timeouts.batch,
    json: { forecasts: payloads },
    signal,
  });
  const items = data.items;
  if (!Array.isArray(items) || items.length !== payloads.length) {
    throw new ApiResponseError('Respuesta batch invalida: cantidad de predicciones inesperada.');
  }
  return items.map((item, index) => parsePrediction(item, variety, payloads[index]));
}
