/**
 * Presenter de la pagina **Modelos** — view-models del dashboard MLOps.
 *
 * Toma los `VarietyViewModel` crudos (metricas OOF, best-params del registry) y
 * los agrega en estructuras listas para render: cobertura, salud/sobreajuste y
 * los hiperparametros del campeon. Logica pura y testeable: la vista solo pinta
 * los campos (incluidas las `*Variant` ya resueltas).
 */

import { MAPE_APTO, MAPE_LIMITE } from '@/services/business';
import type { Variant } from '@/core/constants';
import { asNumberOrNull } from '@/schemas/primitives';
import type { VarietyViewModel } from '@/schemas/models';

const OVERFIT_MAE_THR_WARN = 0.15;
const OVERFIT_MAE_THR_BAD = 0.3;
const OVERFIT_R2_THR_WARN = 0.08;
const OVERFIT_R2_THR_BAD = 0.15;

/** `regressor__regressor__n_estimators` → `n_estimators` (legible). */
export const shortParam = (key: string): string =>
  key
    .replace('regressor__regressor__', '')
    .replace('regressor__', '')
    .replace('preprocessor__', '')
    .replaceAll('__', ' · ');

export interface CoverageVM {
  total: number;
  nWithModel: number;
  pending: number;
  coveragePct: number;
  coverageVariant: Variant;
  withModelVariant: Variant;
}

export function buildCoverageVM(varieties: readonly VarietyViewModel[]): CoverageVM {
  const total = varieties.length;
  const nWithModel = varieties.filter((v) => v.modelLoaded).length;
  const coveragePct = total ? (nWithModel / total) * 100 : 0;
  return {
    total,
    nWithModel,
    pending: total - nWithModel,
    coveragePct,
    coverageVariant: coveragePct >= 80 ? 'success' : coveragePct >= 50 ? 'warning' : 'danger',
    withModelVariant: nWithModel === total && total ? 'success' : 'accent',
  };
}

export interface GapsVM {
  hasTrain: boolean;
  trainMae: number | null;
  testMae: number | null;
  maeGapRel: number | null;
  trainR2: number | null;
  testR2: number | null;
  r2Gap: number | null;
  maeCardVariant: Variant;
  r2CardVariant: Variant;
  gapCardVariant: Variant;
}

export interface ParamRow {
  hiperparametro: string;
  valor: string;
}

export interface ParamGroupsVM {
  hasAny: boolean;
  regRows: ParamRow[];
  prepRows: ParamRow[];
}

export interface ModelDetailVM {
  vm: VarietyViewModel;
  badgeLabel: string;
  badgeVariant: Variant;
  r2Variant: Variant;
  mapeVariant: Variant;
  gaps: GapsVM;
  params: ParamGroupsVM;
}

/** Extrae los gaps train/test; `null` en cada posicion si el metric no esta. */
function buildGapsVM(metrics: Record<string, unknown>): GapsVM {
  const trainMae = asNumberOrNull(metrics.train_mae);
  const testMae = asNumberOrNull(metrics.test_mae);
  const trainR2 = asNumberOrNull(metrics.train_r2);
  const testR2 = asNumberOrNull(metrics.test_r2);

  const maeGapRel =
    trainMae !== null && testMae !== null && testMae !== 0 ? (testMae - trainMae) / testMae : null;
  const r2Gap = trainR2 !== null && testR2 !== null ? trainR2 - testR2 : null;

  return {
    hasTrain: trainMae !== null || trainR2 !== null,
    trainMae,
    testMae,
    maeGapRel,
    trainR2,
    testR2,
    r2Gap,
    maeCardVariant: maeGapRel !== null && maeGapRel < OVERFIT_MAE_THR_WARN ? 'success' : 'warning',
    r2CardVariant: r2Gap !== null && r2Gap < OVERFIT_R2_THR_WARN ? 'success' : 'warning',
    gapCardVariant:
      maeGapRel !== null && Math.abs(maeGapRel) < OVERFIT_MAE_THR_WARN ? 'success' : 'warning',
  };
}

/** Badge de salud del modelo a partir de la brecha train vs test. */
function overfitBadge(maeGapRel: number | null, r2Gap: number | null): [string, Variant] {
  if (maeGapRel === null && r2Gap === null) return ['Sin datos train', 'info'];

  const isBad =
    (maeGapRel !== null && maeGapRel > OVERFIT_MAE_THR_BAD) ||
    (r2Gap !== null && r2Gap > OVERFIT_R2_THR_BAD);
  const isWarn =
    (maeGapRel !== null && maeGapRel > OVERFIT_MAE_THR_WARN) ||
    (r2Gap !== null && r2Gap > OVERFIT_R2_THR_WARN);

  if (isBad) return ['Brecha amplia', 'warning'];
  if (isWarn) return ['Brecha intermedia', 'info'];
  return ['Brecha pequeña', 'info'];
}

function buildParamsVM(bestParams: Record<string, unknown>): ParamGroupsVM {
  const entries = Object.entries(bestParams).filter(([key]) => key !== 'model_type');
  if (entries.length === 0) return { hasAny: false, regRows: [], prepRows: [] };

  const prep = entries.filter(([key]) => key.startsWith('preprocessor__'));
  const reg = entries.filter(
    ([key]) => key.startsWith('regressor__') || key.startsWith('classifier__'),
  );
  const other = entries.filter(([key]) => !prep.some(([p]) => p === key) && !reg.some(([r]) => r === key));

  const toRows = (list: [string, unknown][]): ParamRow[] =>
    list.map(([key, value]) => ({ hiperparametro: shortParam(key), valor: String(value) }));

  return { hasAny: true, regRows: toRows([...reg, ...other]), prepRows: toRows(prep) };
}

/** Detalle del modelo seleccionado: salud, gaps train/test y params. */
export function buildDetailVM(vm: VarietyViewModel): ModelDetailVM {
  const gaps = buildGapsVM(vm.metrics);
  const [badgeLabel, badgeVariant] = overfitBadge(gaps.maeGapRel, gaps.r2Gap);
  return {
    vm,
    badgeLabel,
    badgeVariant,
    r2Variant: vm.r2 === null ? 'info' : vm.r2 < 0 ? 'warning' : 'primary',
    mapeVariant: vm.mape === null ? 'info' : vm.mape < MAPE_APTO ? 'success' : vm.mape < MAPE_LIMITE ? 'warning' : 'danger',
    gaps,
    params: buildParamsVM(vm.bestParams),
  };
}
