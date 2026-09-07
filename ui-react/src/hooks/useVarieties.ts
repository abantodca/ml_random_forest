import { useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';

import { config, seconds } from '@/core/config';
import { CACHE_TTL_DASHBOARD_HTML } from '@/core/constants';
import { logger } from '@/core/logger';
import { errorMessage } from '@/core/errors';
import type { Catalogs, VarietyViewModel } from '@/schemas/models';
import { getCatalogs, getDashboardHtml, listVarieties } from '@/services/varietyService';
import { queryKeys } from './queryKeys';

const EMPTY_VARIETIES: VarietyViewModel[] = [];

/** Catalogos vacios cuando el backend no responde (mirror del fallback local). */
const CATALOGS_FALLBACK: Catalogs = Object.freeze({
  formatos: [],
  formatoDefault: '',
  fundos: [],
});

export function useVarieties() {
  return useQuery({
    queryKey: queryKeys.varieties,
    queryFn: ({ signal }) => listVarieties(signal),
    staleTime: seconds(config.cacheTtlVarieties),
    initialData: EMPTY_VARIETIES,
    initialDataUpdatedAt: 0,
  });
}

/** Nombres de todas las variedades con modelo en el registry. */
export function useVarietyNames(): string[] {
  const { data } = useVarieties();
  return useMemo(() => data.map((variety) => variety.name), [data]);
}

/** Nombres de las variedades con versión aprobada (la API puede cargarla bajo demanda). */
export function useLoadedVarietyNames(): string[] {
  const { data } = useVarieties();
  return useMemo(
    () => data.filter((variety) => variety.modelApproved).map((variety) => variety.name),
    [data],
  );
}

/** Catalogos (FORMATO, FUNDO) — degrada a vacio si el backend no responde. */
export function useCatalogs() {
  return useQuery({
    queryKey: queryKeys.catalogs,
    queryFn: async ({ signal }) => {
      try {
        return await getCatalogs(signal);
      } catch (error) {
        logger.warn('Usando catálogos fallback: %s', errorMessage(error));
        return CATALOGS_FALLBACK;
      }
    },
    staleTime: seconds(config.cacheTtlVarieties),
    initialData: CATALOGS_FALLBACK,
    initialDataUpdatedAt: 0,
  });
}

/** Reporte gerencial embebible (`Winner_<VARIEDAD>.html`). */
export function useDashboardHtml(variety: string | null) {
  return useQuery({
    queryKey: queryKeys.dashboardHtml(variety ?? ''),
    queryFn: ({ signal }) => getDashboardHtml(variety as string, signal),
    enabled: Boolean(variety),
    staleTime: seconds(CACHE_TTL_DASHBOARD_HTML),
    retry: false,
  });
}
