/**
 * Set de iconos de la aplicacion.
 *
 * Reemplaza a los emojis que venian del puerto de Streamlit: un emoji cambia de
 * forma y de color segun el sistema operativo, no hereda `currentColor` y a
 * tamano de eyebrow (0.7rem) se vuelve ruido. Estos son trazos de 24x24,
 * `stroke: currentColor`, sin dependencias externas ni fuentes de iconos.
 *
 * Convencion: geometria simple, remate redondeado, grosor 1.75 — coherente con
 * la densidad tipografica del sistema visual.
 */

export type IconName =
  // navegacion
  | 'dashboard'
  | 'edit_note'
  | 'monitoring'
  | 'model_training'
  | 'leaderboard'
  | 'settings'
  | 'refresh'
  // estado
  | 'check'
  | 'check_circle'
  | 'alert'
  | 'error'
  | 'info'
  | 'help'
  // acciones
  | 'upload'
  | 'download'
  | 'trash'
  | 'search'
  | 'plus'
  | 'save'
  | 'external'
  | 'menu'
  | 'close'
  | 'chevron_right'
  // dominio
  | 'trend_up'
  | 'trend_down'
  | 'target'
  | 'gauge'
  | 'calendar'
  | 'link'
  | 'database'
  | 'server'
  | 'flask'
  | 'leaf'
  | 'table'
  | 'trophy'
  | 'clock'
  | 'users'
  | 'eye';

const PATHS: Record<IconName, string> = {
  /* ── navegacion ─────────────────────────────────────────── */
  dashboard: 'M4 4h6v7H4zM14 4h6v4h-6zM14 12h6v8h-6zM4 15h6v5H4z',
  edit_note: 'M4 7h9M4 12h9M4 17h5M15.5 18.5 20 14l2 2-4.5 4.5H15.5z',
  monitoring: 'M4 4v16h16M7.5 14.5l3.5-4 3 2.5L20 7',
  model_training: 'M5 4h14v9H5zM12 6.5a2 2 0 1 0 0 4 2 2 0 0 0 0-4M4 17h16M7 20h10',
  leaderboard: 'M4 20h16M7.5 20v-6M12 20V6M16.5 20v-9',
  settings: 'M4 7h10M18 7h2M4 17h4M12 17h8M16 4.5v5M8 14.5v5',
  refresh: 'M20 12a8 8 0 1 1-2.5-5.8M20 4v4h-4',

  /* ── estado ─────────────────────────────────────────────── */
  check: 'M4.5 12.5 9.5 17.5 19.5 7',
  check_circle: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M8 12.2l2.7 2.8L16 9.5',
  alert: 'M12 4 2.7 20h18.6zM12 10v4.5M12 17.2v.6',
  error: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 8v5M12 15.7v.6',
  info: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 11v5.5M12 7.7v.6',
  help: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M9.7 9.6a2.4 2.4 0 1 1 2.9 2.7v1.6M12 16.9v.6',

  /* ── acciones ───────────────────────────────────────────── */
  upload: 'M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3M12 3.5v11M8 7.5 12 3.5l4 4',
  download: 'M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3M12 14.5v-11M8 10.5l4 4 4-4',
  trash: 'M4 6.5h16M9.5 6.5V4h5v2.5M6.5 6.5 7.5 20h9l1-13.5M10.5 10v6M13.5 10v6',
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14M16 16l4 4',
  plus: 'M12 5v14M5 12h14',
  save: 'M5 5h11l3 3v11H5zM8 5v5h7V5M8 19v-5h8v5',
  external: 'M14 4h6v6M20 4l-8 8M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5',
  menu: 'M4 7h16M4 12h16M4 17h16',
  close: 'M6 6l12 12M18 6 6 18',
  chevron_right: 'm9.5 5.5 6.5 6.5-6.5 6.5',

  /* ── dominio ────────────────────────────────────────────── */
  trend_up: 'M4 17.5 10 11l3.5 3.5L20 7M20 7h-4.5M20 7v4.5',
  trend_down: 'M4 7l6 6.5 3.5-3.5L20 17M20 17h-4.5M20 17v-4.5',
  target: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M12 11.4a.6.6 0 1 0 0 1.2.6.6 0 0 0 0-1.2',
  gauge: 'M3.5 18a8.5 8.5 0 1 1 17 0M12 18l4.2-4.7',
  calendar: 'M4 6.5h16V20H4zM4 10.5h16M8.5 3.5v4M15.5 3.5v4',
  link: 'M10.5 13.5a3.5 3.5 0 0 0 5 0l3-3a3.5 3.5 0 1 0-5-5l-1.2 1.2M13.5 10.5a3.5 3.5 0 0 0-5 0l-3 3a3.5 3.5 0 1 0 5 5l1.2-1.2',
  database:
    'M12 3c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3',
  server: 'M4 4.5h16v6H4zM4 13.5h16v6H4zM7.5 7.5h.6M7.5 16.5h.6',
  flask: 'M9 3.5h6M10 3.5v6L4.9 18a2 2 0 0 0 1.7 3h10.8a2 2 0 0 0 1.7-3L14 9.5v-6M7.5 15h9',
  leaf: 'M4 20c0-8.5 6-14 16-14 0 10-6.5 14-16 14zM9.5 18c1-4.5 3.5-7 7-9',
  table: 'M4 5h16v14H4zM4 10h16M10 10v9',
  trophy: 'M8 4h8v5a4 4 0 0 1-8 0zM8 5.5H5.2A3 3 0 0 0 8 8.5M16 5.5h2.8A3 3 0 0 1 16 8.5M12 13v4M9 20h6',
  clock: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 7.5V12l3 2',
  users:
    'M15.5 20v-1.5a4 4 0 0 0-4-4h-4a4 4 0 0 0-4 4V20M9.5 5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7M21 20v-1.5a4 4 0 0 0-3-3.9',
  eye: 'M2.5 12S6 6.5 12 6.5 21.5 12 21.5 12 18 17.5 12 17.5 2.5 12 2.5 12M12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5',
};

export interface IconProps {
  name: IconName;
  size?: number;
  /** Etiqueta accesible. Sin ella el icono es decorativo (`aria-hidden`). */
  title?: string;
  className?: string;
}

export function Icon({ name, size = 18, title, className }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      role={title ? 'img' : undefined}
      aria-hidden={title ? undefined : true}
      aria-label={title}
      focusable="false"
      className={className ? `shrink-0 ${className}` : 'shrink-0'}
    >
      {title ? <title>{title}</title> : null}
      <path d={PATHS[name]} />
    </svg>
  );
}
