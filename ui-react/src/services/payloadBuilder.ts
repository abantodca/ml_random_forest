/** Construye payloads (en formato API) a partir de inputs del UI. */

import { toIsoDate } from '@/core/format';
import type { GridRow } from '@/services/gridSchema';

export type ApiPayload = Record<string, string | number | null>;

interface ForecastPayloadInput {
  fecha: string | Date;
  kgHa: number;
  dpc: number;
  ha: number;
  diaCosecha: number;
  formato: string;
  fundo: string;
  indusPct?: number | null;
  pBaya?: number | null;
  horasEfectivas?: number | null;
  externalId?: string | null;
}

const isoOf = (fecha: string | Date): string =>
  fecha instanceof Date ? toIsoDate(fecha) : String(fecha);

/**
 * Payload para POST/PATCH de pronostico y para prediccion dry-run.
 *
 * En el UI Streamlit habia dos builders (`build_forecast_payload` y
 * `build_prediction_payload`) que solo diferian en aceptar `date` o `str`;
 * aca `isoOf` normaliza ambos casos y queda un unico camino.
 */
export function buildForecastPayload(input: ForecastPayloadInput): ApiPayload {
  const payload: ApiPayload = {
    FECHA: isoOf(input.fecha),
    'KG/HA': input.kgHa,
    DPC: input.dpc,
    HA: input.ha,
    DIA_COSECHA: input.diaCosecha,
    FORMATO: input.formato,
    FUNDO: input.fundo,
  };
  if (input.indusPct !== null && input.indusPct !== undefined) payload['%INDUS'] = input.indusPct;
  if (input.pBaya !== null && input.pBaya !== undefined) payload['P/BAYA'] = input.pBaya;
  if (input.horasEfectivas !== null && input.horasEfectivas !== undefined) {
    payload.HORAS_EFECTIVAS = input.horasEfectivas;
  }
  if (input.externalId) payload.EXTERNAL_ID = input.externalId;
  return payload;
}

/** Convierte una fila validada de la grilla al payload esperado por la API. */
export function rowToRecord(row: GridRow): ApiPayload {
  return buildForecastPayload({
    fecha: row.FECHA,
    kgHa: row['KG/HA'] as number,
    dpc: row.DPC as number,
    ha: row.HA as number,
    diaCosecha: row.DIA_COSECHA as number,
    formato: row.FORMATO || 'FRESCO',
    fundo: row.FUNDO,
    indusPct: row['%INDUS'],
    pBaya: row['P/BAYA'],
    horasEfectivas: row.HORAS_EFECTIVAS,
    externalId: row.EXTERNAL_ID,
  });
}


/** En PATCH, null borra un opcional; omitirlo conserva su valor anterior. */
export function buildForecastPatch(input: ForecastPayloadInput): ApiPayload {
  return {...buildForecastPayload(input), '%INDUS': input.indusPct ?? null,
    'P/BAYA': input.pBaya ?? null, HORAS_EFECTIVAS: input.horasEfectivas ?? null,
    EXTERNAL_ID: input.externalId?.trim() || null};
}
