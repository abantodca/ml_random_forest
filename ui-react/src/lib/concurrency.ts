/**
 * Ejecuta `task` sobre cada item con como maximo `limit` requests en vuelo.
 *
 * Reemplaza al `ThreadPoolExecutor(max_workers=N)` del UI Streamlit: preserva
 * el orden de entrada en la salida y evita abrir una request por variedad de
 * golpe cuando el registry tiene muchas.
 */
export async function mapWithConcurrency<TIn, TOut>(
  items: readonly TIn[],
  limit: number,
  task: (item: TIn, index: number) => Promise<TOut>,
): Promise<TOut[]> {
  if (items.length === 0) return [];

  const results = new Array<TOut>(items.length);
  const workers = Math.max(1, Math.min(limit, items.length));
  let cursor = 0;

  const run = async (): Promise<void> => {
    while (cursor < items.length) {
      const index = cursor++;
      results[index] = await task(items[index], index);
    }
  };

  await Promise.all(Array.from({ length: workers }, run));
  return results;
}

/** Parte una lista en trozos de tamano fijo (paginado de los batch dry-run). */
export function chunk<T>(items: readonly T[], size: number): T[][] {
  const output: T[][] = [];
  for (let i = 0; i < items.length; i += size) output.push(items.slice(i, i + size));
  return output;
}
