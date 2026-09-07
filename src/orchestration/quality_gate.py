"""Quality gate de registro del campeon.

Decide si el modelo campeon de una variedad se registra en el MLflow Model
Registry, segun MAPE_oof, |gap| y evidencia temporal (todos bloqueantes),
ademas de los guards de flags experimentales
(REGISTER_ENABLED, EXANTE_MODE, tuning=smoke).

Extraido de `variety_runner.py` (2026-06-26) como unidad cohesiva y testeable:
la suite P0 `tests/test_register_guard.py` ejercita `apply_quality_gate`
aisladamente.
"""

from __future__ import annotations

import argparse
import math
from collections.abc import Mapping
from dataclasses import dataclass
from numbers import Real
from typing import TYPE_CHECKING, Any

from src.config import (
    CHAMPION_MAX_GAP_REL,
    CHAMPION_MAX_MAPE,
    CHAMPION_MIN_BASELINE_SKILL,
    CHAMPION_WARN_TEMPORAL_MAPE,
    CHAMPION_WARN_TEMPORAL_R2,
)
from src.utils.model_registry import SERVING_ALIASES, registered_model_name

if TYPE_CHECKING:
    from src.step_05_evaluate.champion import ModelResult


def valid_metric(value: object, *, minimum: float | None = None,
                 maximum: float | None = None, integer: bool = False) -> bool:
    """Reject missing, bool/string, nonfinite and out-of-domain evidence."""
    if isinstance(value, bool) or not isinstance(value, Real):
        return False
    number = float(value)
    return (
        math.isfinite(number)
        and (minimum is None or number >= minimum)
        and (maximum is None or number <= maximum)
        and (not integer or number.is_integer())
    )


def _valid_quality_evidence(champion: ModelResult, variety: str, logger) -> bool:
    from src import config as cfg

    business = champion.business_metrics_oof or {}
    metrics = champion.metrics
    checks = {
        "business_oof_mape": valid_metric(business.get("mape"), minimum=0),
        "business_oof_r2": valid_metric(business.get("r2"), maximum=1),
        "nested_cv_gap_mean": valid_metric(metrics.get("nested_cv_gap_mean")),
        "nested_cv_mae_mean": valid_metric(metrics.get("nested_cv_mae_mean"), minimum=0)
        and metrics.get("nested_cv_mae_mean") != 0,
        "baseline_skill_mae": valid_metric(metrics.get("baseline_skill_mae"), maximum=1),
    }
    if cfg.REQUIRE_TEMPORAL_GATE:
        checks.update({
            "temporal_mape_oof": valid_metric(metrics.get("temporal_mape_oof"), minimum=0),
            "temporal_baseline_skill_mae": valid_metric(
                metrics.get("temporal_baseline_skill_mae"), maximum=1),
            "temporal_n_folds": valid_metric(
                metrics.get("temporal_n_folds"), minimum=1, integer=True),
            "temporal_validation_nested": valid_metric(
                metrics.get("temporal_validation_nested"), minimum=1, maximum=1),
        })
    invalid = [name for name, passed in checks.items() if not passed]
    if invalid:
        logger.warning("[%s] Registro bloqueado: evidencia ausente/inválida: %s", variety, invalid)
    return not invalid


@dataclass(frozen=True)
class _MetricPair:
    """Métricas comparables usadas para decidir una promoción."""

    mape: float
    r2: float

    @property
    def is_finite(self) -> bool:
        return math.isfinite(self.mape) and math.isfinite(self.r2)

    @classmethod
    def from_mapping(
        cls,
        metrics: Mapping[str, Any],
        *,
        mape_key: str,
        r2_key: str,
    ) -> _MetricPair:
        mape, r2 = metrics.get(mape_key), metrics.get(r2_key)
        return cls(
            mape=float(mape) if mape is not None and valid_metric(mape, minimum=0) else float("nan"),
            r2=float(r2) if r2 is not None and valid_metric(r2, maximum=1) else float("nan"),
        )


def _find_served_version(client, model_name: str):
    """Resuelve el alias servido, manteniendo compatibilidad con `production`."""
    from mlflow.exceptions import MlflowException

    for alias in SERVING_ALIASES:
        try:
            return client.get_model_version_by_alias(model_name, alias)
        except MlflowException as exc:
            if getattr(exc, "error_code", "") != "RESOURCE_DOES_NOT_EXIST":
                raise
    return None


