"""Contratos de evaluación causal, selección del ensemble y diagnóstico por grupo."""

from __future__ import annotations

import joblib
import numpy as np
import optuna
import pandas as pd
import pytest
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.model_selection import TimeSeriesSplit

from src.step_03_features.lag_features import LagFeatureTransformer
from src.step_04_train.ensemble_selection import select_ensemble_params
from src.step_04_train.model_lgb import get_lgb_model
from src.step_04_train.model_xgb import get_xgb_model
from src.step_04_train.oof_ensemble import OOFEnsembleRegressor
from src.step_04_train.temporal_pipeline import TemporalTrainingPipeline
from src.step_05_evaluate.group_audit import grouped_oof_report


class LagOnly(TransformerMixin, BaseEstimator):
    def fit_transform(self, X, y=None, **kwargs):
        self.lag_ = LagFeatureTransformer()
        self.causal_ = self.lag_.fit_transform(X, y)[["KG_JR_H_lag_FF_7"]]
        return self.causal_

    def fit(self, X, y=None):
        self.fit_transform(X, y)
        return self

    def transform(self, X):
        return self.lag_.transform(X)[["KG_JR_H_lag_FF_7"]]


def sample(n=40):
    X = pd.DataFrame(
        {
            "FUNDO": ["A"] * n,
            "FORMATO": ["GRANEL"] * n,
            "FECHA": pd.date_range("2024-01-01", periods=n),
            "KG/HA": np.arange(n) + 100.0,
        }
    )
    return X, pd.Series(np.linspace(1, 12, n))


@pytest.mark.parametrize("factory", [get_lgb_model, get_xgb_model])
def test_training_predictions_use_fit_features_across_copy_reorder_and_roundtrip(factory, tmp_path):
    X, y = sample()
    pipe = TemporalTrainingPipeline(
        [("preprocessor", LagOnly()), ("regressor", factory(n_estimators=8, n_jobs=1))]
    )
    pipe.fit(X, y)
    expected = pipe["regressor"].predict(pipe["preprocessor"].causal_)
    np.testing.assert_array_equal(pipe.predict_training(X.copy()), expected)
    np.testing.assert_array_equal(pipe.predict_training(X.iloc[::-1].copy()), expected[::-1])
    inference = pipe.predict(X.copy())
    future = X.iloc[:3].copy()
    future.FECHA += pd.Timedelta(days=100)
    future_pred = pipe.predict(future)
    np.testing.assert_array_equal(pipe.predict_training(future), future_pred)
    path = tmp_path / "model.joblib"
    joblib.dump(pipe, path)
    restored = joblib.load(path)
    np.testing.assert_array_equal(restored.predict_training(X.copy()), expected)
    np.testing.assert_array_equal(restored.predict(X.copy()), inference)
    np.testing.assert_array_equal(restored.predict(future), future_pred)


def test_ensemble_training_evaluation_is_member_aware(tmp_path):
    X, y = sample()
    base = TemporalTrainingPipeline(
        [("preprocessor", LagOnly()), ("regressor", get_lgb_model(n_estimators=8, n_jobs=1))]
    )
    model = OOFEnsembleRegressor(base, n_models=3).fit(X, y)
    values = []
    for member in model.models_:
        keys = pd.util.hash_pandas_object(X, index=True).to_numpy()
        seen = np.isin(keys, member.training_predictions_.index)
        expected = np.empty(len(X))
        expected[seen] = member.training_predictions_.reindex(keys[seen])
        expected[~seen] = member.predict(X.loc[~seen])
        values.append(expected)
    expected = np.mean(values, axis=0)
    np.testing.assert_array_equal(model.predict_training(X.copy()), expected)
    path = tmp_path / "ensemble.joblib"
    joblib.dump(model, path)
    np.testing.assert_array_equal(joblib.load(path).predict_training(X.copy()), expected)


def study_with_two_candidates():
    study = optuna.create_study()
    for param, value in [(1.0, 0.1), (2.0, 0.2)]:
        study.add_trial(
            optuna.trial.create_trial(
                params={"value": param},
                distributions={"value": optuna.distributions.FloatDistribution(1, 2)},
                value=value,
            )
        )
    return study


@pytest.mark.parametrize("broken_first", [False, True])
def test_rerank_uses_inner_ensemble_scores_and_exports_failures(monkeypatch, broken_first):
    import src.pipeline.build_pipeline as composition

    fits = []

    class Base:
        def set_params(self, **params):
            self.value = params["value"]

    class Ensemble:
        def __init__(self, base_pipeline, n_models, random_state):
            self.base = base_pipeline
            self.seed = random_state

        def fit(self, X, y, weights):
            fits.append((self.base.value, list(X.index), self.seed))
            self.last = X.index.max()
            return self

        def predict(self, X):
            assert X.index.min() > self.last
            if broken_first and self.base.value == 1:
                return np.full(len(X), np.nan)
            return np.full(len(X), self.base.value)

    def build(*args, params=None, **kwargs):
        base = Base()
        base.set_params(**params)
        return base

    monkeypatch.setattr(composition, "create_training_pipeline", build)
    monkeypatch.setattr(composition, "OOFEnsembleRegressor", Ensemble)
    X = pd.DataFrame({"value": np.arange(12)})
    y = pd.Series(np.full(12, 2.0))
    reports = []
    selected = select_ensemble_params(
        study_with_two_candidates(),
        X,
        y,
        None,
        TimeSeriesSplit(2),
        "lgb",
        use_sample_weights=False,
        random_state=17,
        callback=lambda label, report: reports.append(report),
    )
    assert selected == {"value": 2.0}  # individual winner was value=1
    assert reports[0]["selected_trial"] == 1
    assert reports[0]["candidates"][0]["state"] == ("FAIL" if broken_first else "COMPLETE")
    assert all(seed == 17 and max(indices) < 8 for _, indices, seed in fits)


