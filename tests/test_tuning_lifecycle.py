"""Regresiones del fit temporal, parametrización, reanudación y diagnóstico."""

from __future__ import annotations

import json

import numpy as np
import optuna
import pandas as pd
import pytest
from sklearn.base import BaseEstimator, TransformerMixin, clone

from src.pipeline.build_pipeline import create_preprocessing_pipeline
from src.step_04_train.model_lgb import get_lgb_model
from src.step_04_train.model_xgb import get_xgb_model
from src.step_04_train.optuna_support import TrialSeedTPESampler, optimize_study, study_report
from src.step_04_train.search_spaces import (
    LEAF_FRACTION,
    caps_for_n,
    leaves_bounds,
    materialize_params,
    suggest_full_params,
)
from src.step_04_train.temporal_cv import PurgedDateSplit
from src.step_04_train.temporal_pipeline import TemporalTrainingPipeline
from src.step_04_train.validation_split import temporal_date_holdout_indices
from src.step_04_train.warm_start import _clip_to_grid


class RecordingPreprocessor(TransformerMixin, BaseEstimator):
    fits: list[tuple[int, float]] = []

    def fit(self, X, y=None):
        self.fits.append((len(X), float(np.max(y))))
        return self

    def transform(self, X):
        return X[["value"]]


@pytest.mark.parametrize("factory", [get_lgb_model, get_xgb_model])
def test_clean_holdout_then_full_refit_and_roundtrip(factory, tmp_path):
    import joblib

    X = pd.DataFrame(
        {
            "FECHA": pd.date_range("2024-01-01", periods=60).repeat(3),
            "value": np.sin(np.arange(180) / 9),
        }
    )
    tr, va = temporal_date_holdout_indices(X.FECHA)
    y = pd.Series(3.0 + X.value)
    y.iloc[va] = 1000.0
    RecordingPreprocessor.fits = []
    pipe = TemporalTrainingPipeline(
        [
            ("preprocessor", RecordingPreprocessor()),
            ("regressor", factory(n_estimators=8, n_jobs=1)),
        ]
    )
    cloned = clone(pipe)
    cloned.fit(X, y)
    # The calibration transformation saw no held-out labels; final refit sees all.
    assert RecordingPreprocessor.fits == [(len(tr), float(y.iloc[tr].max())), (len(X), 1000.0)]
    diagnostics = cloned.early_stopping_diagnostics_
    assert diagnostics["refit_rows"] == len(X)
    assert diagnostics["calibration_last_date"] < diagnostics["holdout_first_date"]
    assert 1 <= diagnostics["selected_iterations"] <= 8
    fitted = cloned["regressor"].regressor_
    assert fitted.get_params()["n_estimators"] == diagnostics["selected_iterations"]
    assert cloned["regressor"].regressor.n_estimators == 8  # next clone keeps requested cap
    pred = cloned.predict(X)
    assert np.isfinite(pred).all()
    path = tmp_path / "pipeline.joblib"
    joblib.dump(cloned, path)
    np.testing.assert_array_equal(joblib.load(path).predict(X), pred)


def test_temporal_holdout_keeps_dates_together_and_rejects_disorder():
    dates = pd.Series(pd.date_range("2024-01-01", periods=20).repeat(7))
    tr, va = temporal_date_holdout_indices(dates)
    assert dates.iloc[tr].max() < dates.iloc[va].min()
    assert len(tr) + len(va) == len(dates)
    with pytest.raises(ValueError, match="ordenadas"):
        temporal_date_holdout_indices(dates.iloc[::-1])


def test_inner_first_train_has_half_available_history():
    X = pd.DataFrame({"FECHA": pd.date_range("2023-01-01", periods=400).repeat(3)})
    splits = list(PurgedDateSplit(n_splits=3).split(X))
    assert len(splits) == 3
    assert X.iloc[splits[0][0]].FECHA.nunique() >= 200
    for tr, va in splits:
        assert X.iloc[tr].FECHA.max() < X.iloc[va].FECHA.min()
        assert not set(tr) & set(va)


