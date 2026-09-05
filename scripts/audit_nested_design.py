"""Compara familias fijas con tuning nested temporal nuevo, sin registro ni warm-start.

Las familias proceden de una exploración previa: el outer no es un holdout virgen
para elegir la familia. Los parámetros de cada fold sí se eligen solo en su train.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np
import optuna

from src.pipeline.build_pipeline import create_preprocessing_pipeline
from src.step_01_load.data_loader import load_business_columns, load_data
from src.step_04_train.oof_ensemble import OOFEnsembleRegressor
from src.step_04_train.temporal_cv import PurgedDateSplit, TemporalYearSplit
from src.step_04_train.tuning import _build_pipeline, _maybe_sample_weights, _objective
from src.step_05_evaluate.metrics import calculate_regression_metrics
from src.utils.sklearn_helpers import fit_with_optional_sample_weight
from src.variety_config import for_variety


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=20)
    parser.add_argument("--backend", choices=["lgb", "xgb"], default="lgb")
    parser.add_argument(
        "--families", nargs="+", choices=["stable", "no_lags"], default=["stable", "no_lags"]
    )
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    X, y = load_data(sheet="POP", collapse_rare_categories=False)
    business = load_business_columns(sheet="POP")
    optuna.logging.set_verbosity(optuna.logging.ERROR)
    logger = logging.getLogger(__name__)
    results = []
    for family in args.families:
        oof = np.full(len(y), np.nan)
        folds = []
        for fold, (tr, te) in enumerate(TemporalYearSplit().split(X)):
            pre = create_preprocessing_pipeline(for_variety("POP"))
            if family == "no_lags":
                pre.set_params(lag_features="passthrough")
            cv = PurgedDateSplit(n_splits=2, gap_periods=1)
            study = optuna.create_study(
                direction="minimize",
                pruner=optuna.pruners.NopPruner(),
                sampler=optuna.samplers.TPESampler(
                    seed=42 + fold, multivariate=True, warn_independent_sampling=False
                ),
            )

            def objective(trial, tr=tr, pre=pre, cv=cv, family=family, fold=fold):
                value = _objective(
                    trial,
                    X.iloc[tr],
                    y.iloc[tr],
                    pre,
                    cv,
                    args.backend,
                    variety_cfg=for_variety("POP"),
                    n_rows=len(tr),
                )
                print(
                    json.dumps(
                        {"family": family, "fold": fold, "trial": trial.number, "inner_mae": value}
                    ),
                    flush=True,
                )
                return value

            study.optimize(objective, n_trials=args.trials)
            base = _build_pipeline(pre, args.backend).set_params(**study.best_params)
            pipe = OOFEnsembleRegressor(base, n_models=5, random_state=42)
            weights = _maybe_sample_weights(y.iloc[tr], True, logger, X=X.iloc[tr])
            fit_with_optional_sample_weight(pipe, X.iloc[tr], y.iloc[tr], weights)
            prediction = pipe.predict(X.iloc[te])
            oof[te] = prediction
            row = {
                "year": int(X.iloc[te].FECHA.dt.year.iloc[0]),
                "n_train": len(tr),
                "n_test": len(te),
                "best_params": study.best_params,
                "inner_mae": study.best_value,
                "trials": [
                    {
                        "number": t.number,
                        "value": t.value,
                        "params": t.params,
                        "attrs": t.user_attrs,
                        "state": t.state.name,
                    }
                    for t in study.trials
                ],
                "business": calculate_regression_metrics(
                    business["KG/JR"].iloc[te].to_numpy(),
                    prediction * business["H-EF"].iloc[te].to_numpy(),
                ),
            }
            folds.append(row)
            (args.output / f"{family}-fold-{fold}.json").write_text(json.dumps(row, indent=2))
            print("FOLD " + json.dumps({k: v for k, v in row.items() if k != "trials"}), flush=True)
        mask = np.isfinite(oof)
        row = {
            "family": family,
            "folds": folds,
            "business": calculate_regression_metrics(
                business["KG/JR"].to_numpy()[mask], oof[mask] * business["H-EF"].to_numpy()[mask]
            ),
        }
        results.append(row)
        np.savez(args.output / f"{family}.npz", y_true=y.to_numpy(), y_pred=oof)
        (args.output / "results.json").write_text(
            json.dumps(
                {
                    "protocol": "nested_temporal_hyperparameters_fixed_explored_families",
                    "backend": args.backend,
                    "search_space_profile": "stable",
                    "pruner": "NopPruner",
                    "ensemble_k": 5,
                    "trials_per_outer": args.trials,
                    "inner_folds": 2,
                    "promotion_allowed": False,
                    "results": results,
                },
                indent=2,
            )
        )
        print("COMPLETE " + json.dumps({"family": family, "business": row["business"]}), flush=True)


if __name__ == "__main__":
    main()
