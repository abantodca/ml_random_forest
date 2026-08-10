import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { config, seconds } from '@/core/config';
import { errorMessage } from '@/core/errors';
import { executeBatch, type BatchRunResult, type ProgressCallback } from '@/presenters/forecast';
import type { GridRow } from '@/services/gridSchema';
import {
  deleteForecast,
  listForecasts,
  updateForecast,
  type ListForecastsQuery,
} from '@/services/forecastService';
import type { ApiPayload } from '@/services/payloadBuilder';
import { useToasts } from '@/store/toastStore';
import { queryKeys } from './queryKeys';

/** Listado paginado de pronosticos. `enabled: false` hasta que se busca. */
export function useForecastList(query: ListForecastsQuery, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.forecastList(query as Record<string, unknown>),
    queryFn: ({ signal }) => listForecasts(query, signal),
    enabled,
    staleTime: seconds(config.cacheTtlForecasts),
  });
}

/** Solo el total de pronosticos guardados (KPI del Dashboard). */
export function useForecastTotal() {
  return useQuery({
    queryKey: queryKeys.forecastTotal,
    queryFn: ({ signal }) => listForecasts({ limit: 1 }, signal).then((page) => page.total),
    staleTime: seconds(config.cacheTtlForecasts),
    placeholderData: 0,
  });
}

/** Invalida todo lo que un cambio en pronosticos vuelve obsoleto. */
function useInvalidateForecasts() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.forecasts }),
      queryClient.invalidateQueries({ queryKey: queryKeys.accuracy }),
    ]);
}

export interface RunBatchInput {
  rows: readonly GridRow[];
  onProgress?: ProgressCallback;
}

/** Predice + guarda el lote de la grilla; devuelve el resultado completo. */
export function useRunBatch() {
  const invalidate = useInvalidateForecasts();

  return useMutation<BatchRunResult, Error, RunBatchInput>({
    mutationFn: ({ rows, onProgress }) => executeBatch(rows, onProgress),
    onSuccess: (result) => {
      if (result.preds.length > 0) void invalidate();
    },
  });
}

export function useUpdateForecast() {
  const invalidate = useInvalidateForecasts();
  const pushToast = useToasts((state) => state.push);

  return useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: ApiPayload }) =>
      updateForecast(id, payload),
    onSuccess: async (updated) => {
      await invalidate();
      pushToast({
        variant: 'success',
        message: `Pronóstico #${updated.id} actualizado — ${updated.kghoraPred.toFixed(2)} kg/jornal-hora`,
      });
    },
    onError: (error) => pushToast({ variant: 'danger', message: errorMessage(error) }),
  });
}

export function useDeleteForecast() {
  const invalidate = useInvalidateForecasts();
  const pushToast = useToasts((state) => state.push);

  return useMutation({
    mutationFn: (id: number) => deleteForecast(id),
    onSuccess: async (_deleted, id) => {
      await invalidate();
      pushToast({ variant: 'success', message: `Pronóstico #${id} eliminado` });
    },
    onError: (error) => pushToast({ variant: 'danger', message: errorMessage(error) }),
  });
}
