/** Descriptive error bands; these do not authorize business use. */
import { fmt, fmtPct } from '@/core/format';
export const JORNADA_HORAS = 8;
export const MAPE_APTO = 10;
export const MAPE_LIMITE = 20;
export type ReadingStatus = 'ok' | 'warning' | 'alert' | 'unknown';
export type BiasDirection = 'sobreestima' | 'subestima' | 'equilibrado';
export interface AccuracyInput {
  readonly mape: number | null;
  readonly mae: number;
  readonly bias: number;
  readonly n: number;
  readonly nMape?: number;
}
export interface AccuracyReading extends AccuracyInput {
  readonly status: ReadingStatus;
  readonly verdict: string;
  readonly headline: string;
  readonly detail: string;
  readonly confidenceNote: string;
  readonly direction: BiasDirection;
  readonly directionNote: string;
  readonly kgPorJornal: number;
}
const VERDICT: Record<ReadingStatus, string> = {
  ok: 'Error observado bajo', warning: 'Error observado intermedio',
  alert: 'Error observado alto', unknown: 'Evidencia insuficiente',
};
export function riskLevel(mape: number | null): ReadingStatus {
  return mape === null || !Number.isFinite(mape) ? 'unknown' : mape < MAPE_APTO ? 'ok' : mape < MAPE_LIMITE ? 'warning' : 'alert';
}
export function readAccuracy({ mape, mae, bias, n, nMape = n }: AccuracyInput): AccuracyReading {
  const status = n === 0 ? 'unknown' : riskLevel(mape);
  const direction = bias > 0 ? 'sobreestima' : bias < 0 ? 'subestima' : 'equilibrado';
  const directionNote = n === 0 ? 'Sin observaciones.' : `Sesgo descriptivo: proyectado menos real, ${fmt(bias)} kg/jornal-hora. No determina por sí solo el coste operativo.`;
  return { mape, mae, bias, n, nMape, status, verdict: VERDICT[status],
    headline: n === 0 ? 'No hay pares elegibles en este periodo' : `Error porcentual observado: ${fmtPct(mape)} sobre ${nMape} pares válidos.`,
    detail: 'La aprobación de uso requiere validación temporal, horizonte y restricciones del modelo. Los umbrales 10/20% son referencias descriptivas.',
    confidenceNote: `${n} pares; ${nMape} válidos para MAPE. El tamaño de muestra no acredita representatividad ni confianza estadística.`,
    direction, directionNote, kgPorJornal: mae * JORNADA_HORAS };
}
export interface QualityInput { readonly r2: number | null; readonly mape: number | null; readonly mae: number | null }
export function readQuality({ r2, mape, mae }: QualityInput) {
  const status = riskLevel(mape);
  return { status, verdict: VERDICT[status],
    explained: r2 === null ? 'R² no disponible.' : r2 < 0 ? `R² ${fmt(r2, 3)}: peor que la referencia constante de la evaluación.` : `R² reportado: ${fmt(r2, 3)}; consultar el protocolo de evaluación.`,
    errorNote: `MAE ${fmt(mae)} kg/jornal-hora · MAPE ${fmtPct(mape)}. Métricas del registro; no acreditan aprobación operativa.` };
}
export const mean = (values: readonly number[]): number => values.length ? values.reduce((a,b) => a+b,0)/values.length : 0;
export const meanAvailable = (values: readonly (number | null)[]): number | null => {
  const valid = values.filter((v): v is number => v !== null && Number.isFinite(v));
  return valid.length ? mean(valid) : null;
};
