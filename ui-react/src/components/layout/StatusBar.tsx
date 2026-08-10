/**
 * Barra de estado del pie.
 *
 * La infraestructura (API, MLflow, base de datos) importa cuando falla, no
 * cuando funciona: por eso dejo de ocupar cuatro tarjetas en la portada y vive
 * aca, en una linea, con el diagnostico completo a un clic.
 *
 * El estado nunca se comunica solo con color: cada punto lleva su etiqueta.
 */

import { Link } from 'react-router-dom';

import { useHealth } from '@/hooks/useHealth';
import { SYSTEM_PAGE } from './navigation';

function Item({ ok, label, value }: { ok: boolean | null; label: string; value: string }) {
  const tone = ok === null ? '' : ok ? 'ok' : 'bad';
  return (
    <span className={tone}>
      <span className="dot" aria-hidden="true" />
      <span className="text-[var(--color-ink-muted)]">{label}:</span>{' '}
      <span className="font-semibold">{value}</span>
    </span>
  );
}

export function StatusBar() {
  const { data: health, isPending } = useHealth();

  if (isPending) {
    return (
      <footer className="statusbar no-print">
        <span>
          <span className="spinner mr-2 align-[-1px]" aria-hidden="true" />
          Consultando el estado del sistema…
        </span>
      </footer>
    );
  }

  return (
    <footer className="statusbar no-print">
      <Item ok={Boolean(health?.isHealthy)} label="API" value={health?.isHealthy ? 'operativa' : 'sin respuesta'} />
      <Item
        ok={health ? health.mlflowConnected : false}
        label="MLflow"
        value={health?.mlflowConnected ? 'conectado' : 'desconectado'}
      />
      <Item
        ok={health ? health.databaseConnected : false}
        label="Base de datos"
        value={health?.databaseConnected ? 'conectada' : 'desconectada'}
      />
      <span>
        <span className="text-[var(--color-ink-muted)]">Modelos cargados:</span>{' '}
        <span className="font-semibold">
          {health ? `${health.modelsLoaded} de ${health.totalVarieties}` : '—'}
        </span>
      </span>
      <Link className="ml-auto" to={SYSTEM_PAGE.path}>
        Diagnóstico del sistema
      </Link>
    </footer>
  );
}
