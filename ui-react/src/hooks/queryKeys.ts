/**
 * Claves de cache de TanStack Query, centralizadas.
 *
 * Sustituyen a los `@st.cache_data(ttl=...)` de `app/dependencies.py`: cada
 * entrada tiene un `staleTime` derivado del mismo TTL y las mutaciones
 * invalidan por prefijo, igual que `*.clear()` en Streamlit.
 */

export const queryKeys = {
  health: ['health'] as const,
  varieties: ['varieties'] as const,
  catalogs: ['catalogs'] as const,

  forecasts: ['forecasts'] as const,
  forecastList: (filters: Record<string, unknown>) => ['forecasts', 'list', filters] as const,
  forecastTotal: ['forecasts', 'total'] as const,

  accuracy: ['accuracy'] as const,
  accuracyOf: (variety: string, withDecomposition: boolean, dateFrom?: string | null, dateTo?: string | null) =>
    ['accuracy', variety, { withDecomposition, dateFrom: dateFrom ?? null, dateTo: dateTo ?? null }] as const,

  history: ['history'] as const,
  historyOf: (variety: string) => ['history', variety] as const,

  dashboardHtml: (variety: string) => ['dashboard-html', variety] as const,
} as const;
