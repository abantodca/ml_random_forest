/** Excepciones de aplicacion para errores del backend (mirror de app/core/exceptions.py). */

/** No se puede conectar al backend API (red caida, timeout, DNS). */
export class ApiConnectionError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'ApiConnectionError';
  }
}

/** El backend devolvio un error HTTP o un cuerpo inesperado. */
export class ApiResponseError extends Error {
  readonly detail: string;
  readonly statusCode: number;

  constructor(detail: string, statusCode = 0) {
    super(detail);
    this.name = 'ApiResponseError';
    this.detail = detail;
    this.statusCode = statusCode;
  }
}

export const isApiError = (error: unknown): error is ApiConnectionError | ApiResponseError =>
  error instanceof ApiConnectionError || error instanceof ApiResponseError;

/** Texto corto y en espanol para pintar en pantalla, venga de donde venga el error. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiResponseError) return error.detail;
  if (error instanceof Error) return error.message;
  return String(error);
}
