import { useQueries, useQuery } from '@tanstack/react-query';
import { config, seconds } from '@/core/config';
import { buildAccuracy } from '@/services/trackingService';
import { queryKeys } from './queryKeys';
import { useVarietyNames } from './useVarieties';
interface AccuracyOptions {withDecomposition?: boolean; dateFrom?: string | null; dateTo?: string | null}
export function useAccuracy(variety: string | null, options: AccuracyOptions = {}) {
  return useQuery({queryKey: queryKeys.accuracyOf(variety ?? '', options.withDecomposition ?? false, options.dateFrom, options.dateTo),
    queryFn: ({signal}) => buildAccuracy(variety as string, {...options, signal}), enabled: Boolean(variety), staleTime: seconds(config.cacheTtlVarieties)});
}
export function useLiveAccuracy() {
  const names = useVarietyNames();
  const results = useQueries({queries: names.map(variety => ({
    queryKey: queryKeys.accuracyOf(variety, false), queryFn: ({signal}: {signal: AbortSignal}) => buildAccuracy(variety, {signal}), staleTime: seconds(config.cacheTtlVarieties),
  }))});
  return {points: results.flatMap(r => r.data?.points ?? []), reports: results.flatMap(r => r.data ? [r.data] : []),
    isLoading: results.some(r => r.isPending), isFetching: results.some(r => r.isFetching),
    failed: names.filter((_,i) => results[i].isError),
    updatedAt: results.length && results.every(r => r.dataUpdatedAt > 0) ? Math.min(...results.map(r => r.dataUpdatedAt)) : null};
}
