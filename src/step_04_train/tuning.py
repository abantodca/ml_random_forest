"""Tuning bayesiano (Optuna) con Nested Cross-Validation.

Diseno:
- Outer CV    : estima el error de generalizacion del PROCEDIMIENTO completo
                (preprocesamiento + tuning + entrenamiento), no de un modelo
                concreto.
- Inner CV    : selecciona los mejores hiperparametros DENTRO de cada outer
                fold con un sampler TPE multivariado de Optuna.
- Final tune  : ronda extra de optimizacion sobre TODO el dataset (suele ser
                mas corta que las del nested CV via `final_trials`) y refit
                del pipeline que se promueve a produccion.

El espacio de busqueda incluye TANTO el modelo como el preprocesador
(`imputer__n_neighbors`, `outliers__factor`, `outliers__method`), de modo
que Optuna tunea el pipeline completo.

Acumulamos predicciones out-of-fold (OOF) durante el outer CV: son
predicciones honestas (cada fila predicha por un modelo que NO la vio en
entrenamiento) y se usan para construir los graficos del reporte gerencial.
"""

from __future__ import annotations

import contextlib
import logging
import time
import warnings
from dataclasses import dataclass
from typing import Any

import numpy as np
import optuna
import pandas as pd
from optuna.exceptions import ExperimentalWarning
from optuna.trial import TrialState
from sklearn.base import clone
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.pipeline import Pipeline

warnings.filterwarnings("ignore", category=ExperimentalWarning)

from src.config import (  # noqa: E402  (filterwarnings debe ir antes)
    ADAPT_FOLDS_ROWS_PER_INNER,
    ADAPT_FOLDS_ROWS_PER_OUTER,
    ADAPT_FOLDS_TO_N,
    CV_OUTER_STRATEGY,
    DUAL_CV_REPORT,
    INNER_CV_FOLDS,
    OOF_ENSEMBLE_K,
    OUTER_CV_FOLDS,
    RANDOM_STATE,
    SAMPLE_WEIGHT_BINS,
    SAMPLE_WEIGHT_CAP,
)
from src.step_04_train.cv_strategy import build_cv_splitters  # noqa: E402
from src.step_04_train.oof_ensemble import OOFEnsembleRegressor  # noqa: E402
from src.step_04_train.registry import get_backend  # noqa: E402
from src.step_04_train.sample_weights import (  # noqa: E402
    compute_inv_target_weights,
    compute_sample_weights,
)
from src.step_04_train.search_spaces import suggest_full_params  # noqa: E402
from src.step_04_train.temporal_cv import recent_training_window  # noqa: E402
from src.step_05_evaluate.baselines import (  # noqa: E402
    HierarchicalMedianRegressor,
    mae_skill_score,
)
from src.utils.sklearn_helpers import fit_with_optional_sample_weight  # noqa: E402

logger = logging.getLogger(__name__)


def _build_model(model_type: str):
    """Construye el regressor envuelto (TTR + base) para `model_type`."""
    return get_backend(model_type).factory()


def _make_study(
    seed: int,
    warm_start_params: dict | None = None,
    study_name: str | None = None,
    logger=logger,
) -> optuna.Study:
    """TPE multivariado + MedianPruner opcional (ENABLE_PRUNER).

    El pruner poda trials cuyo MAE parcial (reportado por `_objective` tras cada
    inner fold) queda peor que la mediana -> ahorra el resto de folds de los
    trials malos. Con ENABLE_PRUNER=0 usa NopPruner (comportamiento historico).

    `study_name` (opcional): si se pasa Y `OPTUNA_STORAGE_URL` esta seteado, el
    estudio PERSISTE en Postgres con ese nombre y RESUME (`load_if_exists`). Solo
    la ronda final lo usa (los outer folds pasan study_name=None -> memoria).
    Si la conexion falla, cae a memoria con warning (nunca rompe el training).

    `warm_start_params` (opcional): config del campeon registrado a evaluar
    como PRIMER trial (study.enqueue_trial). El resto de los trials parte de
    ahi via TPE. `skip_if_exists=True` lo hace idempotente ante resume. La
    siembra nunca rompe el estudio: si enqueue falla, se sigue en frio.
    """
    from src.config import (
        ENABLE_PRUNER,
        OPTUNA_STORAGE_URL,
        PRUNER_STARTUP_TRIALS,
        PRUNER_WARMUP_STEPS,
    )

    sampler = optuna.samplers.TPESampler(
        seed=seed, multivariate=True, warn_independent_sampling=False
    )
    pruner = (
        optuna.pruners.MedianPruner(
            n_startup_trials=PRUNER_STARTUP_TRIALS,
            n_warmup_steps=PRUNER_WARMUP_STEPS,
        )
        if ENABLE_PRUNER
        else optuna.pruners.NopPruner()
    )
    study = None
    if study_name and OPTUNA_STORAGE_URL:
        try:
            study = optuna.create_study(
                study_name=study_name,
                storage=OPTUNA_STORAGE_URL,
                load_if_exists=True,
                direction="minimize",
                sampler=sampler,
                pruner=pruner,
            )
            done = sum(t.state.is_finished() for t in study.get_trials(deepcopy=False))
            if done:
                logger.info(f"Optuna RESUME | study={study_name} | trials previos={done}")
        except Exception as exc:
            logger.warning(f"Optuna storage no disponible ({exc}); estudio en memoria (sin resume)")
            study = None
    if study is None:
        study = optuna.create_study(
            direction="minimize",
            sampler=sampler,
            pruner=pruner,
        )
    if warm_start_params:
        with contextlib.suppress(Exception):
            study.enqueue_trial(warm_start_params, skip_if_exists=True)
    return study


def _build_pipeline(preprocessor: Pipeline, model_type: str) -> Pipeline:
    return Pipeline(
        steps=[
            ("preprocessor", clone(preprocessor)),
            ("regressor", _build_model(model_type)),
        ]
    )


