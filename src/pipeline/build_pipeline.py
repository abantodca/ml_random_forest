"""Composición de preprocesamiento, entrenamiento temporal y ensemble."""

from __future__ import annotations

from typing import Any

from sklearn.base import clone
from sklearn.feature_selection import VarianceThreshold
from sklearn.pipeline import Pipeline

from src.config import (
    ENABLE_FUNDO_FORMATO_INTERACTION,
    ENABLE_LAG_FEATURES,
    ENABLE_LOF_BEFORE_CAPPER,
    ENABLE_OUTLIER_CASCADE_FF,
    OOF_ENSEMBLE_K,
    RANDOM_STATE,
)
from src.step_02_clean.imputers import CustomKNNImputer
from src.step_02_clean.missing_flags import MissingFlagger
from src.step_02_clean.outlier_score import LOFOutlierScorer
from src.step_02_clean.outliers import OutlierCapper
from src.step_02_clean.rare_categories import RareCategoryGrouper
from src.step_03_features.exante import ConcurrentFeatureDropper
from src.step_03_features.feature_engineering import FeatureGenerator
from src.step_03_features.lag_features import ClosedYearLagTransformer
from src.step_04_train.oof_ensemble import OOFEnsembleRegressor
from src.step_04_train.registry import get_backend
from src.step_04_train.temporal_pipeline import TemporalTrainingPipeline
from src.variety_config import VarietyConfig


def create_preprocessing_pipeline(
    variety_cfg: VarietyConfig | None = None,
) -> Pipeline:
    """Compone transformaciones aprendidas exclusivamente dentro de cada fit.

    Las categorías raras preceden a los lags; cada año consulta únicamente
    historia de años anteriores. Imputación, capping, features y selección de
    varianza conservan el orden y los nombres usados por Optuna y los modelos.
    Los overrides por variedad se guardan en estimadores compatibles con clone.
    """
    cfg = variety_cfg or VarietyConfig(variety="")
    use_lags = ENABLE_LAG_FEATURES if cfg.enable_lag_features is None else cfg.enable_lag_features
    imputer_kwargs: dict[str, Any] = (
        {"fallback_threshold": cfg.imputer_knn_threshold}
        if cfg.imputer_knn_threshold is not None
        else {}
    )
    capper_step = (
        "outliers",
        OutlierCapper(
            group_col=(["FUNDO", "FORMATO"] if ENABLE_OUTLIER_CASCADE_FF else "FUNDO"),
        ),
    )
    lof_step = ("outlier_score", LOFOutlierScorer())
    middle_steps = [lof_step, capper_step] if ENABLE_LOF_BEFORE_CAPPER else [capper_step, lof_step]
    return Pipeline(
        steps=[
            (
                "rare_categories",
                RareCategoryGrouper(min_count=cfg.rare_min_count),
            ),
            ("lag_features", ClosedYearLagTransformer() if use_lags else "passthrough"),
            ("missing_flags", MissingFlagger()),
            ("imputer", CustomKNNImputer(**imputer_kwargs)),
            *middle_steps,
            (
                "feature_engineering",
                FeatureGenerator(
                    add_fundo_formato_interaction=ENABLE_FUNDO_FORMATO_INTERACTION,
                    high_season_months=cfg.high_season_months,
                    low_season_months=cfg.low_season_months,
                ),
            ),
            ("drop_concurrent", ConcurrentFeatureDropper()),
            (
                "variance_filter",
                VarianceThreshold(threshold=0.0).set_output(transform="pandas"),
            ),
        ]
    )


def create_training_pipeline(
    model_type: str,
    *,
    preprocessor: Pipeline | None = None,
    variety_cfg: VarietyConfig | None = None,
    params: dict[str, Any] | None = None,
) -> TemporalTrainingPipeline:
    """Preprocesamiento + target transformado + backend, con calibración temporal.

    Cada llamada produce estimadores independientes, incluso cuando se recibe un
    preprocesador ya ajustado. Los parámetros usan las rutas públicas de sklearn
    (preprocessor__..., regressor__regressor__...), sin traducirlas ni renombrarlas.
    No aprende datos: fit pertenece al fold que controla el caller.
    """
    pipeline = TemporalTrainingPipeline(
        steps=[
            (
                "preprocessor",
                create_preprocessing_pipeline(variety_cfg)
                if preprocessor is None
                else clone(preprocessor),
            ),
            ("regressor", get_backend(model_type).factory()),
        ],
        weight_options={
            "model_type": model_type,
            "high_season_months": getattr(variety_cfg, "sample_weight_high_season_months", None),
            "high_season_toggle": getattr(variety_cfg, "sample_weight_high_season", None),
        },
    )
    if params:
        pipeline.set_params(**params)
    return pipeline


def create_ensemble_pipeline(
    model_type: str,
    *,
    preprocessor: Pipeline | None = None,
    variety_cfg: VarietyConfig | None = None,
    params: dict[str, Any] | None = None,
    n_models: int = OOF_ENSEMBLE_K,
    random_state: int = RANDOM_STATE,
) -> OOFEnsembleRegressor:
    """Compone el mismo pipeline completo para selección, outer CV y fit final."""
    return OOFEnsembleRegressor(
        base_pipeline=create_training_pipeline(
            model_type,
            preprocessor=preprocessor,
            variety_cfg=variety_cfg,
            params=params,
        ),
        n_models=n_models,
        random_state=random_state,
    )
