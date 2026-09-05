"""Ablación temporal explícita de familias; parámetros históricos, sin promoción."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin

from src.pipeline.build_pipeline import create_preprocessing_pipeline
from src.step_01_load.data_loader import load_business_columns, load_data
from src.step_04_train.oof_ensemble import OOFEnsembleRegressor
from src.step_04_train.temporal_cv import TemporalYearSplit
from src.step_04_train.tuning import _build_pipeline, _maybe_sample_weights
from src.step_05_evaluate.metrics import calculate_regression_metrics
from src.utils.sklearn_helpers import fit_with_optional_sample_weight
from src.variety_config import for_variety


class FeatureFamilyFilter(TransformerMixin, BaseEstimator):
    def __init__(self, family="none"):
        self.family = family

    def fit(self, X, y=None):
        if self.family == "skew":
            self.drop_ = [c for c in X if c.endswith(("_LOG1P", "_SQRT"))]
        elif self.family == "trend":
            self.drop_ = [c for c in X if c in {"ANIO", "t_index_days", "t_index_years"}]
        elif self.family == "harmonics":
            self.drop_ = [
                c
                for c in X
                if c
                in {"MES_SIN2", "MES_COS2", "MES_SIN3", "MES_COS3", "SEMANA_SIN2", "SEMANA_COS2"}
            ]
        else:
            raise ValueError(f"Familia desconocida: {self.family}")
        return self

    def transform(self, X):
        return X.drop(columns=self.drop_)

    def get_feature_names_out(self, input_features=None):
        return [c for c in input_features if c not in self.drop_]


def make_variant(variant, params, backend="lgb"):
    if variant not in {
        "stable",
        "no_lof",
        "no_lags",
        "no_skew",
        "no_trend",
        "no_harmonics",
        "no_capping",
        "compact",
    }:
        raise ValueError(f"Variante desconocida: {variant}")
    pipe = _build_pipeline(create_preprocessing_pipeline(for_variety("POP")), backend)
    pipe.set_params(**params)
    pre = pipe["preprocessor"]
    if variant in {"no_lof", "compact"}:
        pre.set_params(outlier_score="passthrough")
    if variant in {"no_lags", "compact"}:
        pre.set_params(lag_features="passthrough")
    if variant in {"no_skew", "no_trend", "no_harmonics"}:
        pre.steps.insert(-1, ("feature_family", FeatureFamilyFilter(variant.removeprefix("no_"))))
    if variant == "no_capping":
        pre.set_params(outliers="passthrough")
    return pipe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ensemble-k", type=int, default=1)
    parser.add_argument(
        "--variants",
        nargs="+",
        default=[
            "stable",
            "no_lof",
            "no_lags",
            "no_skew",
            "no_trend",
            "no_harmonics",
            "no_capping",
            "compact",
        ],
    )
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    X, y = load_data(sheet="POP", collapse_rare_categories=False)
    business = load_business_columns(sheet="POP")
    params = json.loads(Path("artifacts/best_params_POP_lgb_v7.json").read_text())
    output = []
    for variant in args.variants:
        oof = np.full(len(y), np.nan)
        folds = []
        for tr, te in TemporalYearSplit().split(X):
            pipe = make_variant(variant, params)
            if args.ensemble_k > 1:
                pipe = OOFEnsembleRegressor(pipe, n_models=args.ensemble_k, random_state=42)
            weights = _maybe_sample_weights(
                y.iloc[tr], True, logging.getLogger(__name__), X=X.iloc[tr]
            )
            fit_with_optional_sample_weight(pipe, X.iloc[tr], y.iloc[tr], weights)
            pred = pipe.predict(X.iloc[te])
            oof[te] = pred
            row = {
                "year": int(X.iloc[te].FECHA.dt.year.iloc[0]),
                **calculate_regression_metrics(
                    business["KG/JR"].iloc[te].to_numpy(),
                    pred * business["H-EF"].iloc[te].to_numpy(),
                ),
            }
            folds.append(row)
            print(json.dumps({"variant": variant, **row}), flush=True)
        mask = np.isfinite(oof)
        row = {
            "variant": variant,
            "folds": folds,
            "business": calculate_regression_metrics(
                business["KG/JR"].to_numpy()[mask], oof[mask] * business["H-EF"].to_numpy()[mask]
            ),
        }
        output.append(row)
        np.savez(args.output / f"{variant}.npz", y_true=y.to_numpy(), y_pred=oof)
        (args.output / "results.json").write_text(
            json.dumps(
                {
                    "protocol": "exploratory_fixed_historical_params",
                    "ensemble_k": args.ensemble_k,
                    "promotion_allowed": False,
                    "results": output,
                },
                indent=2,
            )
        )
        print("COMPLETE " + json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
