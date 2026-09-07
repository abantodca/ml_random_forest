/**
 * Entidades del dominio (mirror de los DTOs del backend).
 *
 * Los `parse*` cumplen el rol de `Model.model_validate(d)` de Pydantic: aplican
 * defaults tolerantes y resuelven en el momento del parseo los campos que en
 * Python eran `@computed_field`. Al quedar precalculados, las vistas leen datos
 * planos e inmutables — memoizables sin recalcular en cada render.
 */

import type { DriftStatus } from '@/core/constants';
import {
  asArray,
  asBool,
  asInt,
  asIntOrNull,
  asNumber,
  asNumberOrNull,
  asRecord,
  asString,
  asStringOrNull,
  resolveMetric,
  requireNumber,
} from './primitives';

export type Confidence = 'alta' | 'media' | 'baja';

const MAE_KEYS = ['test_mae', 'mae', 'nested_cv_mae_mean'] as const;
const R2_KEYS = ['test_r2', 'r2', 'nested_cv_r2_mean'] as const;
const MAPE_KEYS = ['test_mape', 'mape', 'business_oof_mape'] as const;

const DRIFT_STATUSES: readonly string[] = ['ok', 'warning', 'alert'];

const asDriftStatus = (value: unknown): DriftStatus =>
  typeof value === 'string' && DRIFT_STATUSES.includes(value) ? (value as DriftStatus) : 'ok';

const asConfidence = (value: unknown): Confidence | null =>
  value === 'alta' || value === 'media' || value === 'baja' ? value : null;

/* ────────────────────────────── Variedades ────────────────────────────── */

export interface VarietyViewModel {
  readonly modelApproved?: boolean;
  readonly modelRunId?: string | null;
  readonly loadedVersion?: string | null;
  readonly name: string;
  readonly modelLoaded: boolean;
  readonly metrics: Record<string, unknown>;
  readonly version: number | null;
  readonly bestParams: Record<string, unknown>;
  /** Computados en el parseo (antes `@computed_field`). */
  readonly mae: number | null;
  readonly r2: number | null;
  readonly mape: number | null;
  readonly modelType: string;
}

/** `fallbackName` reemplaza a `name` cuando el backend no lo envia (mirror de `to_variety`). */
export function parseVariety(raw: unknown, fallbackName: string): VarietyViewModel {
  const data = asRecord(raw);
  const metrics = asRecord(data.metrics);
  const bestParams = asRecord(data.best_params);
  return Object.freeze({
    name: asString(data.name, fallbackName) || fallbackName,
    modelLoaded: asBool(data.model_loaded, false),
    modelApproved: asBool(data.model_approved, data.version != null),
    modelRunId: asStringOrNull(data.model_run_id),
    loadedVersion: asStringOrNull(data.loaded_version),
    metrics,
    version: asIntOrNull(data.version),
    bestParams,
    mae: resolveMetric(metrics, MAE_KEYS),
    r2: resolveMetric(metrics, R2_KEYS),
    mape: resolveMetric(metrics, MAPE_KEYS),
    modelType: asString(bestParams.model_type, '—') || '—',
  });
}

export interface Catalogs {
  readonly formatos: readonly string[];
  readonly formatoDefault: string;
  readonly fundos: readonly string[];
}

export function parseCatalogs(raw: unknown): Catalogs {
  const data = asRecord(raw);
  return Object.freeze({
    formatos: asArray(data.formatos).map((v) => asString(v)),
    formatoDefault: asString(data.formato_default),
    fundos: asArray(data.fundos).map((v) => asString(v)),
  });
}

/* ──────────────────────────────── Drift ───────────────────────────────── */

export interface TrainingWindow {
  readonly start: string;
  readonly end: string;
  readonly nSamples: number;
}

function parseTrainingWindow(raw: unknown): TrainingWindow {
  const data = asRecord(raw);
  return Object.freeze({
    start: asString(data.start),
    end: asString(data.end),
    nSamples: asInt(data.n_samples),
  });
}

export interface DriftPerFeature {
  readonly feature: string;
  readonly value: number | null;
  readonly valueStr: string | null;
  readonly baselineMedian: number | null;
  readonly baselineIqr: number | null;
  readonly baselineP05: number | null;
  readonly baselineP95: number | null;
  readonly baselineFreq: number | null;
  readonly zScore: number | null;
  readonly isUnseenCategory: boolean;
  readonly status: DriftStatus;
  readonly source: string;
}

