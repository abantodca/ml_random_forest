/** Casos de uso para variedades (listado, detalle, catalogos, dashboard). */

import * as endpoints from '@/client/endpoints';
import { http, timeouts } from '@/client/httpClient';
import { WORKERS_VARIETY_DETAIL_MAX } from '@/core/constants';
import { ApiResponseError, errorMessage, isApiError } from '@/core/errors';
import { logger } from '@/core/logger';
import { parseCatalogs, parseVariety, type Catalogs, type VarietyViewModel } from '@/schemas/models';
import { mapWithConcurrency } from '@/lib/concurrency';

/**
 * Variedades con modelo en el registry, con su detalle (metricas + best params).
 *
 * Replica el flujo del `VarietyService` de Streamlit: las dos listas raiz en
 * paralelo, luego el detalle de cada variedad con concurrencia acotada. Un
 * detalle que falle no tumba el listado: cae a un VM minimo.
 */
export async function listVarieties(signal?: AbortSignal): Promise<VarietyViewModel[]> {
  let allNames: string[];
  let availableNames: Set<string>;
  try {
    [allNames, availableNames] = await fetchRootLists(signal);
  } catch (error) {
    if (!isApiError(error)) throw error;
    logger.error('Error al obtener variedades: %s', errorMessage(error));
    return [];
  }

  const namesWithModel = allNames.filter((name) => availableNames.has(name));
  return mapWithConcurrency(
    namesWithModel,
    WORKERS_VARIETY_DETAIL_MAX,
    (name) => fetchDetail(name, signal),
  );
}

async function fetchRootLists(signal?: AbortSignal): Promise<[string[], Set<string>]> {
  const [all, available] = await Promise.all([
    http.get<Record<string, unknown>>(endpoints.VARIETIES, { timeout: timeouts.read, signal }),
    http.get<Record<string, unknown>>(endpoints.VARIETIES_AVAILABLE, {
      timeout: timeouts.read,
      signal,
    }),
  ]);
  const names = (Array.isArray(all.varieties) ? all.varieties : []).map(String);
  const availableNames = (Array.isArray(available.varieties) ? available.varieties : []).map(String);
  return [names, new Set(availableNames)];
}

async function fetchDetail(name: string, signal?: AbortSignal): Promise<VarietyViewModel> {
  try {
    const data = await http.get<unknown>(endpoints.varietyDetail(name), {
      timeout: timeouts.read,
      signal,
    });
    const vm = parseVariety(data, name);
    // La variedad ya se sabe disponible: el detalle no puede degradar ese hecho.
    return vm.modelLoaded ? vm : { ...vm, modelLoaded: true };
  } catch (error) {
    if (!isApiError(error)) throw error;
    logger.warn('No se pudo obtener el detalle de la variedad %s: %s', name, errorMessage(error));
    return parseVariety({ name, model_loaded: true, metrics: {} }, name);
  }
}

/** Catalogos cerrados (FORMATO, FUNDO) consumidos por formularios y validacion. */
export async function getCatalogs(signal?: AbortSignal): Promise<Catalogs> {
  const data = await http.get<unknown>(endpoints.CATALOGS, { timeout: timeouts.read, signal });
  return parseCatalogs(data);
}

/** Reporte gerencial `Winner_<VARIEDAD>.html`. Cadena vacia si el backend responde 404. */
export async function getDashboardHtml(variety: string, signal?: AbortSignal): Promise<string> {
  const { status, text } = await http.getText(endpoints.varietyDashboard(variety), {
    timeout: timeouts.batch,
    signal,
  });
  if (status === 404) return '';
  if (status !== 200) throw new ApiResponseError(extractTextDetail(text), status);
  return text;
}

function extractTextDetail(text: string): string {
  try {
    const body: unknown = JSON.parse(text);
    if (body && typeof body === 'object') {
      const record = body as Record<string, unknown>;
      const detail = record.message ?? record.detail;
      if (typeof detail === 'string' && detail) return detail;
    }
  } catch {
    // No era JSON: devolvemos el cuerpo tal cual.
  }
  return text;
}