@pytest.mark.parametrize("backend", ["lgb", "xgb"])
@pytest.mark.parametrize("n_rows", [200, 600, 9990])
def test_warm_start_validates_all_ranges_and_materializes_pipeline(backend, n_rows):
    leaf = "num_leaves" if backend == "lgb" else "max_leaves"
    old = {
        "regressor__regressor__max_depth": 99,
        f"regressor__regressor__{leaf}": 999,
        "regressor__regressor__learning_rate": -1.0,
        "preprocessor__imputer__n_neighbors": 900,
        "preprocessor__outliers__method": "percentile",
        "preprocessor__outliers__lower_q": float("nan"),
        "preprocessor__outliers__upper_q": 12.0,
        "preprocessor__outliers__factor": 3.0,
        "regressor__obsolete": 100,
    }
    seed = _clip_to_grid(old, backend, n_rows)
    study = optuna.create_study()
    study.enqueue_trial(seed)
    trial = study.ask()
    suggested = suggest_full_params(trial, backend, n_rows=n_rows)
    for key, value in trial.params.items():
        dist = trial.distributions[key]
        assert dist._contains(dist.to_internal_repr(value))
    depth_cap, leaves_cap, _ = caps_for_n(n_rows)
    assert suggested["regressor__regressor__max_depth"] <= depth_cap
    assert suggested[f"regressor__regressor__{leaf}"] <= leaves_cap
    assert "preprocessor__outliers__factor" not in seed
    assert "regressor__obsolete" not in seed
    assert materialize_params(trial.params, backend, n_rows) == suggested
    from src.pipeline import create_training_pipeline

    create_training_pipeline(backend, preprocessor=create_preprocessing_pipeline()).set_params(**suggested)


@pytest.mark.parametrize("backend", ["lgb", "xgb"])
def test_leaf_coordinate_is_static_across_depths(backend):
    distributions = []
    for depth in [3, 4, 7]:
        study = optuna.create_study()
        study.enqueue_trial({"regressor__regressor__max_depth": depth, LEAF_FRACTION: 0.7})
        trial = study.ask()
        result = suggest_full_params(trial, backend, n_rows=9990)
        distributions.append(trial.distributions[LEAF_FRACTION])
        lo, hi = leaves_bounds(backend, depth, caps_for_n(9990)[1])
        leaf = "num_leaves" if backend == "lgb" else "max_leaves"
        assert lo <= result[f"regressor__regressor__{leaf}"] <= hi
    assert all(d == distributions[0] for d in distributions)


def _sequence(study, count):
    result = []
    for _ in range(count):
        t = study.ask()
        x = t.suggest_float("x", -1.0, 1.0)
        mode = t.suggest_categorical("mode", ["a", "b"])
        branch = t.suggest_float(mode, 0.0, 1.0)
        result.append(dict(t.params))
        study.tell(t, x * x + branch)
    return result


@pytest.mark.parametrize("restart_after", [3, 12])
def test_resumed_tpe_matches_uninterrupted_sequence(restart_after):
    full = optuna.create_study(sampler=TrialSeedTPESampler(42))
    expected = _sequence(full, 20)
    storage = optuna.storages.InMemoryStorage()
    first = optuna.create_study(
        storage=storage, study_name="resume", sampler=TrialSeedTPESampler(42)
    )
    actual = _sequence(first, restart_after)
    second = optuna.create_study(
        storage=storage, study_name="resume", load_if_exists=True, sampler=TrialSeedTPESampler(42)
    )
    actual += _sequence(second, 20 - restart_after)
    assert actual == expected
    assert len({row["x"] for row in actual[:10]}) == 10


def test_study_export_keeps_complete_pruned_and_failed_trials():
    study = optuna.create_study()
    saved = []

    def objective(trial):
        trial.set_user_attr("inner_fold_diagnostics", [{"n_train": 100}])
        if trial.number == 0:
            raise ValueError("bad score")
        if trial.number == 1:
            raise optuna.TrialPruned()
        return 1.0

    optimize_study(
        study, objective, 3, label="outer-1", callback=lambda label, report: saved.append(report)
    )
    report = saved[0]
    assert (
        report["counts"]["COMPLETE"] == report["counts"]["PRUNED"] == report["counts"]["FAIL"] == 1
    )
    assert "bad score" in report["trials"][0]["diagnostics"]["failure"]
    assert report["trials"][1]["diagnostics"]["stop_reason"]
    json.dumps(report, allow_nan=False)


def test_structural_error_is_exported_and_propagated():
    study = optuna.create_study()
    saved = []

    def broken(trial):
        raise TypeError("programming error")

    with pytest.raises(TypeError, match="programming error"):
        optimize_study(study, broken, 30, label="final", callback=lambda *args: saved.append(args))
    assert len(study.trials) == 1
    assert saved and study_report(study)["counts"]["FAIL"] == 1
