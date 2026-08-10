/** Constantes y constructores de paths del backend FastAPI (mirror de app/client/endpoints.py). */

export const HEALTH = '/health';
export const RELOAD_MODELS = '/health/models/reload';

export const VARIETIES = '/varieties';
export const VARIETIES_AVAILABLE = '/varieties/available';
export const CATALOGS = '/varieties/catalogs';

export const FORECASTS = '/forecasts';

/** Observaciones reales (KG/JR_H realizado) de una variedad. */
export const historyList = (variety: string): string => `/history/${encodeURIComponent(variety)}`;

/** Carga Excel de datos REALES (mismas columnas del pronostico + KG/JR_H). */
export const historyUpload = (variety: string): string =>
  `/history/${encodeURIComponent(variety)}/upload`;

/** Prediccion dry-run (no persiste) — usada en seguimiento y exploracion. */
export const forecastPredict = (variety: string): string =>
  `/forecasts/${encodeURIComponent(variety)}/predict`;

/** Prediccion dry-run en lote (no persiste). */
export const forecastPredictBatch = (variety: string): string =>
  `/forecasts/${encodeURIComponent(variety)}/predict-batch`;

export const varietyDetail = (name: string): string => `/varieties/${encodeURIComponent(name)}`;

export const varietyDashboard = (name: string): string =>
  `/varieties/${encodeURIComponent(name)}/dashboard`;

export const forecastCreate = (variety: string): string =>
  `/forecasts/${encodeURIComponent(variety)}`;

export const forecastBatch = (variety: string): string =>
  `/forecasts/${encodeURIComponent(variety)}/batch`;

export const forecastUpload = (variety: string): string =>
  `/forecasts/${encodeURIComponent(variety)}/upload`;

export const forecastById = (forecastId: number): string => `/forecasts/${forecastId}`;

export const forecastsByFecha = (fecha: string): string =>
  `/forecasts/fecha/${encodeURIComponent(fecha)}`;