function parseDriftPerFeature(raw: unknown): DriftPerFeature {
  const data = asRecord(raw);
  return Object.freeze({
    feature: asString(data.feature),
    value: asNumberOrNull(data.value),
    valueStr: asStringOrNull(data.value_str),
    baselineMedian: asNumberOrNull(data.baseline_median),
    baselineIqr: asNumberOrNull(data.baseline_iqr),
    baselineP05: asNumberOrNull(data.baseline_p05),
    baselineP95: asNumberOrNull(data.baseline_p95),
    baselineFreq: asNumberOrNull(data.baseline_freq),
    zScore: asNumberOrNull(data.z_score),
    isUnseenCategory: asBool(data.is_unseen_category),
    status: asDriftStatus(data.status),
    source: asString(data.source, 'history'),
  });
}

export interface DriftReport {
  readonly score: number;
  readonly status: DriftStatus;
  readonly verdict: string;
  readonly trainingWindow: TrainingWindow;
  readonly perFeature: readonly DriftPerFeature[];
}

export function parseDriftReport(raw: unknown): DriftReport | null {
  if (raw === null || raw === undefined) return null;
  const data = asRecord(raw);
  return Object.freeze({
    score: asNumber(data.score),
    status: asDriftStatus(data.status),
    verdict: asString(data.verdict),
    trainingWindow: parseTrainingWindow(data.training_window),
    perFeature: asArray(data.per_feature).map(parseDriftPerFeature),
  });
}

export interface BatchFeatureDrift {
  readonly feature: string;
  readonly kind: 'numeric' | 'categorical';
  readonly psi: number;
  readonly psiStatus: DriftStatus;
  readonly ksStatistic: number | null;
  readonly ksPvalue: number | null;
  readonly chi2Statistic: number | null;
  readonly chi2Pvalue: number | null;
  readonly method: string;
  readonly status: DriftStatus;
  readonly nBaseline: number | null;
  readonly nObserved: number;
  readonly source: string;
  readonly unseenCategories: number;
}

function parseBatchFeatureDrift(raw: unknown): BatchFeatureDrift {
  const data = asRecord(raw);
  return Object.freeze({
    feature: asString(data.feature),
    kind: data.kind === 'categorical' ? ('categorical' as const) : ('numeric' as const),
    psi: asNumber(data.psi),
    psiStatus: asDriftStatus(data.psi_status),
    ksStatistic: asNumberOrNull(data.ks_statistic),
    ksPvalue: asNumberOrNull(data.ks_pvalue),
    chi2Statistic: asNumberOrNull(data.chi2_statistic),
    chi2Pvalue: asNumberOrNull(data.chi2_pvalue),
    method: asString(data.method, 'psi'),
    status: asDriftStatus(data.status),
    nBaseline: asIntOrNull(data.n_baseline),
    nObserved: asInt(data.n_observed),
    source: asString(data.source, 'history'),
    unseenCategories: asInt(data.unseen_categories),
  });
}

export interface RowStatusCounts {
  readonly ok: number;
  readonly warning: number;
  readonly alert: number;
}

export interface BatchDriftReport {
  readonly nRows: number;
  readonly score: number;
  readonly status: DriftStatus;
  readonly verdict: string;
  readonly trainingWindow: TrainingWindow;
  readonly perFeature: readonly BatchFeatureDrift[];
  readonly rowStatusCounts: RowStatusCounts;
}

export function parseBatchDriftReport(raw: unknown): BatchDriftReport | null {
  if (raw === null || raw === undefined) return null;
  const data = asRecord(raw);
  const counts = asRecord(data.row_status_counts);
  return Object.freeze({
    nRows: asInt(data.n_rows),
    score: asNumber(data.score),
    status: asDriftStatus(data.status),
    verdict: asString(data.verdict),
    trainingWindow: parseTrainingWindow(data.training_window),
    perFeature: asArray(data.per_feature).map(parseBatchFeatureDrift),
    rowStatusCounts: Object.freeze({
      ok: asInt(counts.ok),
      warning: asInt(counts.warning),
      alert: asInt(counts.alert),
    }),
  });
}

