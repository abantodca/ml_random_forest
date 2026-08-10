/**
 * Diagnostico del sistema.
 *
 * Fuera del menu principal a proposito: es la pagina a la que se llega desde la
 * barra de estado cuando algo se ve raro, no una vista de trabajo. Cada tarjeta
 * dice ademas **que se rompe** si ese componente esta caido, para que quien
 * mire sepa si puede seguir trabajando.
 */

import { Banner, CardGrid, Metric, PageHeader, SectionTitle } from '@/components/layout/primitives';
import { config } from '@/core/config';
import { useHealth } from '@/hooks/useHealth';
import { Spinner } from '@/components/ui/controls';

export function SystemPage() {
  const { data: health, isPending } = useHealth();

  return (
    <>
      <PageHeader
        title="Diagnóstico del sistema"
        subtitle="Estado de los servicios que sostienen el pronóstico y qué deja de funcionar si alguno cae."
      />

      {isPending ? <Spinner text="Consultando el backend…" /> : null}

      {!isPending && !health ? (
        <Banner
          variant="danger"
          message="**No hay conexión con el backend.** La aplicación no puede pronosticar ni leer histórico hasta que el servicio responda."
        />
      ) : null}

      {health ? (
        <>
          <SectionTitle>Servicios</SectionTitle>
          <CardGrid columns={4}>
            <Metric
              label="API"
              value={health.isHealthy ? 'Operativa' : health.status.toUpperCase()}
              icon="server"
              status={health.isHealthy ? 'success' : 'danger'}
              foot="Sirve los pronósticos y guarda el histórico."
            />
            <Metric
              label="MLflow"
              value={health.mlflowConnected ? 'Conectado' : 'Desconectado'}
              icon="flask"
              status={health.mlflowConnected ? 'success' : 'danger'}
              foot={
                health.mlflowConnected
                  ? 'Registry disponible: se pueden cargar modelos nuevos.'
                  : 'Sin registry: se sigue pronosticando con lo cargado, pero no entran modelos nuevos.'
              }
            />
            <Metric
              label="Base de datos"
              value={health.databaseConnected ? 'Conectada' : 'Desconectada'}
              icon="database"
              status={health.databaseConnected ? 'success' : 'danger'}
              foot={
                health.databaseConnected
                  ? 'Los pronósticos y la cosecha real se persisten.'
                  : 'Sin persistencia: no se guardan pronósticos ni datos reales.'
              }
            />
            <Metric
              label="Modelos en memoria"
              value={`${health.modelsLoaded} de ${health.modelsAvailable}`}
              icon="model_training"
              status="brand"
              foot="Se cargan bajo demanda al predecir; «Recargar modelos» los relee del registry."
            />
          </CardGrid>

          <SectionTitle>Configuración efectiva</SectionTitle>
          <pre className="card overflow-x-auto p-4 text-xs leading-relaxed text-[var(--color-ink-body)]">
            {JSON.stringify(
              {
                'API (base path)': config.apiBasePath,
                'API (backend)': config.apiDisplayUrl,
                'Cache TTL health (s)': config.cacheTtlHealth,
                'Cache TTL variedades (s)': config.cacheTtlVarieties,
                'Cache TTL pronósticos (s)': config.cacheTtlForecasts,
              },
              null,
              2,
            )}
          </pre>
          <p className="caption mt-2">
            Se inyecta en el arranque del contenedor (<code>config.js</code>), así que cambiarla no
            requiere reconstruir la imagen.
          </p>
        </>
      ) : null}
    </>
  );
}