def _runs_have_comparable_provenance(candidate_run, incumbent_run) -> bool:
    """Evita atribuir a un modelo mejoras causadas por data o CV distintos."""
    candidate_tags = candidate_run.data.tags
    incumbent_tags = incumbent_run.data.tags
    candidate_sha = candidate_tags.get("dataset_sha256")
    return bool(
        candidate_sha
        and candidate_sha == incumbent_tags.get("dataset_sha256")
        and candidate_tags.get("evaluation_contract_sha256")
        and candidate_tags.get("evaluation_contract_sha256")
        == incumbent_tags.get("evaluation_contract_sha256")
        and candidate_tags.get("cv_outer_strategy") == "temporal_year"
        and incumbent_tags.get("cv_outer_strategy") == "temporal_year"
    )


def _log_incomparable_runs(candidate_run, incumbent_run, variety: str, logger) -> None:
    candidate_tags = candidate_run.data.tags
    incumbent_tags = incumbent_run.data.tags
    logger.warning(
        f"[{variety}] PROMOCIÓN BLOQUEADA: comparación no homogénea | "
        f"dataset candidato={candidate_tags.get('dataset_sha256')!r}, "
        f"incumbent={incumbent_tags.get('dataset_sha256')!r} | "
        f"CV candidato={candidate_tags.get('cv_outer_strategy')!r}, "
        f"incumbent={incumbent_tags.get('cv_outer_strategy')!r}. "
        "Las mejoras deben medirse sobre el mismo dataset y contrato temporal."
    )


def _improves_deployed_champion(champion: ModelResult, variety: str, logger) -> bool:
    """Exige mejora conjunta de MAPE y R² antes de mover el alias servido.

    Una versión `pending` puede registrarse para auditoría sin ejecutar esta
    comparación. Solo la promoción explícita a Production llama este guard.
    Si existe un incumbent pero sus métricas no son verificables, falla cerrado.
    """
    import mlflow

    from src import config as _cfg

    candidate = _MetricPair.from_mapping(
        champion.business_metrics_oof or {}, mape_key="mape", r2_key="r2"
    )
    if not candidate.is_finite:
        logger.warning(
            f"[{variety}] PROMOCIÓN BLOQUEADA: candidato sin business_oof_mape/R2 finitos "
            f"(MAPE={candidate.mape!r}, R2={candidate.r2!r})."
        )
        return False

    model_name = registered_model_name(variety)
    client = mlflow.tracking.MlflowClient()
    incumbent = _find_served_version(client, model_name)

    if incumbent is None:
        logger.info(
            f"[{variety}] Primera promoción: no existe @champion/@production; "
            "aplican los gates absolutos y temporales."
        )
        return True
    if not incumbent.run_id:
        logger.warning(f"[{variety}] PROMOCIÓN BLOQUEADA: incumbent sin run_id.")
        return False

    try:
        candidate_run = client.get_run(champion.mlflow_run_id)
        incumbent_run = client.get_run(incumbent.run_id)
    except Exception as exc:
        logger.warning(
            f"[{variety}] PROMOCIÓN BLOQUEADA: no se pudieron leer runs comparables: {exc}"
        )
        return False

    if not _runs_have_comparable_provenance(candidate_run, incumbent_run):
        from src.orchestration.common_evaluation import common_evaluation_improves

        if common_evaluation_improves(client, candidate_run, incumbent_run):
            return True
        _log_incomparable_runs(candidate_run, incumbent_run, variety, logger)
        return False

    incumbent_metrics = incumbent_run.data.metrics
    if (
        champion.metrics.get("temporal_validation_nested") != 1.0
        or incumbent_metrics.get("temporal_validation_nested") != 1.0
    ):
        logger.warning(
            f"[{variety}] PROMOCIÓN BLOQUEADA: candidato e incumbent deben tener "
            "temporal_validation_nested=1 para comparar resultados."
        )
        return False

    incumbent_pair = _MetricPair.from_mapping(
        incumbent_metrics,
        mape_key="business_oof_mape",
        r2_key="business_oof_r2",
    )
    if not incumbent_pair.is_finite:
        logger.warning(
            f"[{variety}] PROMOCIÓN BLOQUEADA: incumbent sin métricas comparables "
            f"(MAPE={incumbent_pair.mape!r}, R2={incumbent_pair.r2!r})."
        )
        return False

    mape_improvement = incumbent_pair.mape - candidate.mape
    r2_improvement = candidate.r2 - incumbent_pair.r2
    improves_both = (
        mape_improvement >= _cfg.PROMOTION_MIN_MAPE_IMPROVEMENT_PP
        and r2_improvement >= _cfg.PROMOTION_MIN_R2_IMPROVEMENT
    )
    if not improves_both:
        logger.warning(
            f"[{variety}] PROMOCIÓN BLOQUEADA: no mejora simultáneamente error y R² | "
            f"MAPE {incumbent_pair.mape:.3f}%→{candidate.mape:.3f}% "
            f"(mejora={mape_improvement:.3f}pp, mínima="
            f"{_cfg.PROMOTION_MIN_MAPE_IMPROVEMENT_PP:.3f}) | "
            f"R² {incumbent_pair.r2:.4f}→{candidate.r2:.4f} "
            f"(mejora={r2_improvement:.4f}, mínima="
            f"{_cfg.PROMOTION_MIN_R2_IMPROVEMENT:.4f})."
        )
        return False

    logger.info(
        f"[{variety}] Mejora contra @champion verificada | "
        f"MAPE -{mape_improvement:.3f}pp | R² +{r2_improvement:.4f}."
    )
    return True


