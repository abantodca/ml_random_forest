"""Reevaluación de candidatos con el ensemble, exclusivamente dentro del inner CV."""

from __future__ import annotations

import logging
import math
import time

import numpy as np
from optuna.trial import TrialState

from src.pipeline import create_ensemble_pipeline
from src.step_04_train.objective_scoring import score_predictions
from src.step_04_train.sample_weights import prepare_sample_weights
from src.step_04_train.search_spaces import materialize_params
from src.utils.sklearn_helpers import predict_for_training_evaluation

logger = logging.getLogger(__name__)


def select_ensemble_params(
    study,
    X,
    y,
    preprocessor,
    inner_cv,
    model_type,
    *,
    top_k=2,
    random_state=42,
    strat_label=None,
    variety_cfg=None,
    use_sample_weights=True,
    label="final",
    callback=None,
):
    """No recibe datos outer-test. Mismo criterio, folds y semillas por candidato.

    top_k=1 conserva selección individual (smoke). Fallos numéricos se registran;
    errores de programación se propagan. Nunca se retorna un candidato fallido.
    """
    from src.config import (
        OOF_ENSEMBLE_K,
        OPTUNA_OBJECTIVE_GAP_PENALTY,
        OPTUNA_OBJECTIVE_STD_PENALTY,
    )

    if top_k < 1:
        raise ValueError("ENSEMBLE_RERANK_TOP_K debe ser >= 1")
    candidates = sorted(
        (
            t
            for t in study.trials
            if t.state == TrialState.COMPLETE and t.value is not None and math.isfinite(t.value)
        ),
        key=lambda t: (t.value, t.number),
    )[:top_k]
    if not candidates:
        raise ValueError("Reranking requiere candidatos completos con score finito")
    report = {
        "selection": "inner_ensemble",
        "ensemble_k": OOF_ENSEMBLE_K,
        "requested_candidates": top_k,
        "candidates": [],
    }
    if len(candidates) == 1:
        report.update(selection="single_candidate", selected_trial=candidates[0].number)
        if callback:
            callback(f"{label}-selection", report)
        return materialize_params(candidates[0].params, model_type, len(X))
    splits = list(inner_cv.split(X, strat_label))
    if not splits:
        raise ValueError("Reranking sin folds internos")
    try:
        for trial in candidates:
            started = time.perf_counter()
            params = materialize_params(trial.params, model_type, len(X))
            row = {
                "trial": trial.number,
                "params": params,
                "individual_score": trial.value,
                "folds": [],
                "state": "RUNNING",
                "score": None,
            }
            report["candidates"].append(row)
            scores, gaps = [], []
            try:
                for tr, va in splits:
                    Xt, yt = X.iloc[tr], y.iloc[tr]
                    weights = prepare_sample_weights(
                        yt,
                        use_sample_weights,
                        logger,
                        X=Xt,
                        model_type=model_type,
                        emit_log=False,
                        high_season_months=getattr(
                            variety_cfg, "sample_weight_high_season_months", None
                        ),
                        high_season_toggle=getattr(variety_cfg, "sample_weight_high_season", None),
                    )
                    model = create_ensemble_pipeline(
                        model_type, preprocessor=preprocessor, variety_cfg=variety_cfg, params=params,
                        n_models=OOF_ENSEMBLE_K, random_state=random_state
                    ).fit(Xt, yt, weights)
                    score = score_predictions(y.iloc[va], model.predict(X.iloc[va]))
                    if not math.isfinite(score):
                        raise ValueError("Score de ensemble no finito")
                    scores.append(score)
                    if OPTUNA_OBJECTIVE_GAP_PENALTY > 0:
                        train_score = score_predictions(yt, predict_for_training_evaluation(model, Xt))
                        gaps.append(max(0.0, score - train_score))
                    row["folds"].append(
                        {"n_train": len(tr), "n_validation": len(va), "score": score}
                    )
                objective = float(np.mean(scores) + OPTUNA_OBJECTIVE_STD_PENALTY * np.std(scores))
                if gaps:
                    objective += OPTUNA_OBJECTIVE_GAP_PENALTY * float(np.mean(gaps))
                if not math.isfinite(objective):
                    raise ValueError("Objetivo de ensemble no finito")
                row.update(state="COMPLETE", score=objective)
            except (ValueError, FloatingPointError) as exc:
                row.update(state="FAIL", failure=f"{type(exc).__name__}: {exc}")
            except Exception as exc:
                row.update(state="FAIL", failure=f"{type(exc).__name__}: {exc}")
                raise
            finally:
                row["seconds"] = time.perf_counter() - started
        valid = [r for r in report["candidates"] if r["state"] == "COMPLETE"]
        if not valid:
            raise ValueError("Ningún candidato completó la evaluación del ensemble")
        best = min(valid, key=lambda r: (r["score"], r["trial"]))
        report["selected_trial"] = best["trial"]
        return best["params"]
    finally:
        if callback:
            callback(f"{label}-selection", report)
