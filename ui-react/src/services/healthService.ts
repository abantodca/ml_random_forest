/** Casos de uso del estado del servicio backend. */

import * as endpoints from '@/client/endpoints';
import { http, timeouts } from '@/client/httpClient';
import { errorMessage, isApiError } from '@/core/errors';
import { logger } from '@/core/logger';
import { parseHealth, type ServiceHealth } from '@/schemas/models';

export interface ReloadModelsResult {
  modelsLoaded: number;
}

/** `null` cuando el backend no responde — la UI lo pinta como "API desconectada". */
export async function getHealth(signal?: AbortSignal): Promise<ServiceHealth | null> {
  try {
    const data = await http.get<unknown>(endpoints.HEALTH, { timeout: timeouts.health, signal });
    return parseHealth(data);
  } catch (error) {
    if (!isApiError(error)) throw error;
    logger.warn('Health check fallido: %s', errorMessage(error));
    return null;
  }
}

/** Recarga los modelos en el backend. Lanza si falla (la mutacion lo reporta). */
export async function reloadModels(): Promise<ReloadModelsResult> {
  const data = await http.post<Record<string, unknown>>(endpoints.RELOAD_MODELS, {
    timeout: timeouts.batch,
  });
  return { modelsLoaded: Number(data.models_loaded ?? 0) };
}