def _warn_temporal_generalization(champion: ModelResult, variety: str, logger) -> None:
    """Emite un aviso adicional cuando las métricas temporales cruzan umbrales de alerta.

    Los gates bloqueantes ya se evaluaron antes de llamar esta función. Este
    aviso sirve para revisar drift aunque el candidato todavía cumpla los
    límites de promoción configurados para la variedad.
    """
    t_mape = champion.metrics.get("temporal_mape_oof")
    t_r2 = champion.metrics.get("temporal_r2_oof")
    if t_mape is None and t_r2 is None:
        return
    n_folds = champion.metrics.get("temporal_n_folds")
    if n_folds is not None and n_folds < 2:
        return
    mape_bad = t_mape is not None and t_mape > CHAMPION_WARN_TEMPORAL_MAPE
    r2_bad = t_r2 is not None and t_r2 < CHAMPION_WARN_TEMPORAL_R2
    if not (mape_bad or r2_bad):
        return
    logger.warning(
        f"[{variety}] AVISO adicional de generalizacion temporal | "
        f"temporal_MAPE_oof={t_mape!r}% (aviso>{CHAMPION_WARN_TEMPORAL_MAPE}%) | "
        f"temporal_R2_oof={t_r2!r} (aviso<{CHAMPION_WARN_TEMPORAL_R2}). "
        f"Revisar estabilidad entre ventanas, drift y frecuencia de reentreno "
        f"antes de aprobar esta variedad."
    )


def _is_shadow_run(champion: ModelResult, args: argparse.Namespace, variety: str, logger) -> bool:
    """Reporta el resultado shadow y evita que entre al flujo de registro."""
    if not getattr(args, "shadow_temporal_window", False):
        return False

    from src.variety_config import for_variety

    threshold = for_variety(variety, shadow_temporal=True).shadow_temporal_max_mape
    if threshold is None:
        logger.error(f"[{variety}] shadow temporal sin umbral configurado; falla cerrado.")
        return True
    status = "APTO para observacion" if champion.oof_mape <= threshold else "RECHAZADO"
    logger.warning(
        f"[{variety}] SHADOW {status} | MAPE_temporal_oof="
        f"{champion.oof_mape:.2f}% (max={threshold:.2f}%). "
        "Registro y promocion BLOQUEADOS por diseño: primero deben "
        "compararse predicciones contra etiquetas futuras reales."
    )
    return True


def _product_contract_allows_registration(variety: str, logger) -> bool:
    """Valida que el modo declarado coincida con las features disponibles."""
    from src import config as _cfg

    product_mode = _cfg.PRODUCT_MODE
    if product_mode not in {"nowcasting", "forecast_exante", "experimental"}:
        logger.warning(
            f"[{variety}] Registro BLOQUEADO: PRODUCT_MODE no está definido "
            "o es inválido. Declara explícitamente nowcasting, forecast_exante "
            "o experimental; el contrato falla cerrado."
        )
        return False
    if product_mode == "experimental":
        logger.info(f"[{variety}] Registro OMITIDO: PRODUCT_MODE=experimental.")
        return False
    if product_mode == "nowcasting" and _cfg.EXANTE_MODE:
        logger.warning(
            f"[{variety}] Registro BLOQUEADO: PRODUCT_MODE=nowcasting es "
            "incompatible con EXANTE_MODE=1."
        )
        return False
    if product_mode == "forecast_exante" and not _cfg.EXANTE_MODE:
        logger.warning(
            f"[{variety}] Registro BLOQUEADO: PRODUCT_MODE=forecast_exante requiere EXANTE_MODE=1."
        )
        return False
    if _cfg.EXANTE_MODE:
        logger.warning(
            f"[{variety}] Registro BLOQUEADO: EXANTE_MODE=1 es un flag "
            "EXPERIMENTAL — su campeon no debe llegar al Model Registry "
            "(no existe contrato ex-ante aprobado). Metricas y reportes del "
            "run quedan intactos en MLflow Experiments."
        )
        return False
    return True


