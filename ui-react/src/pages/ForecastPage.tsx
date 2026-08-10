/**
 * Pronosticar — grilla editable estilo Excel + historial.
 *
 * **1 fila = pronóstico individual · N filas = lote.** Se teclea o se pega
 * desde Excel, se valida inline y se predice y guarda el lote en un paso.
 *
 * La aclaracion de que aca se predice (y no se carga la cosecha ya ocurrida)
 * es la confusion mas cara del flujo, asi que vive en el subtitulo de la pagina
 * en vez de en un banner de cuatro lineas que se lee una vez y despues estorba.
 */

import { Banner, EmptyState, PageHeader } from '@/components/layout/primitives';
import { HistoryTab } from '@/components/forecast/HistoryTab';
import { NewForecastTab } from '@/components/forecast/NewForecastTab';
import { Tabs } from '@/components/ui/Tabs';
import { useHealth } from '@/hooks/useHealth';
import { useVarietyNames } from '@/hooks/useVarieties';

export function ForecastPage() {
  const allNames = useVarietyNames();
  const { data: health } = useHealth();

  if (allNames.length === 0) {
    return (
      <>
        <Header />
        {health === null ? (
          <Banner
            variant="danger"
            message="No hay conexión con el backend. Verificá que el servicio esté corriendo."
          />
        ) : (
          <EmptyState
            title="Todavía no hay modelos para pronosticar"
            icon="model_training"
            help={
              <>
                El backend responde, pero ninguna variedad tiene modelo en el registry. Si el
                entrenamiento está en curso, esperá a que termine y usá{' '}
                <strong>Recargar modelos</strong> en el menú lateral.
              </>
            }
          />
        )}
      </>
    );
  }

  return (
    <>
      <Header />
      <Tabs
        tabs={[
          {
            id: 'nuevo',
            label: 'Nuevo pronóstico',
            render: () => <NewForecastTab allNames={allNames} />,
          },
          { id: 'historial', label: 'Historial', render: () => <HistoryTab allNames={allNames} /> },
        ]}
      />
    </>
  );
}

const Header = () => (
  <PageHeader
    title="Pronosticar"
    subtitle="Productividad esperada para cosechas que todavía no ocurrieron. Si la cosecha ya pasó y tenés el KG/JR_H real, va en Precisión → Cargar cosecha real."
  />
);