/** Texto a mostrar en la tabla de drift — formato adecuado por tipo. */
export function driftDisplayValue(feature: DriftPerFeature): string {
  if (feature.valueStr !== null) return feature.valueStr;
  if (feature.value === null) return '—';
  return feature.value.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

/* ────────────────────────────── Pronosticos ───────────────────────────── */

export interface ForecastRecord {
  readonly modelName?: string | null;
  readonly modelVersion?: string | null;
  readonly modelRunId?: string | null;
  readonly uncertaintyMethod?: string | null;
  readonly uncertaintyScope?: string | null;

  readonly id: number;
  readonly variety: string;
  readonly fecha: string;
  readonly externalId: string | null;
  readonly kgHa: number;
  readonly indusPct: number | null;
  readonly dpc: number;
  readonly pBaya: number | null;
  readonly ha: number;
  readonly diaCosecha: number;
  readonly formato: string;
  readonly fundo: string;
  readonly horasEfectivas: number | null;
  readonly kghoraPred: number;
  readonly kgjnPred: number | null;
  readonly kghoraStd: number | null;
  readonly kghoraLo: number | null;
  readonly kghoraHi: number | null;
  readonly confidence: Confidence | null;
  readonly createdAt: string;
  readonly updatedAt: string;
  readonly drift: DriftReport | null;
}

export function parseForecast(raw: unknown): ForecastRecord {
  const data = asRecord(raw);
  return Object.freeze({
    id: asInt(data.id),
    variety: asString(data.variety),
    fecha: asString(data.fecha),
    externalId: asStringOrNull(data.external_id),
    kgHa: asNumber(data['kg_ha']),
    indusPct: asNumberOrNull(data.indus_pct),
    dpc: asNumber(data.dpc),
    pBaya: asNumberOrNull(data.p_baya),
    ha: asNumber(data.ha),
    diaCosecha: asInt(data.dia_cosecha),
    formato: asString(data.formato, 'FRESCO') || 'FRESCO',
    fundo: asString(data.fundo),
    horasEfectivas: asNumberOrNull(data.horas_efectivas),
    kghoraPred: requireNumber(data.kghora_pred, 'kghora_pred'),
    kgjnPred: asNumberOrNull(data.kgjn_pred),
    modelName: asStringOrNull(data.model_name),
    modelVersion: asStringOrNull(data.model_version),
    modelRunId: asStringOrNull(data.model_run_id),
    uncertaintyMethod: asStringOrNull(data.uncertainty_method),
    uncertaintyScope: asStringOrNull(data.uncertainty_scope),
    kghoraStd: asNumberOrNull(data.kghora_std),
    kghoraLo: asNumberOrNull(data.kghora_lo),
    kghoraHi: asNumberOrNull(data.kghora_hi),
    confidence: asConfidence(data.confidence),
    createdAt: asString(data.created_at),
    updatedAt: asString(data.updated_at),
    drift: parseDriftReport(data.drift),
  });
}

export interface ForecastListResult {
  readonly items: readonly ForecastRecord[];
  readonly total: number;
  readonly limit: number;
  readonly offset: number;
  readonly batchDrift: BatchDriftReport | null;
}

/** Acepta tanto `{items: [...]}` como `{records: [...]}` (mirror de `to_forecast_list`). */
export function parseForecastList(raw: unknown): ForecastListResult {
  const data = asRecord(raw);
  const rows = asArray(data.items ?? data.records);
  return Object.freeze({
    items: rows.map(parseForecast),
    total: asInt(data.total),
    limit: asInt(data.limit),
    offset: asInt(data.offset),
    batchDrift: parseBatchDriftReport(data.batch_drift),
  });
}

export interface PredictionResult {
  readonly modelName?: string | null;
  readonly modelVersion?: string | null;
  readonly modelRunId?: string | null;
  readonly uncertaintyMethod?: string | null;
  readonly uncertaintyScope?: string | null;

  readonly variety: string;
  readonly kghora: number;
  readonly kgjn: number | null;
  readonly kghoraStd: number | null;
  readonly kghoraLo: number | null;
  readonly kghoraHi: number | null;
  readonly confidence: Confidence | null;
  readonly inputs: Record<string, unknown>;
  readonly drift: DriftReport | null;
}

export function parsePrediction(
  raw: unknown,
  variety: string,
  inputs: Record<string, unknown>,
): PredictionResult {
  const data = asRecord(raw);
  return Object.freeze({
    variety: asString(data.variety, variety) || variety,
    kghora: requireNumber(data.kghora_pred, 'kghora_pred'),
    kgjn: asNumberOrNull(data.kgjn_pred),
    modelName: asStringOrNull(data.model_name),
    modelVersion: asStringOrNull(data.model_version),
    modelRunId: asStringOrNull(data.model_run_id),
    uncertaintyMethod: asStringOrNull(data.uncertainty_method),
    uncertaintyScope: asStringOrNull(data.uncertainty_scope),
    kghoraStd: asNumberOrNull(data.kghora_std),
    kghoraLo: asNumberOrNull(data.kghora_lo),
    kghoraHi: asNumberOrNull(data.kghora_hi),
    confidence: asConfidence(data.confidence),
    inputs,
    drift: parseDriftReport(data.drift),
  });
}

/* ─────────────────────────── Datos reales / accuracy ──────────────────── */

export interface HistoricalObservation {
  readonly id: number;
  readonly variety: string;
  readonly fundo: string;
  readonly formato: string;
  readonly fecha: string;
  readonly kgHa: number;
  readonly kgJrH: number;
  readonly dpc: number | null;
  readonly indusPct: number | null;
  readonly pBaya: number | null;
  readonly ha: number | null;
  readonly diaCosecha: number | null;
  readonly createdAt: string;
}

export function parseHistoricalObservation(raw: unknown): HistoricalObservation {
  const data = asRecord(raw);
  return Object.freeze({
    id: asInt(data.id),
    variety: asString(data.variety),
    fundo: asString(data.fundo),
    formato: asString(data.formato),
    fecha: asString(data.fecha),
    kgHa: asNumber(data['kg_ha']),
    kgJrH: asNumber(data['kg_jr_h']),
    dpc: asNumberOrNull(data.dpc),
    indusPct: asNumberOrNull(data.indus_pct),
    pBaya: asNumberOrNull(data.p_baya),
    ha: asNumberOrNull(data.ha),
    diaCosecha: asIntOrNull(data.dia_cosecha),
    createdAt: asString(data.created_at),
  });
}

/**
 * Pronostico emparejado con su valor realizado + descomposicion de error.
 *
 * Identidad exacta: `errorTotal = errorData + errorModel`, donde `predOnReal`
 * es la prediccion re-evaluada con el KG/HA REAL. `predOnReal === null` cuando
 * no se pudo recalcular (la UI degrada a solo error total).
 */
export interface AccuracyPoint {
  readonly variety: string;
  readonly fundo: string;
  readonly formato: string;
  readonly fecha: string;
  readonly predOriginal: number;
  readonly real: number;
  readonly predOnReal: number | null;
  readonly errorTotal: number;
  readonly errorModel: number | null;
  readonly errorData: number | null;
  readonly absPctError: number | null;
}

export function buildAccuracyPoint(input: {
  variety: string;
  fundo: string;
  formato: string;
  fecha: string;
  predOriginal: number;
  real: number;
  predOnReal: number | null;
}): AccuracyPoint {
  const errorTotal = input.predOriginal - input.real;
  return Object.freeze({
    ...input,
    errorTotal,
    errorModel: input.predOnReal === null ? null : input.predOnReal - input.real,
    errorData: input.predOnReal === null ? null : input.predOriginal - input.predOnReal,
    absPctError: input.real === 0 ? null : (Math.abs(errorTotal) / input.real) * 100,
  });
}

/** Cierre semanal (ISO): suma proyectada vs suma real de una semana. */
export interface WeekAggregate {
  readonly week: string;
  readonly projSum: number;
  readonly realSum: number;
  readonly n: number;
  readonly pctDiff: number | null;
}

export function buildWeekAggregate(week: string, projSum: number, realSum: number, n: number): WeekAggregate {
  return Object.freeze({
    week,
    projSum,
    realSum,
    n,
    pctDiff: realSum === 0 ? null : ((projSum - realSum) / realSum) * 100,
  });
}

/* ─────────────────────────────── Health ───────────────────────────────── */

export interface ServiceHealth {
  readonly status: string;
  readonly mlflowConnected: boolean;
  readonly databaseConnected: boolean;
  readonly modelsLoaded: number;
  readonly modelsAvailable: number;
  readonly totalVarieties: number;
  readonly isHealthy: boolean;
}

export function parseHealth(raw: unknown): ServiceHealth {
  const data = asRecord(raw);
  const status = asString(data.status);
  return Object.freeze({
    status,
    mlflowConnected: asBool(data.mlflow_connected),
    databaseConnected: asBool(data.database_connected),
    modelsLoaded: asInt(data.models_loaded),
    modelsAvailable: asInt(data.models_available),
    totalVarieties: asInt(data.total_varieties),
    isHealthy: status === 'healthy' || status === 'ok',
  });
}