def _fold_score(y_true, y_pred) -> float:
    """Metrica que Optuna minimiza en cada inner fold (ver OPTUNA_OBJECTIVE_METRIC).

    "mae" (default) reproduce EXACTAMENTE el comportamiento historico. Las otras
    dos alinean el tuning con la metrica que decide el campeon (MAPE), porque el
    optimo de MAE y el de MAPE no coinciden en un target derecho-sesgado.

    Cualquier valor no reconocido cae a "mae" con warning: una env var mal escrita
    NO debe cambiar en silencio el criterio de seleccion de hiperparametros.
    """
    from src.config import OPTUNA_OBJECTIVE_METRIC, TEMPORAL_MAPE_REL_FLOOR

    metric = OPTUNA_OBJECTIVE_METRIC
    if metric == "mae":
        return float(mean_absolute_error(y_true, y_pred))

    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)

    if metric == "mae_log":
        return float(
            mean_absolute_error(np.log1p(np.clip(yt, 0.0, None)), np.log1p(np.clip(yp, 0.0, None)))
        )

    if metric == "mape":
        from src.step_05_evaluate.metrics import mape_safe

        med = float(np.nanmedian(np.abs(yt))) if len(yt) else 0.0
        floor = max(1e-9, TEMPORAL_MAPE_REL_FLOOR * med)
        score = mape_safe(yt, yp, min_denom=floor)
        return float(score) if np.isfinite(score) else float("inf")

    logger.warning(
        "OPTUNA_OBJECTIVE_METRIC=%r no reconocido (validos: mae, mape, mae_log); usando 'mae'",
        metric,
    )
    return float(mean_absolute_error(y_true, y_pred))


def _objective(
    trial: optuna.Trial,
    X_train: pd.DataFrame,
    y_train: pd.Series,
    preprocessor: Pipeline,
    inner_cv,
    model_type: str,
    use_sample_weights: bool = True,
    variety_cfg=None,
    strat_label_train: pd.Series | None = None,
    n_rows: int | None = None,
) -> float:
    """Optuna objective: MAE promedio del inner CV con sample_weight por fold.

    Inner CV manual (no `cross_val_score`) porque sklearn no splitea
    sample_weight por fold y lo trataria como un kwarg estatico. Cuando
    Los pesos se recalculan con ``yt`` dentro de cada inner fold. Así ni los
    bins del target ni la temporada derivada consultan el target de validación.

    `inner_cv` puede ser `KFold` o `StratifiedKFold`. Si es Stratified, hay
    que pasarle el `strat_label_train` (alineado con X_train por posicion).
    KFold ignora el segundo argumento, asi que llamamos `.split(X, y_label)`
    siempre y dejamos que sklearn decida.

    Nota: en produccion siempre va con weights (use_sample_weights=True
    es el default y compensa el sesgo 'regresion a la media' de los
    arboles).
    """
    from src.config import (
        OPTUNA_OBJECTIVE_GAP_PENALTY,
        OPTUNA_OBJECTIVE_STD_PENALTY,
    )

    track_gap = OPTUNA_OBJECTIVE_GAP_PENALTY > 0.0

    params = suggest_full_params(trial, model_type, n_rows=n_rows)
    scores: list[float] = []
    gaps: list[float] = []
    fold_diagnostics: list[dict] = []
    for step, (tr_i, te_i) in enumerate(inner_cv.split(X_train, strat_label_train)):
        Xt = X_train.iloc[tr_i]
        Xv = X_train.iloc[te_i]
        yt = y_train.iloc[tr_i]
        yv = y_train.iloc[te_i]
        pipe_local = _build_pipeline(preprocessor, model_type)
        pipe_local.set_params(**params)
        sw_fold = _maybe_sample_weights(
            yt,
            use_sample_weights,
            logger,
            X=Xt,
            high_season_months=getattr(variety_cfg, "sample_weight_high_season_months", None),
            high_season_toggle=getattr(variety_cfg, "sample_weight_high_season", None),
            emit_log=False,
        )
        fit_with_optional_sample_weight(pipe_local, Xt, yt, sample_weight=sw_fold)
        val_mae = _fold_score(yv, pipe_local.predict(Xv))
        scores.append(val_mae)
        fitted_model = pipe_local["regressor"].regressor_
        best_iteration = getattr(fitted_model, "best_iteration_", None)
        if best_iteration is None:
            iteration_zero_based = getattr(fitted_model, "best_iteration", None)
            best_iteration = (iteration_zero_based + 1 if iteration_zero_based is not None else None)
        estimator_limit = fitted_model.get_params().get("n_estimators")
        n_features = getattr(fitted_model, "n_features_in_", None)
        fold_diagnostics.append({
            "n_train": len(Xt), "n_validation": len(Xv), "score": val_mae,
            "n_features": int(n_features) if n_features is not None else None,
            "best_iteration": int(best_iteration) if best_iteration is not None else None,
            "estimator_limit": estimator_limit,
            "near_estimator_limit": bool(best_iteration and estimator_limit
                                         and best_iteration >= 0.95 * estimator_limit),
        })
        trial.set_user_attr("inner_fold_diagnostics", fold_diagnostics)
        trial.report(float(np.mean(scores)), step)
        if trial.should_prune():
            raise optuna.TrialPruned()
        if track_gap:
            train_mae = _fold_score(yt, pipe_local.predict(Xt))
            gaps.append(max(0.0, val_mae - train_mae))
    if not scores:
        raise ValueError("Inner CV no produjo folds; revisar fechas y tamaño del train")
    penalty = OPTUNA_OBJECTIVE_STD_PENALTY * float(np.std(scores))
    if track_gap and gaps:
        penalty += OPTUNA_OBJECTIVE_GAP_PENALTY * float(np.mean(gaps))
    return float(np.mean(scores)) + penalty


