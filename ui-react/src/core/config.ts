/**
 * Configuracion inmutable derivada del entorno.
 *
 * A diferencia del UI Streamlit (que lee `os.environ` en el server), aca el
 * bundle es estatico: la config llega en runtime por `window.__RND_CONFIG__`
 * (lo escribe el entrypoint del contenedor desde las env vars) y cae a las
 * variables `VITE_*` de build y, por ultimo, a los defaults.
 *
 * `apiBasePath` es una ruta relativa a proposito: nginx (prod) y el proxy de
 * Vite (dev) reenvian `/api/*` al FastAPI, de modo que el navegador nunca
 * cruza de origen y no hace falta tocar `CORS_ORIGINS` en la API.
 */

import {
  DEFAULT_API_BASE_PATH,
  DEFAULT_CACHE_TTL_FORECASTS,
  DEFAULT_CACHE_TTL_HEALTH,
  DEFAULT_CACHE_TTL_VARIETIES,
  DEFAULT_TIMEOUT_BATCH,
  DEFAULT_TIMEOUT_HEALTH,
  DEFAULT_TIMEOUT_READ,
  DEFAULT_TIMEOUT_WRITE,
} from './constants';

export interface RuntimeConfig {
  /** Prefijo de la API tal como lo ve el navegador (relativo => sin CORS). */
  apiBasePath: string;
  /** URL mostrada al usuario en diagnosticos (puede ser la interna del backend). */
  apiDisplayUrl: string;
  timeoutHealth: number;
  timeoutRead: number;
  timeoutWrite: number;
  timeoutBatch: number;
  cacheTtlHealth: number;
  cacheTtlVarieties: number;
  cacheTtlForecasts: number;
}

type RawConfig = Partial<Record<keyof RuntimeConfig, unknown>>;

declare global {
  interface Window {
    __RND_CONFIG__?: RawConfig;
  }
}

function readInt(raw: unknown, fallback: number, name: string): number {
  if (raw === undefined || raw === null || raw === '') return fallback;
  const value = Number(raw);
  if (!Number.isFinite(value) || !Number.isInteger(value) || value <= 0) {
    throw new Error(`La variable ${name} debe ser un entero > 0, recibido ${String(raw)}`);
  }
  return value;
}

function readBasePath(raw: unknown): string {
  const value = String(raw ?? DEFAULT_API_BASE_PATH).trim().replace(/\/+$/, '');
  if (!value) return DEFAULT_API_BASE_PATH;
  const isAbsolute = /^https?:\/\//i.test(value);
  if (!isAbsolute && !value.startsWith('/')) {
    throw new Error(`apiBasePath debe ser una ruta absoluta o una URL http(s), recibido ${value}`);
  }
  return value;
}

function buildConfig(): RuntimeConfig {
  const runtime: RawConfig = window.__RND_CONFIG__ ?? {};
  const env = import.meta.env;
  const pick = (key: keyof RuntimeConfig, viteKey: string): unknown =>
    runtime[key] ?? (env[viteKey as keyof typeof env] as unknown);

  const apiBasePath = readBasePath(pick('apiBasePath', 'VITE_API_BASE_PATH'));
  return {
    apiBasePath,
    apiDisplayUrl: String(pick('apiDisplayUrl', 'VITE_API_DISPLAY_URL') ?? apiBasePath),
    timeoutHealth: readInt(pick('timeoutHealth', 'VITE_TIMEOUT_HEALTH'), DEFAULT_TIMEOUT_HEALTH, 'timeoutHealth'),
    timeoutRead: readInt(pick('timeoutRead', 'VITE_TIMEOUT_READ'), DEFAULT_TIMEOUT_READ, 'timeoutRead'),
    timeoutWrite: readInt(pick('timeoutWrite', 'VITE_TIMEOUT_WRITE'), DEFAULT_TIMEOUT_WRITE, 'timeoutWrite'),
    timeoutBatch: readInt(pick('timeoutBatch', 'VITE_TIMEOUT_BATCH'), DEFAULT_TIMEOUT_BATCH, 'timeoutBatch'),
    cacheTtlHealth: readInt(pick('cacheTtlHealth', 'VITE_CACHE_TTL_HEALTH'), DEFAULT_CACHE_TTL_HEALTH, 'cacheTtlHealth'),
    cacheTtlVarieties: readInt(
      pick('cacheTtlVarieties', 'VITE_CACHE_TTL_VARIETIES'),
      DEFAULT_CACHE_TTL_VARIETIES,
      'cacheTtlVarieties',
    ),
    cacheTtlForecasts: readInt(
      pick('cacheTtlForecasts', 'VITE_CACHE_TTL_FORECASTS'),
      DEFAULT_CACHE_TTL_FORECASTS,
      'cacheTtlForecasts',
    ),
  };
}

/** Snapshot unico y congelado: la config no cambia durante la vida de la pagina. */
export const config: RuntimeConfig = Object.freeze(buildConfig());

/** Segundos → milisegundos (los TTL del backend se declaran en segundos). */
export const seconds = (value: number): number => value * 1000;
