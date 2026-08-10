/**
 * Composicion raiz: proveedor de TanStack Query + router.
 *
 * Las paginas se cargan con `lazy` para que el bundle inicial sea el Dashboard;
 * las pesadas (grilla + Excel, seguimiento + graficos) llegan al navegarlas.
 */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { lazy, Suspense } from 'react';
import { BrowserRouter, Route, Routes } from 'react-router-dom';

import { AppShell } from '@/components/layout/AppShell';
import { Spinner } from '@/components/ui/controls';
import { ApiResponseError } from '@/core/errors';
import { ErrorBoundary } from '@/components/layout/ErrorBoundary';
import { DashboardPage } from '@/pages/DashboardPage';

const ForecastPage = lazy(() =>
  import('@/pages/ForecastPage').then((module) => ({ default: module.ForecastPage })),
);
const TrackingPage = lazy(() =>
  import('@/pages/TrackingPage').then((module) => ({ default: module.TrackingPage })),
);
const ModelsPage = lazy(() =>
  import('@/pages/ModelsPage').then((module) => ({ default: module.ModelsPage })),
);
const ModelReportPage = lazy(() =>
  import('@/pages/ModelReportPage').then((module) => ({ default: module.ModelReportPage })),
);
const SystemPage = lazy(() =>
  import('@/pages/SystemPage').then((module) => ({ default: module.SystemPage })),
);
const NotFoundPage = lazy(() =>
  import('@/pages/NotFoundPage').then((module) => ({ default: module.NotFoundPage })),
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      // 4xx son errores del cliente: reintentar no cambia el resultado.
      retry: (failureCount, error) => {
        if (error instanceof ApiResponseError && error.statusCode >= 400 && error.statusCode < 500) {
          return false;
        }
        return failureCount < 2;
      },
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      {/* `BASE_URL` lo inyecta Vite desde `base`: '/' en local, '/app/' detras del ALB. */}
      <BrowserRouter basename={import.meta.env.BASE_URL}>
        <ErrorBoundary>
          <Suspense fallback={<Spinner text="Cargando…" />}>
            <Routes>
              <Route element={<AppShell />}>
                <Route index element={<DashboardPage />} />
                <Route path="pronosticar" element={<ForecastPage />} />
                <Route path="seguimiento" element={<TrackingPage />} />
                <Route path="modelos" element={<ModelsPage />} />
                <Route path="dashboard" element={<ModelReportPage />} />
                <Route path="sistema" element={<SystemPage />} />
                <Route path="*" element={<NotFoundPage />} />
              </Route>
            </Routes>
          </Suspense>
        </ErrorBoundary>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
