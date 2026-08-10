import { useQueries, useQuery } from '@tanstack/react-query';

import { config, seconds } from '@/core/config';
import { errorMessage } from '@/core/errors';
import { logger } from '@/core/logger';
import type { AccuracyPoint } from '@/schemas/models';
import { buildAccuracy } from '@/services/trackingService';
import { queryKeys } from './queryKeys';
import { useLoadedVarietyNames } from './useVarieties';

const EMPTY_POINTS: AccuracyPoint[] = [];

interface AccuracyOptions {
  withDecomposition?: boolean;
  dateFrom?: string | null;
  dateTo?: string | null;
}

/**
 * Pares proyectado↔real de una variedad.
 *
 * Se cachea con el TTL de variedades porque `withDecomposition` dispara un
 * batch dry-run contra el backend: sin cache, cada render volveria a pegarle.
 * Un fallo se degrada a lista vacia (la vista muestra su estado vacio), igual
 * que hacia `get_cached_accuracy`.
 */
export function useAccuracy(variety: string | null, options: AccuracyOptions = {}) {
  const withDecomposition = options.withDecomposition ?? true;

  return useQuery({
    queryKey: queryKeys.accuracyOf(variety ?? '', withDecomposition),
    queryFn: async ({ signal }) => {
      try {
        return await buildAccuracy(variety as string, {
          withDecomposition,
          dateFrom: options.dateFrom,
          dateTo: options.dateTo,
          signal,
        });
      } catch (error) {
        logger.warn('No se pudo construir accuracy de %s: %s', variety, errorMessage(error));
        return EMPTY_POINTS;
      }
    },
    enabled: Boolean(variety),
    staleTime: seconds(config.cacheTtlVarieties),
  });
}

export interface LiveAccuracy {
  points: AccuracyPoint[];
  isLoading: boolean;
}

/**
 * Precision en vivo del Dashboard: une los pares de TODAS las variedades con
 * modelo cargado, sin descomposicion (barato). Cada variedad es su propia
 * entrada de cache, asi el detalle de Seguimiento la reaprovecha.
 */
/** `combine` deja que TanStack Query memoize la union: no re-aplana en cada render. */
const combineLiveAccuracy = (
  results: Array<{ data?: AccuracyPoint[]; isLoading: boolean }>,
): LiveAccuracy => ({
  points: results.flatMap((result) => result.data ?? EMPTY_POINTS),
  isLoading: results.some((result) => result.isLoading),
});

export function useLiveAccuracy(): LiveAccuracy {
  const loadedNames = useLoadedVarietyNames();

  return useQueries({
    queries: loadedNames.map((variety) => ({
      queryKey: queryKeys.accuracyOf(variety, false),
      queryFn: async ({ signal }: { signal: AbortSignal }) => {
        try {
          return await buildAccuracy(variety, { withDecomposition: false, signal });
        } catch (error) {
          logger.debug('Precisión en vivo: variedad %s omitida (%s)', variety, errorMessage(error));
          return EMPTY_POINTS;
        }
      },
      staleTime: seconds(config.cacheTtlVarieties),
    })),
    combine: combineLiveAccuracy,
  });
}