def test_single_candidate_smoke_does_not_refit():
    reports = []
    result = select_ensemble_params(
        study_with_two_candidates(),
        pd.DataFrame(),
        None,
        None,
        None,
        "lgb",
        top_k=1,
        callback=lambda _, report: reports.append(report),
    )
    assert result == {"value": 1.0}
    assert reports[0]["selection"] == "single_candidate"


def test_group_report_excludes_unscored_and_does_not_calibrate_sparse_groups():
    X = pd.DataFrame(
        {
            "FECHA": pd.to_datetime(["2025-01-01"] * 3 + ["2026-01-01"] * 3),
            "FUNDO": ["A"] * 6,
            "FORMATO": ["G"] * 6,
        }
    )
    truth = np.ones(6)
    pred = np.array([0.0, 0.0, np.nan, 2.0, 2.0, 2.0])
    report = grouped_oof_report(X, truth, pred, min_rows=3)
    assert report["n_oof"] == 5
    assert report["bias_sign_changes"] == []
    supported = grouped_oof_report(X, truth, pred, min_rows=2)
    assert len(supported["bias_sign_changes"]) == 1
    assert supported["bias_sign_changes"][0]["bias_before"] == -1
    assert supported["bias_sign_changes"][0]["bias_after"] == 1
    np.testing.assert_array_equal(pred, [0.0, 0.0, np.nan, 2.0, 2.0, 2.0])


@pytest.mark.parametrize("backend,factory", [("lgb", get_lgb_model), ("xgb", get_xgb_model)])
def test_rerank_smoke_with_real_backends(monkeypatch, backend, factory):
    import src.config as config
    import src.pipeline.build_pipeline as composition

    def build(*args, params=None, **kwargs):
        pipeline = TemporalTrainingPipeline(
            [("preprocessor", LagOnly()), ("regressor", factory(n_estimators=8, n_jobs=1))]
        )
        return pipeline.set_params(**(params or {}))

    monkeypatch.setattr(composition, "create_training_pipeline", build)
    monkeypatch.setattr(config, "OOF_ENSEMBLE_K", 2)
    study = optuna.create_study()
    key = "regressor__regressor__max_depth"
    for depth in (3, 4):
        study.add_trial(
            optuna.trial.create_trial(
                params={key: depth},
                distributions={key: optuna.distributions.IntDistribution(3, 4)},
                value=float(depth),
            )
        )
    X, y = sample(180)
    reports = []
    params = select_ensemble_params(
        study,
        X,
        y,
        None,
        TimeSeriesSplit(2),
        backend,
        callback=lambda _, report: reports.append(report),
    )
    assert params[key] in (3, 4)
    assert len(reports[0]["candidates"]) == 2
    assert all(
        row["state"] == "COMPLETE" and len(row["folds"]) == 2 for row in reports[0]["candidates"]
    )


def test_excel_uses_same_historical_predictions_as_metrics(tmp_path):
    from src.step_06_track.business_export import export_business_excel
    from src.step_06_track.business_validation import BusinessValidation

    class Model:
        def predict_training_with_std(self, X):
            return np.full(len(X), 2.0), np.full(len(X), 0.1)

        def predict_with_std(self, X):
            raise AssertionError("La exportación histórica no debe reconstruir lags")

    X, y = sample()
    business = pd.DataFrame({"H-EF": np.full(len(X), 8.0), "KG/JR": y * 8})
    bv = BusinessValidation(metrics_oof={"mae": 1., "mape": 10., "r2": 0.5},
                            metrics_insample={"mae": 1., "mape": 10., "r2": 0.5})
    path = export_business_excel(
        variety="TEST", model_type="lgb", X_raw=X, business_cols=business,
        oof={"y_true": y.to_numpy(), "y_pred": np.ones(len(X))}, final_pipeline=Model(),
        business_validation=bv, nested_metrics={"nested_cv_gap_mean": 0.1}, output_dir=tmp_path,
    )
    frame = pd.read_excel(path, sheet_name="Predicciones_Total")
    assert len(frame) == len(X)
    np.testing.assert_array_equal(frame["Productividad estimada (kg/jornal-hora)"], 2.0)
    np.testing.assert_array_equal(frame["Cosecha estimada (kg/jornal)"], 16.0)
