import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { config, seconds } from '@/core/config';
import { errorMessage } from '@/core/errors';
import { getHealth, reloadModels } from '@/services/healthService';
import { useToasts } from '@/store/toastStore';
import { queryKeys } from './queryKeys';

/** Estado del backend. `data === null` significa "API desconectada" (no es un error). */
export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: ({ signal }) => getHealth(signal),
    staleTime: seconds(config.cacheTtlHealth),
    refetchInterval: seconds(config.cacheTtlHealth),
    refetchOnWindowFocus: true,
  });
}

/**
 * Recarga modelos en el backend e invalida los caches relacionados
 * (mirror de `reload_models_and_clear_cache`).
 */
export function useReloadModels() {
  const queryClient = useQueryClient();
  const pushToast = useToasts((state) => state.push);

  return useMutation({
    mutationFn: reloadModels,
    onSuccess: async ({ modelsLoaded }) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.health }),
        queryClient.invalidateQueries({ queryKey: queryKeys.varieties }),
        queryClient.invalidateQueries({ queryKey: queryKeys.catalogs }),
        queryClient.invalidateQueries({ queryKey: queryKeys.accuracy }),
      ]);
      pushToast({ variant: 'success', message: `${modelsLoaded} modelos recargados` });
    },
    onError: (error) => pushToast({ variant: 'danger', message: errorMessage(error) }),
  });
}