def _run_contract_allows_registration(args: argparse.Namespace, variety: str, logger) -> bool:
    """Aplica guards de ejecución antes de evaluar métricas del candidato."""
    from src import config as _cfg

    if args.tuning == "smoke":
        logger.info(
            f"[{variety}] Registro OMITIDO: tuning=smoke es un sanity check "
            "(5 trials, 2 folds), no un modelo de produccion. Usa "
            "--tuning dev|prod|prod_xl para registrar en Model Registry."
        )
        return False
    if not _cfg.REGISTER_ENABLED:
        logger.info(
            f"[{variety}] Registro OMITIDO: REGISTER_ENABLED=0 (guard "
            "explicito para corridas experimentales)."
        )
        return False
    return _product_contract_allows_registration(variety, logger)


def _passes_operational_quality(champion: ModelResult, variety: str, logger) -> bool:
    """Valida calidad absoluta, baseline y sobreajuste con evidencia OOF."""
    if champion.oof_mape > CHAMPION_MAX_MAPE:
        logger.warning(
            f"[{variety}] CAMPEON RECHAZADO por calidad operativa | "
            f"MAPE_oof={champion.oof_mape:.2f}% supera threshold "
            f"{CHAMPION_MAX_MAPE}%. El modelo NO se registra en Model Registry "
            f"(predice mal en datos OOF -> inutilizable en produccion). "
            f"El run SI esta en MLflow Experiments (run_id={champion.mlflow_run_id[:8]}...) "
            "con todos sus artifacts para diagnostico."
        )
        return False

    baseline_skill = champion.metrics.get("baseline_skill_mae")
    if baseline_skill is not None and float(baseline_skill) < CHAMPION_MIN_BASELINE_SKILL:
        logger.warning(
            f"[{variety}] CAMPEON RECHAZADO: no agrega valor suficiente frente "
            f"al baseline jerárquico | skill_MAE={float(baseline_skill):.3f} "
            f"< mínimo {CHAMPION_MIN_BASELINE_SKILL:.3f}. El modelo debe reducir "
            "el MAE frente a medianas FUNDO+FORMATO aprendidas solo con train."
        )
        return False

    if champion.gap_rel > CHAMPION_MAX_GAP_REL:
        logger.warning(
            f"[{variety}] CAMPEON RECHAZADO por overfitting | "
            f"gap_rel={champion.gap_rel:.2f} supera threshold "
            f"{CHAMPION_MAX_GAP_REL}. La evidencia OOF no relaja este contrato: "
            "el modelo queda en Experiments para diagnóstico y no se registra."
        )
        return False
    return True


@dataclass(frozen=True)
class _TemporalLimits:
    min_folds: int
    max_mape: float
    min_baseline_skill: float


def _temporal_limits(variety: str) -> _TemporalLimits:
    from src import config as _cfg
    from src.variety_config import for_variety

    variety_cfg = for_variety(variety)
    return _TemporalLimits(
        min_folds=(
            variety_cfg.min_temporal_folds
            if variety_cfg.min_temporal_folds is not None
            else _cfg.MIN_TEMPORAL_FOLDS
        ),
        max_mape=(
            variety_cfg.max_temporal_mape
            if variety_cfg.max_temporal_mape is not None
            else _cfg.CHAMPION_MAX_TEMPORAL_MAPE
        ),
        min_baseline_skill=(
            variety_cfg.min_temporal_baseline_skill
            if variety_cfg.min_temporal_baseline_skill is not None
            else _cfg.CHAMPION_MIN_TEMPORAL_BASELINE_SKILL
        ),
    )


