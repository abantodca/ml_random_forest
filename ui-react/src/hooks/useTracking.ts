import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { config, seconds } from '@/core/config';
import { errorMessage } from '@/core/errors';
import type { RealRow } from '@/services/gridSchema';
import {
  deleteHistory,
  listHistory,
  replaceRealFromRows,
  uploadRealExcel,
} from '@/services/trackingService';
import { useToasts } from '@/store/toastStore';
import { queryKeys } from './queryKeys';

/** Observaciones reales (KG/JR_H realizado) de una variedad. */
export function useHistory(variety: string | null) {
  return useQuery({
    queryKey: queryKeys.historyOf(variety ?? ''),
    queryFn: ({ signal }) => listHistory(variety as string, 5000, signal),
    enabled: Boolean(variety),
    staleTime: seconds(config.cacheTtlVarieties),
  });
}

/**
 * Cierre comun de toda mutacion sobre datos reales: los pares proy↔real
 * cambiaron, asi que se invalida accuracy junto con el historial.
 */
function useInvalidateReal(variety: string) {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.historyOf(variety) }),
      queryClient.invalidateQueries({ queryKey: queryKeys.accuracy }),
    ]);
}

export function useUploadRealExcel(variety: string) {
  const invalidate = useInvalidateReal(variety);
  const pushToast = useToasts((state) => state.push);

  return useMutation({
    mutationFn: ({ file, replace }: { file: File; replace: boolean }) =>
      uploadRealExcel(variety, file, file.name, replace),
    onSuccess: async (result) => {
      await invalidate();
      pushToast({
        variant: 'success',
        message: `${result.inserted} cosechas reales cargadas (${result.skippedInvalidRows} filas descartadas).`,
      });
    },
    onError: (error) =>
      pushToast({ variant: 'danger', message: `Error al subir: ${errorMessage(error)}` }),
  });
}

export function useReplaceRealRows(variety: string) {
  const invalidate = useInvalidateReal(variety);
  const pushToast = useToasts((state) => state.push);

  return useMutation({
    mutationFn: (rows: readonly RealRow[]) => replaceRealFromRows(variety, rows),
    onSuccess: async (result) => {
      await invalidate();
      pushToast({
        variant: 'success',
        message: `Histórico reemplazado: ${result.inserted} cosechas (${result.skippedInvalidRows} filas descartadas).`,
      });
    },
    onError: (error) => pushToast({ variant: 'danger', message: errorMessage(error) }),
  });
}

export function useDeleteHistory(variety: string) {
  const invalidate = useInvalidateReal(variety);
  const pushToast = useToasts((state) => state.push);

  return useMutation({
    mutationFn: () => deleteHistory(variety),
    onSuccess: async (deleted) => {
      await invalidate();
      pushToast({ variant: 'success', message: `${deleted} cosechas reales eliminadas.` });
    },
    onError: (error) => pushToast({ variant: 'danger', message: errorMessage(error) }),
  });
}
