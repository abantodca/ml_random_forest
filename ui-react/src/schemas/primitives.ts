/** Coerciones tolerantes JSON → tipos del dominio (equivalente a los defaults de Pydantic). */

export const asNumber = (value: unknown, fallback = 0): number => {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return fallback;
};

export const asNumberOrNull = (value: unknown): number | null => {
  if (value === null || value === undefined || value === '') return null;
  const parsed = asNumber(value, Number.NaN);
  return Number.isFinite(parsed) ? parsed : null;
};

export const asInt = (value: unknown, fallback = 0): number => Math.trunc(asNumber(value, fallback));

export const asIntOrNull = (value: unknown): number | null => {
  const parsed = asNumberOrNull(value);
  return parsed === null ? null : Math.trunc(parsed);
};

export const asString = (value: unknown, fallback = ''): string =>
  typeof value === 'string' ? value : value === null || value === undefined ? fallback : String(value);

export const asStringOrNull = (value: unknown): string | null => {
  if (value === null || value === undefined || value === '') return null;
  return String(value);
};

export const asBool = (value: unknown, fallback = false): boolean =>
  typeof value === 'boolean' ? value : fallback;

export const asRecord = (value: unknown): Record<string, unknown> =>
  value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};

export const asArray = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);

/** Primer valor numerico presente entre los nombres candidatos; null si ninguno. */
export function resolveMetric(metrics: Record<string, unknown>, candidates: readonly string[]): number | null {
  for (const key of candidates) {
    const parsed = asNumberOrNull(metrics[key]);
    if (parsed !== null) return parsed;
  }
  return null;
}


/** Los valores obligatorios de negocio no admiten fallbacks silenciosos. */
export function requireNumber(value: unknown, field: string, minimum = 0): number {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < minimum) {
    throw new Error(`Respuesta inválida: ${field} debe ser un número finito >= ${minimum}`);
  }
  return value;
}