def _data_fingerprint(
    X: pd.DataFrame,
    y: pd.Series,
    model_type: str,
    variety_cfg=None,
    training_contract=None,
) -> str:
    """Hash corto del contrato completo que determina un estudio Optuna.

    Incluye X, y, backend, configuración por variedad y el código Python de
    `src/`. Así nunca se reanudan trials calculados con otro target, objetivo,
    feature engineering o implementación, aunque X no haya cambiado.
    """
    import hashlib

    from src import config as cfg
    from src.config import BASE_DIR

    digest = hashlib.sha256()
    digest.update(pd.util.hash_pandas_object(X, index=True).values.tobytes())
    digest.update(pd.util.hash_pandas_object(y, index=True).values.tobytes())
    digest.update(repr(tuple(zip(X.columns, X.dtypes.astype(str), strict=True))).encode())
    digest.update(str(y.dtype).encode())
    digest.update(model_type.encode())
    # Los valores efectivos pueden cambiar vía entorno sin cambiar src/.
    # Solo se guardan sus hashes; no se incluyen credenciales ni conexiones.
    prefixes = ("OPTUNA_OBJECTIVE", "OBJECTIVE_", "SAMPLE_WEIGHT", "ENABLE_",
                "IMPUTER_", "EARLY_STOPPING_", "CV_", "OOF_", "ADAPT_",
                "RARE_", "SKEW_", "TARGET_", "EXANTE_", "SEASON_", "MAPE_",
                "TEMPORAL_", "NUMERIC_", "CATEGORICAL_", "MISSING_",
                "RANDOM_STATE", "INNER_", "OUTER_", "N_ESTIMATORS")
    effective = sorted((name, value) for name, value in vars(cfg).items()
                       if name.startswith(prefixes))
    digest.update(repr(effective).encode())
    from src.step_04_train import search_spaces

    space_config = sorted((name, value) for name, value in vars(search_spaces).items()
                          if name.isupper() and isinstance(value, (str, int, float, bool)))
    digest.update(repr(space_config).encode())
    digest.update(repr(training_contract).encode())
    if variety_cfg is not None:
        digest.update(repr(sorted(vars(variety_cfg).items())).encode())
    for path in sorted((BASE_DIR / "src").rglob("*.py")):
        digest.update(str(path.relative_to(BASE_DIR)).encode())
        digest.update(path.read_bytes())
    for name in ("pyproject.toml", "uv.lock"):
        path = BASE_DIR / name
        if path.exists():
            digest.update(name.encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def _adapt_folds_to_n(n: int, outer_folds: int, inner_folds: int) -> tuple[int, int]:
    """Recorta outer/inner folds si n es chico (nunca sube sobre el perfil).

    Cada outer fold de TEST apunta a ~ADAPT_FOLDS_ROWS_PER_OUTER filas y cada
    inner fold de VAL a ~ADAPT_FOLDS_ROWS_PER_INNER, con piso 2. n grande ->
    devuelve los folds del perfil intactos (POP identico). Ver ADAPT_FOLDS_TO_N.
    """
    if not ADAPT_FOLDS_TO_N or n <= 0:
        return outer_folds, inner_folds
    o = max(2, min(outer_folds, n // ADAPT_FOLDS_ROWS_PER_OUTER))
    outer_train = int(n * (o - 1) / o)
    i = max(2, min(inner_folds, outer_train // ADAPT_FOLDS_ROWS_PER_INNER))
    return o, i


def _format_eta(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f}s"
    if seconds < 3600:
        return f"{seconds / 60:.1f}m"
    return f"{seconds / 3600:.1f}h"


@dataclass
class _OuterFoldResults:
    """Acumulado del outer CV loop. Mutable por construccion incremental
    (append por fold). El orquestador lo agrega a `nested_metrics` al final.
    """

    mae_test: list[float]
    mae_train: list[float]
    gap: list[float]
    r2: list[float]
    baseline_mae: list[float]
    best_params: list[dict[str, object]]
    oof_pred: np.ndarray
    oof_fold: np.ndarray
    baseline_oof_pred: np.ndarray


def _maybe_sample_weights(
    y: pd.Series,
    use_sample_weights: bool,
    logger,
    X: pd.DataFrame | None = None,
    high_season_months: tuple | None = None,
    high_season_toggle: bool | None = None,
    emit_log: bool = True,
) -> np.ndarray | None:
    """Computa sample_weights por decil del target o devuelve None.

    Capas opcionales (config-driven, se multiplican y renormalizan a media=1):
      - `SAMPLE_WEIGHT_INV_Y` (Fase B.4): pesos ∝ 1/y (alineacion MAE->MAPE).
      - boost de temporada alta (autopsia OOF 2026-06-11: peor 5% de errores
        2-3x sobre-representado en ago-oct). Requiere `X` con la columna fecha.

    `high_season_toggle` (VarietyConfig.sample_weight_high_season): activa/apaga
    el boost POR VARIEDAD; None = env global SAMPLE_WEIGHT_HIGH_SEASON.
    `high_season_months`: meses pico POR VARIEDAD. Si es None y el boost esta
    activo, se DERIVAN de los datos (misma logica que las dummies TEMPORADA,
    2026-07-01) en vez de caer al POP 8,9,10 — evita boostear los meses
    equivocados en variedades con otro calendario.
    """
    if not use_sample_weights:
        return None
    from src.config import (
        DATE_COLUMN,
        SAMPLE_WEIGHT_HIGH_SEASON,
        SAMPLE_WEIGHT_HIGH_SEASON_BOOST,
        SAMPLE_WEIGHT_HIGH_SEASON_MONTHS,
        SAMPLE_WEIGHT_INV_Y,
        SAMPLE_WEIGHT_INV_Y_CAP,
    )

    high_season_on = (
        high_season_toggle if high_season_toggle is not None else SAMPLE_WEIGHT_HIGH_SEASON
    )

    sw = compute_sample_weights(
        y,
        n_bins=SAMPLE_WEIGHT_BINS,
        weight_cap=SAMPLE_WEIGHT_CAP,
    )
    extra_tags = ""
    if SAMPLE_WEIGHT_INV_Y:
        sw = sw * compute_inv_target_weights(y, weight_cap=SAMPLE_WEIGHT_INV_Y_CAP)
        sw = sw * (len(sw) / sw.sum())
        extra_tags += f" | inv_y ON (cap={SAMPLE_WEIGHT_INV_Y_CAP})"
    if high_season_on and X is not None and DATE_COLUMN in X.columns:
        meses_pico = high_season_months
        if meses_pico is None:
            from src.step_03_features.feature_engineering import FeatureGenerator

            alta_d, _ = FeatureGenerator._derive_season_months(X[DATE_COLUMN], y)
            meses_pico = alta_d if alta_d is not None else SAMPLE_WEIGHT_HIGH_SEASON_MONTHS
        months = pd.to_datetime(X[DATE_COLUMN], errors="coerce").dt.month
        boost = np.where(
            months.isin(meses_pico).to_numpy(),
            SAMPLE_WEIGHT_HIGH_SEASON_BOOST,
            1.0,
        )
        sw = sw * boost
        sw = sw * (len(sw) / sw.sum())
        extra_tags += (
            f" | high_season ON (meses={list(meses_pico)} x{SAMPLE_WEIGHT_HIGH_SEASON_BOOST})"
        )
    if emit_log:
        logger.info(
            f"Sample weights ON | n_bins={SAMPLE_WEIGHT_BINS} | "
            f"cap={SAMPLE_WEIGHT_CAP}{extra_tags} | "
            f"min={sw.min():.3f} max={sw.max():.3f} mean={sw.mean():.3f}"
        )
    return sw


def _run_outer_cv_loop(
    *,
    X: pd.DataFrame,
    y: pd.Series,
    preprocessor: Pipeline,
    model_type: str,
    outer_cv,
    inner_cv,
    strat_label: pd.Series | None,
    use_sample_weights: bool,
    variety_cfg,
    n_trials: int,
    final_trials: int,
    skip_final_tuning: bool,
    outer_folds: int,
    random_state: int,
    t0: float,
    logger,
) -> _OuterFoldResults:
    """Itera outer folds: tune Optuna inner + refit + eval test/train.

    Acumula metricas por fold y predicciones OOF. El refit por fold es
    necesario para evaluar gap (MAE_test - MAE_train) honestamente.

    NO se hace warm-start aqui a proposito: el campeon registrado se entreno
    sobre datos que solapan con el test de cada fold, asi que sembrar sus
    params SESGARIA optimistamente la estimacion honesta de gap/MAPE_oof. El
    warm-start vive solo en la ronda final (_pick_final_params).
    """
    n = len(y)
    res = _OuterFoldResults(
        mae_test=[],
        mae_train=[],
        gap=[],
        r2=[],
        baseline_mae=[],
        best_params=[],
        oof_pred=np.full(n, np.nan, dtype=float),
        oof_fold=np.full(n, -1, dtype=int),
        baseline_oof_pred=np.full(n, np.nan, dtype=float),
    )
    for fold_idx, (train_idx, test_idx) in enumerate(
        outer_cv.split(X, strat_label),
        start=1,
    ):
        fold_t0 = time.perf_counter()
        logger.info(f"Outer fold {fold_idx}/{outer_folds} | tuning + eval")

        X_tr, X_te = X.iloc[train_idx], X.iloc[test_idx]
        y_tr, y_te = y.iloc[train_idx], y.iloc[test_idx]
        strat_tr = strat_label.iloc[train_idx] if strat_label is not None else None
        window_days = getattr(variety_cfg, "training_window_days", None)
        if window_days is not None:
            from src.config import DATE_COLUMN

            reference_date = pd.to_datetime(X_te[DATE_COLUMN]).min()
            rows_before = len(X_tr)
            X_tr, y_tr, keep = recent_training_window(
                X_tr,
                y_tr,
                window_days=window_days,
                reference_date=reference_date,
            )
            if strat_tr is not None:
                strat_tr = strat_tr.loc[keep]
            logger.info(
                f"Outer fold {fold_idx} | ventana={window_days}d | "
                f"train_rows={rows_before}->{len(X_tr)} | "
                f"cutoff_test={reference_date.date()}"
            )
        sw_tr = _maybe_sample_weights(
            y_tr,
            use_sample_weights,
            logger,
            X=X_tr,
            high_season_months=getattr(variety_cfg, "sample_weight_high_season_months", None),
            high_season_toggle=getattr(variety_cfg, "sample_weight_high_season", None),
            emit_log=False,
        )
        study = _make_study(random_state + fold_idx)

        def fold_objective(
            trial: optuna.Trial,
            X_fold: pd.DataFrame = X_tr,
            y_fold: pd.Series = y_tr,
            strat_fold: pd.Series | None = strat_tr,
        ) -> float:
            return _objective(
                trial,
                X_fold,
                y_fold,
                preprocessor,
                inner_cv,
                model_type,
                use_sample_weights=use_sample_weights,
                variety_cfg=variety_cfg,
                strat_label_train=strat_fold,
                n_rows=n,
            )

        study.optimize(
            fold_objective,
            n_trials=n_trials,
            show_progress_bar=False,
            gc_after_trial=True,
            catch=(Exception,),
        )

        best_pipeline = _build_pipeline(preprocessor, model_type)
        best_pipeline.set_params(**study.best_params)
        evaluated_pipeline = OOFEnsembleRegressor(
            base_pipeline=best_pipeline, n_models=OOF_ENSEMBLE_K, random_state=random_state,
        ).fit(X_tr, y_tr, sample_weight=sw_tr)

        y_pred_te = evaluated_pipeline.predict(X_te)
        mae_test = float(mean_absolute_error(y_te, y_pred_te))
        r2_test = float(r2_score(y_te, y_pred_te))
        y_pred_tr = evaluated_pipeline.predict(X_tr)
        mae_train = float(mean_absolute_error(y_tr, y_pred_tr))

        baseline = HierarchicalMedianRegressor().fit(X_tr, y_tr)
        baseline_pred = baseline.predict(X_te)
        baseline_mae = float(mean_absolute_error(y_te, baseline_pred))

        res.mae_test.append(mae_test)
        res.mae_train.append(mae_train)
        res.gap.append(mae_test - mae_train)
        res.r2.append(r2_test)
        res.baseline_mae.append(baseline_mae)
        res.best_params.append(dict(study.best_params))
        res.oof_pred[test_idx] = y_pred_te
        res.oof_fold[test_idx] = fold_idx
        res.baseline_oof_pred[test_idx] = baseline_pred

        fold_dt = time.perf_counter() - fold_t0
        elapsed = time.perf_counter() - t0
        eta = (elapsed / fold_idx) * (outer_folds - fold_idx) + (
            0 if skip_final_tuning else (final_trials / n_trials) * (elapsed / fold_idx)
        )
        logger.info(
            f"Fold {fold_idx} | MAE_test={mae_test:.4f} | MAE_train={mae_train:.4f} | "
            f"gap={mae_test - mae_train:+.4f} | R2={r2_test:.4f} | "
            f"baseline_MAE={baseline_mae:.4f} | "
            f"dt={_format_eta(fold_dt)} | eta_resto={_format_eta(eta)}"
        )
    return res


def _aggregate_nested_metrics(res: _OuterFoldResults) -> dict[str, float]:
    """Agrega listas por-fold en el dict que consume el HTML / business audit."""
    model_mae = float(np.mean(res.mae_test))
    baseline_mae = float(np.mean(res.baseline_mae))
    return {
        "nested_cv_mae_mean": model_mae,
        "nested_cv_mae_std": float(np.std(res.mae_test)),
        "nested_cv_r2_mean": float(np.mean(res.r2)),
        "nested_cv_r2_std": float(np.std(res.r2)),
        "nested_cv_mae_train_mean": float(np.mean(res.mae_train)),
        "nested_cv_mae_train_std": float(np.std(res.mae_train)),
        "nested_cv_gap_mean": float(np.mean(res.gap)),
        "nested_cv_gap_std": float(np.std(res.gap)),
        "baseline_hierarchical_mae_mean": baseline_mae,
        "baseline_hierarchical_mae_std": float(np.std(res.baseline_mae)),
        "baseline_skill_mae": mae_skill_score(model_mae, baseline_mae),
    }


def _temporal_metrics_from_nested_oof(
    res: _OuterFoldResults,
    y: pd.Series,
) -> dict[str, float]:
    """Promoción-safe: métricas del outer temporal con tuning dentro del fold."""
    from src.config import TEMPORAL_MAPE_REL_FLOOR
    from src.step_05_evaluate.metrics import mape_safe

    y_arr = np.asarray(y, dtype=float)
    mask = np.isfinite(y_arr) & np.isfinite(res.oof_pred)
    if not mask.any():
        return {"temporal_validation_nested": 0.0}
    median_abs = float(np.nanmedian(np.abs(y_arr[mask])))
    floor = max(1e-9, TEMPORAL_MAPE_REL_FLOOR * median_abs)
    model_mae = float(mean_absolute_error(y_arr[mask], res.oof_pred[mask]))
    baseline_mask = mask & np.isfinite(res.baseline_oof_pred)
    baseline_mae = (
        float(mean_absolute_error(y_arr[baseline_mask], res.baseline_oof_pred[baseline_mask]))
        if baseline_mask.any()
        else float("nan")
    )
    return {
        "temporal_mape_oof": mape_safe(y_arr[mask], res.oof_pred[mask], min_denom=floor),
        "temporal_r2_oof": float(r2_score(y_arr[mask], res.oof_pred[mask])),
        "temporal_mae_test_mean": model_mae,
        "temporal_baseline_mae_mean": baseline_mae,
        "temporal_baseline_skill_mae": mae_skill_score(model_mae, baseline_mae),
        "temporal_n_oof": float(mask.sum()),
        "temporal_n_folds": float(len(res.mae_test)),
        "temporal_validation_nested": 1.0,
    }


def _temporal_honesty_check(
    *,
    X: pd.DataFrame,
    y: pd.Series,
    preprocessor: Pipeline,
    model_type: str,
    best_params: dict[str, object],
    use_sample_weights: bool,
    variety_cfg,
    logger,
) -> dict[str, float]:
    """Chequeo honesto temporal post-tuning (Fase A.2, reporte dual).

    Cuando el outer CV fue stratified (interpolacion dentro de anios
    vistos), este chequeo mide ADEMAS el error de forecast real: fit con
    los `best_params` ya elegidos sobre folds expanding-window por ANIO
    y evalua sobre el anio siguiente. NO tunea (cero trials extra): solo
    DUAL_CV_FOLDS fits con params fijos.

    El MAPE OOF en KG/JR_H equivale fila a fila al MAPE de negocio en
    KG/JR (el factor H-EF multiplica y_true e y_pred por igual).

    Nunca rompe el training: cualquier excepcion se absorbe con warning
    y devuelve {} (las metricas duales simplemente no se loggean).
    """
    from src.config import (
        DUAL_CV_FOLDS,
        TEMPORAL_CV_MIN_TRAIN_YEARS,
        TEMPORAL_MAPE_REL_FLOOR,
    )
    from src.step_04_train.temporal_cv import TemporalYearSplit
    from src.step_05_evaluate.metrics import _mape_valid_mask, mape_safe

    try:
        splitter = TemporalYearSplit(
            year_col="ANIO",
            n_splits=DUAL_CV_FOLDS,
            min_train_years=TEMPORAL_CV_MIN_TRAIN_YEARS,
        )
        k_folds = splitter.get_n_splits(X)
        if k_folds <= 0:
            logger.info(
                "Chequeo temporal OMITIDO: historia insuficiente "
                f"(folds={k_folds} con min_train_years={TEMPORAL_CV_MIN_TRAIN_YEARS}); "
                "se necesitan al menos min_train_years+1 anios de datos."
            )
            return {}
        if k_folds == 1:
            logger.info(
                "Chequeo temporal con UN solo fold (3 anios de historia): "
                "las metricas temporales son una sola ventana (alta varianza), "
                "tomarlas como indicativas, no como senal de drift."
            )
        n = len(y)
        oof_pred = np.full(n, np.nan, dtype=float)
        mae_folds = []
        baseline_mae_folds = []
        final_holdout: tuple[np.ndarray, np.ndarray, np.ndarray, int] | None = None
        for train_idx, test_idx in splitter.split(X):
            X_tr, X_te = X.iloc[train_idx], X.iloc[test_idx]
            y_tr, y_te = y.iloc[train_idx], y.iloc[test_idx]
            window_days = getattr(variety_cfg, "training_window_days", None)
            if window_days is not None:
                from src.config import DATE_COLUMN

                X_tr, y_tr, _ = recent_training_window(
                    X_tr,
                    y_tr,
                    window_days=window_days,
                    reference_date=pd.to_datetime(X_te[DATE_COLUMN]).min(),
                )
            sw_tr = _maybe_sample_weights(
                y_tr,
                use_sample_weights,
                logger,
                X=X_tr,
                high_season_months=getattr(variety_cfg, "sample_weight_high_season_months", None),
                high_season_toggle=getattr(variety_cfg, "sample_weight_high_season", None),
                emit_log=False,
            )
            pipe = _build_pipeline(preprocessor, model_type)
            pipe.set_params(**best_params)
            fit_with_optional_sample_weight(pipe, X_tr, y_tr, sample_weight=sw_tr)
            y_pred = pipe.predict(X_te)
            oof_pred[test_idx] = y_pred
            mae_folds.append(float(mean_absolute_error(y_te, y_pred)))

            baseline = HierarchicalMedianRegressor().fit(X_tr, y_tr)
            baseline_pred = baseline.predict(X_te)
            baseline_mae_folds.append(float(mean_absolute_error(y_te, baseline_pred)))
            holdout_year = int(pd.to_datetime(X_te["FECHA"]).dt.year.max())
            final_holdout = (
                np.asarray(y_te, dtype=float),
                np.asarray(y_pred, dtype=float),
                np.asarray(baseline_pred, dtype=float),
                holdout_year,
            )

        y_arr = np.asarray(y, dtype=float)
        base_mask = np.isfinite(oof_pred) & np.isfinite(y_arr)
        med = float(np.nanmedian(np.abs(y_arr[base_mask]))) if base_mask.any() else 0.0
        denom_floor = max(1e-9, TEMPORAL_MAPE_REL_FLOOR * med)
        mask = base_mask & _mape_valid_mask(y_arr, denom_floor)
        n_mape_excl = int((base_mask & ~mask).sum())
        if not base_mask.any():
            logger.warning("Chequeo temporal sin filas OOF validas; se omite.")
            return {}
        if n_mape_excl:
            logger.info(
                f"Chequeo temporal: {n_mape_excl} fila(s) excluidas del MAPE por "
                f"denominador < {denom_floor:.4f} (artefactos casi-cero); "
                "R2/MAE las conservan."
            )
        temporal_model_mae = float(np.mean(mae_folds))
        temporal_baseline_mae = float(np.mean(baseline_mae_folds))
        metrics = {
            "temporal_mape_oof": mape_safe(
                y_arr[base_mask], oof_pred[base_mask], min_denom=denom_floor
            ),
            "temporal_r2_oof": float(r2_score(y_arr[base_mask], oof_pred[base_mask])),
            "temporal_mae_test_mean": temporal_model_mae,
            "temporal_baseline_mae_mean": temporal_baseline_mae,
            "temporal_baseline_skill_mae": mae_skill_score(
                temporal_model_mae, temporal_baseline_mae
            ),
            "temporal_n_oof": float(base_mask.sum()),
            "temporal_n_folds": float(k_folds),
            "temporal_mape_n_excluded": float(n_mape_excl),
            # Params elegidos antes con todos los años: diagnóstico útil,
            # pero no evidencia independiente para promoción.
            "temporal_validation_nested": 0.0,
        }
        if final_holdout is not None:
            holdout_y, holdout_pred, holdout_baseline_pred, holdout_year = final_holdout
            holdout_med = float(np.median(np.abs(holdout_y)))
            holdout_floor = max(1e-9, TEMPORAL_MAPE_REL_FLOOR * holdout_med)
            holdout_mae = float(mean_absolute_error(holdout_y, holdout_pred))
            holdout_baseline_mae = float(mean_absolute_error(holdout_y, holdout_baseline_pred))
            metrics.update(
                {
                    "final_holdout_year": float(holdout_year),
                    "final_holdout_n": float(len(holdout_y)),
                    "final_holdout_mae": holdout_mae,
                    "final_holdout_mape": mape_safe(
                        holdout_y,
                        holdout_pred,
                        min_denom=holdout_floor,
                    ),
                    "final_holdout_r2": float(r2_score(holdout_y, holdout_pred)),
                    "final_holdout_baseline_mae": holdout_baseline_mae,
                    "final_holdout_baseline_skill_mae": mae_skill_score(
                        holdout_mae,
                        holdout_baseline_mae,
                    ),
                }
            )
        logger.info(
            f"Chequeo honesto temporal | MAPE_oof={metrics['temporal_mape_oof']:.2f}% | "
            f"R2_oof={metrics['temporal_r2_oof']:.4f} | "
            f"MAE_test={metrics['temporal_mae_test_mean']:.4f} | "
            f"skill_baseline={metrics['temporal_baseline_skill_mae']:.3f} | "
            f"n_oof={int(metrics['temporal_n_oof'])} "
            f"(forecast de anio no visto; el stratified mide interpolacion)"
        )
        if final_holdout is not None:
            logger.info(
                f"Ultimo anio (drift, NO holdout virgen) | "
                f"year={int(metrics['final_holdout_year'])} | "
                f"MAPE={metrics['final_holdout_mape']:.2f}% | "
                f"MAE={metrics['final_holdout_mae']:.4f} | "
                f"skill_baseline={metrics['final_holdout_baseline_skill_mae']:.3f}"
            )
        return metrics
    except Exception as exc:
        logger.warning(f"Chequeo temporal fallo (se omite del reporte): {exc}")
        return {}


def _pick_final_params(
    *,
    fold_results: _OuterFoldResults,
    X: pd.DataFrame,
    y: pd.Series,
    preprocessor: Pipeline,
    inner_cv,
    model_type: str,
    use_sample_weights: bool,
    variety_cfg,
    strat_label: pd.Series | None,
    final_trials: int,
    skip_final_tuning: bool,
    random_state: int,
    logger,
    warm_start_params: dict | None = None,
    study_name: str | None = None,
) -> dict[str, object]:
    """Devuelve los params para el refit final.

    Dos modos:
      - `skip_final_tuning=True`: fold MEDIANO por MAE_test (rapido).
      - `False` (default): ronda extra de Optuna sobre TODO el dataset.

    `warm_start_params`: siembra la ronda final con el campeon registrado.
    `study_name`: si se pasa y hay OPTUNA_STORAGE_URL, la ronda persiste y
    RESUME (solo corre los trials que faltan).
    """
    if skip_final_tuning:
        order = np.argsort(fold_results.mae_test)
        best_idx = int(order[len(order) // 2])
        logger.info(
            f"Saltando ronda final | usando best_params del fold MEDIANO "
            f"#{best_idx + 1} (MAE_test={fold_results.mae_test[best_idx]:.4f})"
        )
        return fold_results.best_params[best_idx]

    final_study = _make_study(
        random_state, warm_start_params=warm_start_params, study_name=study_name, logger=logger
    )
    trials = final_study.get_trials(deepcopy=False)
    finished = sum(t.state.is_finished() for t in trials)
    completed = sum(t.state == TrialState.COMPLETE for t in trials)
    n_remaining = max(0, final_trials - finished)
    if n_remaining == 0 and completed == 0:
        n_remaining = final_trials
    logger.info(
        f"Ronda final | trials={final_trials} (ya={finished}, faltan={n_remaining}) "
        f"sobre dataset completo..."
    )
    if n_remaining == 0:
        logger.info("Ronda final ya completa (resume): usando best_params persistidos.")
        return final_study.best_params
    final_study.optimize(
        lambda trial: _objective(
            trial,
            X,
            y,
            preprocessor,
            inner_cv,
            model_type,
            use_sample_weights=use_sample_weights,
            variety_cfg=variety_cfg,
            strat_label_train=strat_label,
            n_rows=len(y),
        ),
        n_trials=n_remaining,
        show_progress_bar=False,
        gc_after_trial=True,
        catch=(Exception,),
    )
    return final_study.best_params


def _fit_final_ensemble(
    *,
    preprocessor: Pipeline,
    model_type: str,
    best_params: dict[str, object],
    X: pd.DataFrame,
    y: pd.Series,
    sample_weights: np.ndarray | None,
    random_state: int,
    t0: float,
    logger,
) -> OOFEnsembleRegressor:
    """Wrap del pipeline tuneado en OOFEnsembleRegressor + fit sobre todo X."""
    base_pipeline = _build_pipeline(preprocessor, model_type)
    base_pipeline.set_params(**best_params)
    ensemble = OOFEnsembleRegressor(
        base_pipeline=base_pipeline,
        n_models=OOF_ENSEMBLE_K,
        random_state=random_state,
    )
    ensemble.fit(X, y, sample_weight=sample_weights)
    logger.info(
        f"Pipeline final entrenado | K={OOF_ENSEMBLE_K} pipelines promediados | "
        f"tiempo_total={_format_eta(time.perf_counter() - t0)} | "
        f"best_params={best_params}"
    )
    return ensemble


@dataclass(frozen=True)
class _CVPlan:
    outer_cv: Any
    inner_cv: Any
    strat_label: pd.Series | None
    strategy: str
    outer_folds: int
    inner_folds: int


def _build_cv_plan(
    X: pd.DataFrame,
    *,
    outer_folds: int,
    inner_folds: int,
    random_state: int,
    outer_strategy: str | None,
    logger,
) -> _CVPlan:
    requested_outer, requested_inner = outer_folds, inner_folds
    outer_folds, inner_folds = _adapt_folds_to_n(len(X), outer_folds, inner_folds)
    if (outer_folds, inner_folds) != (requested_outer, requested_inner):
        logger.info(
            f"Folds n-adaptativos (n={len(X)}): outer {requested_outer}->{outer_folds}, "
            f"inner {requested_inner}->{inner_folds}"
        )

    outer_cv, inner_cv, strat_label, strategy = build_cv_splitters(
        X,
        outer_folds,
        inner_folds,
        random_state,
        outer_strategy=outer_strategy,
    )
    effective_outer_folds = outer_cv.get_n_splits(X)
    if effective_outer_folds < 1:
        raise ValueError(
            "La historia no permite construir ningún outer fold temporal; "
            "revisa fechas y TEMPORAL_CV_MIN_TRAIN_YEARS."
        )
    return _CVPlan(
        outer_cv=outer_cv,
        inner_cv=inner_cv,
        strat_label=strat_label,
        strategy=strategy,
        outer_folds=effective_outer_folds,
        inner_folds=inner_folds,
    )


def _log_cv_plan(
    plan: _CVPlan,
    *,
    model_type: str,
    n_trials: int,
    final_trials: int,
    skip_final_tuning: bool,
    logger,
) -> None:
    final_trial_count = 0 if skip_final_tuning else final_trials
    total_trials = plan.outer_folds * n_trials + final_trial_count
    logger.info(
        f"Nested CV inicio | model={model_type} | outer={plan.outer_folds} | "
        f"inner={plan.inner_folds} | trials/fold={n_trials} | "
        f"final_trials={final_trial_count} | trials_total={total_trials}"
    )
    if plan.strategy.startswith("temporal_"):
        logger.info(
            f"CV temporal | outer={plan.strategy} | inner=purged_date | gap_periods configurado"
        )
    elif plan.strat_label is not None:
        logger.info(
            f"CV stratified by {plan.strategy} | "
            f"n_estratos={plan.strat_label.nunique()} | "
            f"min_n_per_strato={int(plan.strat_label.value_counts().min())}"
        )
    else:
        logger.info(
            "CV NO estratificado (variedad sin variabilidad util en FUNDO/FORMATO; KFold normal)"
        )


def _select_final_training_window(
    X: pd.DataFrame,
    y: pd.Series,
    strat_label: pd.Series | None,
    variety_cfg,
    logger,
) -> tuple[pd.DataFrame, pd.Series, pd.Series | None, int | None]:
    from src.config import DATE_COLUMN

    window_days = getattr(variety_cfg, "training_window_days", None)
    if window_days is None:
        return X, y, strat_label, None

    reference_date = pd.to_datetime(X[DATE_COLUMN]).max()
    X_final, y_final, keep_final = recent_training_window(
        X,
        y,
        window_days=window_days,
        reference_date=reference_date,
    )
    strat_final = strat_label.loc[keep_final] if strat_label is not None else None
    logger.info(
        f"Refit temporal | ventana={window_days}d | "
        f"train_rows={len(X)}->{len(X_final)} | "
        f"reference={reference_date.date()}"
    )
    return X_final, y_final, strat_final, window_days


def _final_study_name(
    X: pd.DataFrame,
    y: pd.Series,
    model_type: str,
    variety_cfg,
    training_contract=None,
) -> str | None:
    from src.config import OPTUNA_STORAGE_URL

    if not OPTUNA_STORAGE_URL:
        return None
    variety = getattr(variety_cfg, "variety", None) or "novar"
    fingerprint = _data_fingerprint(X, y, model_type, variety_cfg, training_contract)
    return f"final_{variety}_{model_type}_{fingerprint}"


def perform_nested_cv(
    X: pd.DataFrame,
    y: pd.Series,
    preprocessor: Pipeline,
    n_trials: int = 30,
    final_trials: int | None = None,
    model_type: str = "xgb",
    outer_folds: int | None = None,
    inner_folds: int | None = None,
    random_state: int = RANDOM_STATE,
    skip_final_tuning: bool = False,
    inner_cv_n_jobs: int = -1,
    use_sample_weights: bool = True,
    logger=logger,
    variety_cfg=None,
) -> tuple[Pipeline, dict[str, object], dict[str, float], dict[str, np.ndarray]]:
    """Orquestador thin de Nested CV. La logica vive en helpers privados.

    Parametros
    ----------
    n_trials : trials de Optuna POR outer fold.
    final_trials : trials de la ronda extra sobre el dataset completo.
                   Si es None se usa el mismo `n_trials`.
    skip_final_tuning : si True, omite la ronda final y refitea con los
                        params del outer fold MEDIANO por MAE_test (el argmin
                        premiaba al fold con mas suerte; ver _pick_final_params).
                        Ahorra ~1/(outer_folds+1) del tiempo total.
    inner_cv_n_jobs : VESTIGIAL. Ya no aplica: el inner CV se hace manual
                      (fold a fold) para soportar sample_weight. Aceptamos
                      el flag para no romper la CLI/settings. La paralelizacion
                      real ahora es por variedad (`--parallel-varieties`).
    variety_cfg : VarietyConfig | None (P0.2). Hoy solo aporta los meses
                  pico por variedad al boost de sample weights; el resto
                  de overrides viaja dentro del `preprocessor` ya construido.

    Returns
    -------
    final_pipeline   : `OOFEnsembleRegressor` con K pipelines refiteados
                        sobre folds del KFold (K = `config.OOF_ENSEMBLE_K`).
    best_params      : dict con los hiperparametros del modelo de produccion.
    nested_metrics   : dict con MAE/R2 mean y std (test, train, gap).
    oof              : dict con `y_true`, `y_pred` y `fold_id`.
    """
    requested_outer_folds = outer_folds or OUTER_CV_FOLDS
    requested_inner_folds = inner_folds or INNER_CV_FOLDS
    final_trials = final_trials if final_trials is not None else n_trials
    effective_outer_strategy = getattr(variety_cfg, "cv_outer_strategy", None)
    cv_plan = _build_cv_plan(
        X,
        outer_folds=requested_outer_folds,
        inner_folds=requested_inner_folds,
        random_state=random_state,
        outer_strategy=effective_outer_strategy,
        logger=logger,
    )
    _log_cv_plan(
        cv_plan,
        model_type=model_type,
        n_trials=n_trials,
        final_trials=final_trials,
        skip_final_tuning=skip_final_tuning,
        logger=logger,
    )
    X_final, y_final, strat_final, window_days = _select_final_training_window(
        X, y, cv_plan.strat_label, variety_cfg, logger
    )

    from src.step_04_train.warm_start import build_warm_start_params

    warm_start_params = build_warm_start_params(
        getattr(variety_cfg, "variety", None), model_type, logger
    )

    final_study_name = _final_study_name(
        X_final, y_final, model_type, variety_cfg,
        training_contract=(random_state, use_sample_weights,
                           sorted(preprocessor.get_params(deep=True).items()),
                           type(cv_plan.inner_cv).__name__,
                           sorted(vars(cv_plan.inner_cv).items())),
    )

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    t0 = time.perf_counter()

    fold_results = _run_outer_cv_loop(
        X=X,
        y=y,
        preprocessor=preprocessor,
        model_type=model_type,
        outer_cv=cv_plan.outer_cv,
        inner_cv=cv_plan.inner_cv,
        strat_label=cv_plan.strat_label,
        use_sample_weights=use_sample_weights,
        variety_cfg=variety_cfg,
        n_trials=n_trials,
        final_trials=final_trials,
        skip_final_tuning=skip_final_tuning,
        outer_folds=cv_plan.outer_folds,
        random_state=random_state,
        t0=t0,
        logger=logger,
    )
    nested_metrics = _aggregate_nested_metrics(fold_results)
    nested_metrics["evaluation_ensemble_k"] = float(OOF_ENSEMBLE_K)
    active_outer_strategy = effective_outer_strategy or CV_OUTER_STRATEGY
    if active_outer_strategy == "temporal_year":
        nested_metrics.update(_temporal_metrics_from_nested_oof(fold_results, y))
    if window_days is not None:
        nested_metrics["training_window_days"] = float(window_days)
        nested_metrics["training_window_rows"] = float(len(X_final))
    logger.info(
        f"Nested CV resultado | MAE_test={nested_metrics['nested_cv_mae_mean']:.4f} "
        f"+/- {nested_metrics['nested_cv_mae_std']:.4f} | "
        f"MAE_train={nested_metrics['nested_cv_mae_train_mean']:.4f} | "
        f"gap={nested_metrics['nested_cv_gap_mean']:+.4f} | "
        f"R2={nested_metrics['nested_cv_r2_mean']:.4f}"
    )

    best_params = _pick_final_params(
        fold_results=fold_results,
        X=X_final,
        y=y_final,
        preprocessor=preprocessor,
        inner_cv=cv_plan.inner_cv,
        model_type=model_type,
        use_sample_weights=use_sample_weights,
        variety_cfg=variety_cfg,
        strat_label=strat_final,
        final_trials=final_trials,
        skip_final_tuning=skip_final_tuning,
        random_state=random_state,
        logger=logger,
        warm_start_params=warm_start_params,
        study_name=final_study_name,
    )

    if DUAL_CV_REPORT and active_outer_strategy != "temporal_year":
        nested_metrics.update(
            _temporal_honesty_check(
                X=X,
                y=y,
                preprocessor=preprocessor,
                model_type=model_type,
                best_params=best_params,
                use_sample_weights=use_sample_weights,
                variety_cfg=variety_cfg,
                logger=logger,
            )
        )

    sample_weights = _maybe_sample_weights(
        y_final,
        use_sample_weights,
        logger,
        X=X_final,
        high_season_months=getattr(variety_cfg, "sample_weight_high_season_months", None),
        high_season_toggle=getattr(variety_cfg, "sample_weight_high_season", None),
    )

    final_pipeline = _fit_final_ensemble(
        preprocessor=preprocessor,
        model_type=model_type,
        best_params=best_params,
        X=X_final,
        y=y_final,
        sample_weights=sample_weights,
        random_state=random_state,
        t0=t0,
        logger=logger,
    )
    oof = {
        "y_true": np.asarray(y, dtype=float),
        "y_pred": fold_results.oof_pred,
        "fold_id": fold_results.oof_fold,
        "baseline_y_pred": fold_results.baseline_oof_pred,
    }
    return final_pipeline, best_params, nested_metrics, oof
