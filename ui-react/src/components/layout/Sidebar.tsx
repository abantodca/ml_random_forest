/**
 * Barra lateral: marca, navegacion por trabajo y la unica accion global.
 *
 * Lo que NO esta aca es deliberado: el estado del backend ya no ocupa el lugar
 * mas visible del menu (era lo primero que veia un director y no le sirve para
 * nada cuando funciona) — se movio a la barra de estado del pie. Aca solo queda
 * una senal cuando algo esta caido.
 */

import { NavLink } from 'react-router-dom';

import { useHealth, useReloadModels } from '@/hooks/useHealth';
import { Button } from '@/components/ui/controls';
import { Icon } from './icons';
import { NAV_GROUPS } from './navigation';

const APP_VERSION = 'v1.3.0';

/** Solo se muestra cuando hay algo que reportar: silencio si todo esta bien. */
function HealthAlert() {
  const { data: health, isPending } = useHealth();

  if (isPending || (health && health.isHealthy && health.mlflowConnected)) return null;

  return !health ? (
    <p className="sidebar-status text-[#FCA5A5]" role="alert">
      <Icon name="error" size={13} className="mr-1 inline align-[-2px]" />
      API desconectada — los datos pueden estar vencidos
    </p>
  ) : (
    <p className="sidebar-status text-[#FCD34D]" role="status">
      <Icon name="alert" size={13} className="mr-1 inline align-[-2px]" />
      MLflow desconectado — no se pueden cargar modelos nuevos
    </p>
  );
}

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const reload = useReloadModels();

  return (
    <nav className="sidebar flex h-full w-64 shrink-0 flex-col gap-4 overflow-y-auto p-4">
      <div className="sidebar-brand">
        <span className="sidebar-mark" aria-hidden="true">
          <Icon name="leaf" size={17} />
        </span>
        <div>
          <p className="text-[0.95rem] font-bold leading-tight text-white">RND Forest</p>
          <p className="text-[0.7rem] text-[var(--dark-text-faint)]">
            Pronóstico de productividad
          </p>
        </div>
      </div>

      <HealthAlert />

      <div className="flex flex-col gap-4">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <p className="sidebar-group">{group.label}</p>
            <ul className="flex flex-col gap-0.5">
              {group.pages.map((page) => (
                <li key={page.path}>
                  <NavLink
                    to={page.path}
                    end={page.path === '/'}
                    className="sidebar-link"
                    title={page.hint}
                    onClick={onNavigate}
                  >
                    <Icon name={page.icon} size={17} />
                    {page.title}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>

      <div className="mt-auto flex flex-col gap-2 pt-4">
        <Button
          variant="default"
          className="sidebar-btn"
          fullWidth
          loading={reload.isPending}
          onClick={() => reload.mutate()}
          title="Vuelve a leer el registry de MLflow y recarga los modelos en memoria"
        >
          {!reload.isPending && <Icon name="refresh" size={15} />}
          Recargar modelos
        </Button>
        <p className="text-[0.7rem] text-[var(--dark-text-faint)]">Sistema RND · {APP_VERSION}</p>
      </div>
    </nav>
  );
}
