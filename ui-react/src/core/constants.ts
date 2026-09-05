/** Constantes globales del frontend (paleta, timeouts, columnas). */

export const DEFAULT_API_BASE_PATH = '/api';
export const DEFAULT_TIMEOUT_HEALTH = 5;
export const DEFAULT_TIMEOUT_READ = 10;
export const DEFAULT_TIMEOUT_WRITE = 15;
export const DEFAULT_TIMEOUT_BATCH = 60;
export const API_BATCH_MAX_ROWS = 1000;

export const DEFAULT_CACHE_TTL_HEALTH = 60;
export const DEFAULT_CACHE_TTL_VARIETIES = 120;
export const DEFAULT_CACHE_TTL_FORECASTS = 30;
export const CACHE_TTL_DASHBOARD_HTML = 900;

export const LONGITUD_VISIBLE_API_URL = 22;

/** Maximo de detalles de variedad pedidos en paralelo (mirror de WORKERS_VARIETY_DETAIL_MAX). */
export const WORKERS_VARIETY_DETAIL_MAX = 10;

/**
 * La paleta ya no vive aca: los colores de interfaz son tokens CSS
 * (`styles/index.css`) y los de serie estan en `components/charts/theme.ts`,
 * que es el unico lugar donde se decide con que color se pinta un dato.
 */

export const COLUMNAS_REQUERIDAS = [
  'VARIEDAD',
  'FECHA',
  'KG/HA',
  'DPC',
  'HA',
  'DIA_COSECHA',
  'FORMATO',
  'FUNDO',
] as const;

export const COLUMNAS_OPCIONALES = ['%INDUS', 'P/BAYA', 'HORAS_EFECTIVAS', 'EXTERNAL_ID'] as const;

/** Variantes semanticas compartidas por KPI cards, insight cards y banners. */
export type Variant = 'success' | 'warning' | 'danger' | 'primary' | 'accent' | 'info';

export type DriftStatus = 'ok' | 'warning' | 'alert';

/**
 * Etiquetas de drift SIN emoji: el color y el icono los pone el componente
 * (`Badge`, `Banner`), no la cadena — asi el mismo texto sirve en una tabla,
 * en un titulo y en una exportacion a Excel.
 */
export const DRIFT_BADGE: Record<DriftStatus, string> = {
  ok: 'Normal',
  warning: 'Atención',
  alert: 'Fuera de rango',
};

export const DRIFT_STATUS_LABEL: Record<DriftStatus, string> = {
  ok: 'Dentro de lo normal',
  warning: 'Atención',
  alert: 'Fuera de rango',
};

export const DRIFT_STATUS_VARIANT: Record<DriftStatus, Variant> = {
  ok: 'success',
  warning: 'warning',
  alert: 'danger',
};

export const DRIFT_STATUS_HEADER: Record<DriftStatus, string> = {
  ok: 'Entradas dentro de referencia',
  warning: 'Entradas inusuales',
  alert: 'Entradas fuera de referencia',
};

/**
 * Que significa cada estado para quien va a usar el numero. El drift mide si
 * los datos que se mandan a predecir se parecen a los que vio el modelo al
 * entrenar: cuando no se parecen, la prediccion es una extrapolacion.
 */
export const DRIFT_STATUS_MEANING: Record<DriftStatus, string> = {
  ok: 'Los datos enviados se parecen a los del entrenamiento: esto no acredita precisión predictiva.',
  warning:
    'Algunos datos enviados son inusuales respecto del histórico. Conviene contrastar el resultado con criterio agronómico.',
  alert:
    'Los datos enviados se alejan de la referencia de entrenamiento. Revise la extrapolación y la evidencia de precisión por separado.',
};
