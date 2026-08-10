/**
 * Cliente HTTP minimalista para el backend FastAPI.
 *
 * Solo se ocupa del transporte: construye URLs, ejecuta requests y normaliza
 * errores en `ApiConnectionError` / `ApiResponseError`. La traduccion
 * JSON → entidades vive en `src/schemas`.
 */

import { config } from '@/core/config';
import { ApiConnectionError, ApiResponseError } from '@/core/errors';

export const XLSX_MIME =
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';

export type QueryParams = Record<string, string | number | boolean | undefined | null>;

interface RequestOptions {
  /** Timeout en segundos (los mismos escalones que la UI Streamlit). */
  timeout: number;
  params?: QueryParams;
  json?: unknown;
  body?: BodyInit;
  signal?: AbortSignal;
}

function buildUrl(path: string, params?: QueryParams): string {
  const base = `${config.apiBasePath}${path}`;
  if (!params) return base;
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue;
    search.append(key, String(value));
  }
  const qs = search.toString();
  return qs ? `${base}?${qs}` : base;
}

/**
 * Une el `AbortSignal` del caller (TanStack Query lo pasa al cancelar) con el
 * timeout propio, para que la request muera por cualquiera de los dos motivos.
 */
function mergeSignals(timeoutSeconds: number, external?: AbortSignal): AbortSignal {
  const timeout = AbortSignal.timeout(timeoutSeconds * 1000);
  return external ? AbortSignal.any([timeout, external]) : timeout;
}

async function extractErrorDetail(response: Response, fallback: string): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === 'object') {
      const record = body as Record<string, unknown>;
      const detail = record.message ?? record.detail;
      if (typeof detail === 'string' && detail) return detail;
    }
  } catch {
    // Cuerpo no-JSON: nos quedamos con el fallback.
  }
  return fallback;
}

async function execute(
  method: string,
  path: string,
  { timeout, params, json, body, signal }: RequestOptions,
): Promise<Response> {
  const headers: HeadersInit = json === undefined ? {} : { 'Content-Type': 'application/json' };
  try {
    return await fetch(buildUrl(path, params), {
      method,
      headers,
      body: json === undefined ? body : JSON.stringify(json),
      signal: mergeSignals(timeout, signal),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'TimeoutError') {
      throw new ApiConnectionError(`Timeout de ${timeout}s en ${method} ${path}`);
    }
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiConnectionError(
      error instanceof Error ? error.message : `Fallo de red en ${method} ${path}`,
    );
  }
}

async function request<T>(method: string, path: string, options: RequestOptions): Promise<T> {
  const response = await execute(method, path, options);

  if (!response.ok) {
    const detail = await extractErrorDetail(
      response,
      `${response.status} ${response.statusText} en ${method} ${path}`,
    );
    throw new ApiResponseError(detail, response.status);
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new ApiResponseError(`Respuesta no JSON de ${method} ${path}`, response.status);
  }
  if (payload === null || typeof payload !== 'object') {
    throw new ApiResponseError(
      `Respuesta JSON invalida de ${method} ${path}: se esperaba un objeto`,
      response.status,
    );
  }
  return payload as T;
}

export const http = {
  get: <T>(path: string, options: RequestOptions): Promise<T> => request<T>('GET', path, options),

  post: <T>(path: string, options: RequestOptions): Promise<T> => request<T>('POST', path, options),

  patch: <T>(path: string, options: RequestOptions): Promise<T> =>
    request<T>('PATCH', path, options),

  delete: <T>(path: string, options: RequestOptions): Promise<T> =>
    request<T>('DELETE', path, options),

  /** Sube un archivo como `multipart/form-data` (campo `file`, igual que la API). */
  postFile: <T>(
    path: string,
    file: Blob,
    filename: string,
    options: RequestOptions,
  ): Promise<T> => {
    const form = new FormData();
    form.append('file', file, filename);
    return request<T>('POST', path, { ...options, body: form });
  },

  /** Variante para descargar texto/HTML; devuelve `(status, body)` sin lanzar por HTTP. */
  getText: async (
    path: string,
    options: RequestOptions,
  ): Promise<{ status: number; text: string }> => {
    const response = await execute('GET', path, options);
    return { status: response.status, text: await response.text() };
  },
};

/** Timeouts nombrados — reflejan los escalones declarados en la config. */
export const timeouts = {
  get health() {
    return config.timeoutHealth;
  },
  get read() {
    return config.timeoutRead;
  },
  get write() {
    return config.timeoutWrite;
  },
  get batch() {
    return config.timeoutBatch;
  },
};
