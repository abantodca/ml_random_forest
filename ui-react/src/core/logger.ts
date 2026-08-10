/** Logger minimo con prefijo del servicio (mirror de app/core/logger.py). */

const PREFIX = '[rnd-forest-frontend]';

export const logger = {
  debug(message: string, ...args: unknown[]): void {
    if (import.meta.env.DEV) console.warn(`${PREFIX} ${message}`, ...args);
  },
  warn(message: string, ...args: unknown[]): void {
    console.warn(`${PREFIX} ${message}`, ...args);
  },
  error(message: string, ...args: unknown[]): void {
    console.error(`${PREFIX} ${message}`, ...args);
  },
};
