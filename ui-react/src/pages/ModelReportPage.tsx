/**
 * Reporte gerencial del modelo (`Winner_<VARIEDAD>.html`).
 *
 * Embebe el reporte que genera el servicio de entrenamiento para que el
 * publico lo consulte sin abrir MLflow. El HTML llega del backend
 * (`GET /api/varieties/{variety}/dashboard`) y se renderiza en un `<iframe>`
 * **sandbox** con `srcDoc`: aisla los estilos y scripts del reporte del resto
 * de la app (el equivalente a `components.html` de Streamlit, que tambien
 * montaba un iframe).
 */

import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { Icon } from '@/components/layout/icons';
import { Banner, EmptyState, PageHeader, SectionTitle } from '@/components/layout/primitives';
import { Button, Select, Spinner } from '@/components/ui/controls';
import { errorMessage } from '@/core/errors';
import { downloadBlob } from '@/lib/spreadsheet';
import { useHealth } from '@/hooks/useHealth';
import { queryKeys } from '@/hooks/queryKeys';
import { useDashboardHtml, useVarietyNames } from '@/hooks/useVarieties';

const IFRAME_HEIGHT = 3200;

export function ModelReportPage() {
  const names = useVarietyNames();
  const { data: health } = useHealth();
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);

  // Selecciona la primera variedad en cuanto el listado llega.
  useEffect(() => {
    if (!selected && names.length > 0) setSelected(names[0]);
  }, [names, selected]);

  const { data: html, isFetching, error } = useDashboardHtml(selected);

  if (names.length === 0) {
    return (
      <>
        <Header />
        {health === null ? (
          <Banner
            variant="danger"
            message="No se puede conectar al backend. Verifica que el servicio esté corriendo."
          />
        ) : (
          <EmptyState
            title="Aún no hay modelos entrenados"
            icon="trophy"
            help="El backend responde, pero todavía no hay variedades con modelo en el registry. Entrená al menos una (o recargá modelos si el entrenamiento ya terminó) para ver su reporte."
          />
        )}
      </>
    );
  }

  return (
    <>
      <Header />

      <SectionTitle>Variedad</SectionTitle>
      <div className="max-w-sm">
        <Select
          label="Variedad"
          hideLabel
          value={selected ?? ''}
          options={names}
          onChange={setSelected}
        />
      </div>

      {isFetching ? <Spinner text={`Cargando reporte de ${selected}...`} /> : null}

      {error ? <Banner variant="danger" message={errorMessage(error)} /> : null}

      {!isFetching && !error && html === '' ? (
        <EmptyState
          title={`Sin reporte disponible para ${selected}`}
          icon="trophy"
          help="El reporte (Winner_<VARIEDAD>.html) se genera al entrenar el modelo. Pedí a Data Science entrenar esta variedad."
        />
      ) : null}

      {html ? (
        <>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <p className="caption">
              <strong>Variedad:</strong> <code>{selected}</code> · <strong>Tamaño:</strong>{' '}
              <code>{Math.round(new Blob([html]).size / 1024)} KB</code> · <strong>Origen:</strong>{' '}
              MLflow artifact
            </p>
            <div className="flex gap-2">
              <Button
                onClick={() =>
                  downloadBlob(new Blob([html], { type: 'text/html' }), `Winner_${selected}.html`)
                }
              >
                <Icon name="download" size={15} />
                Descargar HTML
              </Button>
              <Button
                onClick={() =>
                  void queryClient.invalidateQueries({
                    queryKey: queryKeys.dashboardHtml(selected ?? ''),
                  })
                }
              >
                <Icon name="refresh" size={15} />
                Recargar
              </Button>
            </div>
          </div>

          <SectionTitle>Reporte</SectionTitle>
          <iframe
            title={`Reporte del modelo ${selected}`}
            srcDoc={html}
            sandbox="allow-scripts allow-popups"
            className="card w-full"
            style={{ height: IFRAME_HEIGHT }}
          />
          <p className="caption mt-2">
            Este reporte se genera automáticamente por el servicio de entrenamiento
            (<code>ml_training</code>) tras cada nuevo entrenamiento y se versiona como artifact de
            MLflow.
          </p>
        </>
      ) : null}
    </>
  );
}

const Header = () => (
  <PageHeader
    title="Reporte por variedad"
    subtitle="Tarjeta gerencial generada durante el entrenamiento: veredicto, KPIs y comparativos."
  />
);
