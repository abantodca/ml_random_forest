/**
 * Presenter de **Pronosticar** — ejecucion del lote y armado de resultados.
 *
 * Concentra la logica no-visual del workspace: agrupado por variedad,
 * ejecucion contra `/batch` (predice + guarda) y el view-model de resultados
 * (KPIs, tabla ordenada, histograma). El progreso se reporta por callback y
 * los errores se devuelven, de modo que la vista solo orqueste y renderice.
 */

import { DRIFT_BADGE, type DriftStatus, type Variant } from '@/core/constants';
import { errorMessage, isApiError } from '@/core/errors';
import type { BatchDriftReport, ForecastRecord } from '@/schemas/models';
import { createForecastBatch } from '@/services/forecastService';
import type { GridRow } from '@/services/gridSchema';
import { rowToRecord } from '@/services/payloadBuilder';

export interface PredRow {
  modelVersion?: string | null;
  modelRunId?: string | null;
  uncertaintyMethod?: string | null;
  uncertaintyScope?: string | null;
  id: number;
  variedad: string;
  fecha: string;
  fundo: string;
  formato: string;
  kgHa: number;
  kghoraPred: number;
  kgjnPred: number | null;
  confiabilidad: string;
  kghoraLo: number | null;
  kghoraHi: number | null;
  horasEfectivas: number | null;
}

export interface BatchRunResult {
  preds: PredRow[];
  records: ForecastRecord[];
  batchDrifts: Array<{ variety: string; drift: BatchDriftReport }>;
  errors: string[];
}

export type ProgressCallback = (fraction: number, text: string) => void;

/** Agrupa las filas por variedad conservando el orden de aparicion. */
function groupByVariety(rows: readonly GridRow[]): Array<[string, GridRow[]]> {
  const groups = new Map<string, GridRow[]>();
  for (const row of rows) {
    const bucket = groups.get(row.VARIEDAD);
    if (bucket) bucket.push(row);
    else groups.set(row.VARIEDAD, [row]);
  }
  return [...groups.entries()];
}

/**
 * Predice + guarda por variedad (reusa `/batch`).
 *
 * Los errores por variedad se acumulan en `result.errors` en lugar de abortar:
 * un lote de 3 variedades donde falla una debe guardar las otras dos.
 */
export async function executeBatch(
  rows: readonly GridRow[],
  onProgress?: ProgressCallback,
): Promise<BatchRunResult> {
  const result: BatchRunResult = { preds: [], records: [], batchDrifts: [], errors: [] };
  const groups = groupByVariety(rows);

  for (const [index, [variety, groupRows]] of groups.entries()) {
    onProgress?.((index + 1) / groups.length, `${variety} (${groupRows.length} filas)...`);

    let page;
    try {
      page = await createForecastBatch(variety, groupRows.map(rowToRecord));
    } catch (error) {
      if (!isApiError(error)) throw error;
      result.errors.push(`Error en **${variety}**: ${errorMessage(error)}`);
      continue;
    }

    if (page.batchDrift) result.batchDrifts.push({ variety, drift: page.batchDrift });

    for (const item of page.items) {
      result.preds.push({
        id: item.id,
        variedad: item.variety,
        fecha: item.fecha,
        fundo: item.fundo,
        formato: item.formato,
        kgHa: item.kgHa,
        kghoraPred: item.kghoraPred,
        modelVersion: item.modelVersion,
        modelRunId: item.modelRunId,
        uncertaintyMethod: item.uncertaintyMethod,
        uncertaintyScope: item.uncertaintyScope,
        kghoraLo: item.kghoraLo,
        kghoraHi: item.kghoraHi,
        horasEfectivas: item.horasEfectivas,
        kgjnPred: item.kgjnPred,
        confiabilidad: item.drift ? DRIFT_BADGE[item.drift.status] : '—',
      });
      result.records.push(item);
    }
  }
  return result;
}

export interface HistogramPoint {
  variedad: string;
  kghoraPred: number;
}

export interface ResultsVM {
  nPreds: number;
  avgKghora: number;
  nOk: number;
  nWarning: number;
  nAlert: number;
  flagged: number;
  flaggedVariant: Variant;
  alertMsg: string | null;
  warningMsg: string | null;
  rows: PredRow[];
  histogram: HistogramPoint[];
}

export function buildResultsVM(preds: readonly PredRow[], records: readonly ForecastRecord[]): ResultsVM {
  const counts: Record<DriftStatus, number> = { ok: 0, warning: 0, alert: 0 };
  for (const record of records) {
    if (record.drift) counts[record.drift.status] += 1;
  }
  const flagged = counts.warning + counts.alert;
  const kghoras = preds.map((p) => p.kghoraPred);

  let alertMsg: string | null = null;
  let warningMsg: string | null = null;
  if (counts.alert > 0) {
    alertMsg =
      `**${counts.alert} pronóstico(s) fuera del rango conocido** — ` +
      'los inputs están muy lejos del histórico de entrenamiento. ' +
      'Revisá la sección «Drift» abajo antes de usar estos pronósticos.';
  } else if (counts.warning > 0) {
    warningMsg =
      `**${counts.warning} pronóstico(s) con datos inusuales** — ` +
      'algunos inputs se alejan del rango usual. Revisá el detalle de drift.';
  }

  return {
    nPreds: preds.length,
    avgKghora: kghoras.length ? kghoras.reduce((a, b) => a + b, 0) / kghoras.length : 0,
    nOk: counts.ok,
    nWarning: counts.warning,
    nAlert: counts.alert,
    flagged,
    flaggedVariant: flagged ? 'warning' : 'success',
    alertMsg,
    warningMsg,
    rows: [...preds],
    histogram: records.map((record) => ({
      variedad: record.variety,
      kghoraPred: record.kghoraPred,
    })),
  };
}

/** Resumen pre-prediccion: n filas + variedades involucradas. `null` si vacio. */
export function preSummaryText(rows: readonly GridRow[]): string | null {
  if (rows.length === 0) return null;
  const varieties = [...new Set(rows.map((r) => r.VARIEDAD).filter(Boolean))].sort((a, b) =>
    a.localeCompare(b),
  );
  const list = varieties.slice(0, 5).map((v) => `\`${v}\``).join(', ');
  const suffix = varieties.length > 5 ? ` ... (+${varieties.length - 5} más)` : '';
  const filas = rows.length === 1 ? 'fila lista' : 'filas listas';
  const vars = varieties.length === 1 ? 'variedad' : 'variedades';
  return `**${rows.length}** ${filas} para predecir · **${varieties.length}** ${vars}: ${list}${suffix}`;
}