def _passes_temporal_quality(champion: ModelResult, variety: str, logger) -> bool:
    """Exige evidencia temporal nested cuando la política está habilitada."""
    from src import config as _cfg

    if not _cfg.REQUIRE_TEMPORAL_GATE:
        return True

    limits = _temporal_limits(variety)
    temporal_mape = champion.metrics.get("temporal_mape_oof")
    temporal_skill = champion.metrics.get("temporal_baseline_skill_mae")
    temporal_folds = champion.metrics.get("temporal_n_folds")
    temporal_nested = champion.metrics.get("temporal_validation_nested")
    evidence_ok = (
        temporal_mape is not None
        and temporal_skill is not None
        and temporal_folds is not None
        and float(temporal_folds) >= limits.min_folds
        and temporal_nested == 1.0
        and valid_metric(champion.metrics.get("temporal_min_test_rows"), minimum=30)
        and valid_metric(champion.metrics.get("temporal_annual_validation"), minimum=1, maximum=1)
    )
    if not evidence_ok:
        logger.warning(
            f"[{variety}] CAMPEON RECHAZADO por evidencia temporal insuficiente | "
            f"folds={temporal_folds!r} (mínimo={limits.min_folds}), "
            f"MAPE={temporal_mape!r}, skill_baseline={temporal_skill!r}, "
            f"nested={temporal_nested!r}. REQUIRE_TEMPORAL_GATE=1 falla "
            "cerrado: el outer CV debe ser temporal y tunear dentro de "
            "cada ventana; un chequeo post-tuning no sirve para promoción."
        )
        return False

    assert temporal_mape is not None
    assert temporal_skill is not None
    temporal_mape_value = float(temporal_mape)
    temporal_skill_value = float(temporal_skill)
    if temporal_mape_value > limits.max_mape or temporal_skill_value < limits.min_baseline_skill:
        logger.warning(
            f"[{variety}] CAMPEON RECHAZADO por generalización temporal | "
            f"MAPE_temporal={temporal_mape_value:.2f}% "
            f"(max={limits.max_mape}%) | "
            f"skill_MAE_temporal={temporal_skill_value:.3f} "
            f"(min={limits.min_baseline_skill:.3f})."
        )
        return False
    return True


def _passes_promotion_comparison(
    champion: ModelResult,
    args: argparse.Namespace,
    variety: str,
    logger,
) -> bool:
    if getattr(args, "registry_stage", "None") != "Production":
        return True
    try:
        return _improves_deployed_champion(champion, variety, logger)
    except Exception as exc:
        logger.warning(f"[{variety}] PROMOCIÓN BLOQUEADA: comparación con @champion falló: {exc}")
        return False


def apply_quality_gate(
    champion: ModelResult,
    args: argparse.Namespace,
    variety: str,
    logger,
) -> bool:
    """Decide si el campeon se registra segun MAPE_oof y |gap|.

    - MAPE_oof = calidad OPERATIVA real (lo que ve el negocio).
      Si supera threshold -> BLOQUEA registro (modelo inutil).
    - gap = restricción de overfitting (diferencia train-test relativa).
      Si supera threshold, bloquea registro aunque exista un ganador para
      ranking y diagnóstico.

    Devuelve True solo si todos los contratos pasan y `--register-model`
    está activo; cualquier evidencia ausente o inválida falla cerrado.

    Los runs `--tuning smoke` NUNCA registran: son sanity checks de ~1min
    con 5 trials / 2 folds, no modelos tuneados. Antes un smoke podia
    registrar (y promover) una version casi sin tunear en el Registry.
    """
    if _is_shadow_run(champion, args, variety, logger):
        return False
    if not _run_contract_allows_registration(args, variety, logger):
        return False
    if not _valid_quality_evidence(champion, variety, logger):
        return False
    if not _passes_operational_quality(champion, variety, logger):
        return False
    if not _passes_temporal_quality(champion, variety, logger):
        return False
    _warn_temporal_generalization(champion, variety, logger)
    if not _passes_promotion_comparison(champion, args, variety, logger):
        return False
    logger.info(
        f"[{variety}] CAMPEON pasa quality gate | "
        f"MAPE_oof={champion.oof_mape:.2f}% (max={CHAMPION_MAX_MAPE}%) | "
        f"gap_rel={champion.gap_rel:.2f} (max={CHAMPION_MAX_GAP_REL}). "
        f"Registra en MLflow Model Registry."
    )
    return args.register_model


def select_quality_champion(results: list[ModelResult], variety: str, logger):
    """Prefiere candidatos con evidencia operativa y temporal válida.

    No registra ni promueve. Si ninguno pasa, devuelve el ganador diagnóstico
    habitual y una lista de elegibles vacía; el gate posterior sigue bloqueando.
    """
    from src.step_05_evaluate.champion import select_champion

    eligible = [
        result for result in results
        if _valid_quality_evidence(result, variety, logger)
        and _passes_operational_quality(result, variety, logger)
        and _passes_temporal_quality(result, variety, logger)
    ]
    return select_champion(eligible or results), [r.model_type for r in eligible]
