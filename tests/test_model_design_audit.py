"""Contratos de calendario, elegibilidad y búsqueda de la auditoría de diseño."""

from __future__ import annotations

import logging

import numpy as np
import optuna
import pandas as pd
import pytest

from src import config
from src.diagnostics.temporal import monthly_temporal_profile, profile_temporal
from src.orchestration.quality_gate import select_quality_champion
from src.step_05_evaluate.champion import ModelResult, champion_summary


def test_monthly_diagnostic_does_not_count_harvest_rows_as_months():
    dates = pd.Series(pd.date_range("2023-01-01", periods=36, freq="MS").repeat(5))
    values = pd.Series(np.tile([1.0, 2.0, 3.0, 4.0, 5.0], 36))
    profile = monthly_temporal_profile("target", values, dates)
    assert profile.n_observations == 36
    assert profile.n_calendar_periods == 36
    assert profile.n_missing_periods == 0
    assert "meses" in profile.time_basis


def test_monthly_diagnostic_keeps_calendar_gaps_visible():
    dates = pd.Series(pd.date_range("2023-01-01", periods=12, freq="MS").delete(3))
    profile = monthly_temporal_profile("target", pd.Series(np.arange(11.0)), dates)
    assert profile.n_missing_periods == 1
    assert profile.n_calendar_periods == 12
    assert profile.n_observations == 8
    assert profile.period_start == "2023-05-01 00:00:00"
    assert profile.stl_seasonal_strength is None


def test_durbin_watson_on_raw_series_is_invariant_to_constant_level():
    values = pd.Series(np.sin(np.arange(60.0) / 3))
    a = profile_temporal("a", values).durbin_watson.statistic
    b = profile_temporal("b", values + 1000).durbin_watson.statistic
    assert a == pytest.approx(b)


def _result(name, mape, temporal_mape):
    return ModelResult(
        name,
        {
            "nested_cv_mae_mean": 1.0,
            "nested_cv_gap_mean": 0.1,
            "baseline_skill_mae": 0.3,
            "temporal_mape_oof": temporal_mape,
            "temporal_baseline_skill_mae": 0.2,
            "temporal_n_folds": 3.0,
            "temporal_validation_nested": 1.0,
            "temporal_min_test_rows": 100.0,
            "temporal_annual_validation": 1.0,
        },
        {},
        name,
        name,
        1.0,
        {"mape": mape, "r2": 0.7},
    )


def test_model_failing_temporal_gate_cannot_displace_eligible_model(monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_TEMPORAL_GATE", True)
    misleading = _result("low_mape_bad_temporal", 10.0, 100.0)
    valid = _result("valid", 15.0, 20.0)
    champion, eligible = select_quality_champion([misleading, valid], "POP", logging.getLogger())
    assert champion is valid
    assert eligible == ["valid"]
    summary = champion_summary([misleading, valid], champion, eligible_models=eligible)
    assert summary["ranking"][0]["model"] == "valid"
    assert "evidencia" in summary["justification"]


def test_no_eligible_model_retains_only_a_diagnostic_winner(monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_TEMPORAL_GATE", True)
    bad = _result("bad", 10.0, 100.0)
    champion, eligible = select_quality_champion([bad], "POP", logging.getLogger())
    assert champion is bad
    assert eligible == []


def test_disabling_lags_is_explicit_and_keeps_default_intact(monkeypatch):
    from src.pipeline import build_pipeline
    from src.step_03_features.lag_features import LagFeatureTransformer

    monkeypatch.setattr(build_pipeline, "ENABLE_LAG_FEATURES", True)
    assert isinstance(
        build_pipeline.create_preprocessing_pipeline()["lag_features"], LagFeatureTransformer
    )
    monkeypatch.setattr(build_pipeline, "ENABLE_LAG_FEATURES", False)
    assert build_pipeline.create_preprocessing_pipeline()["lag_features"] == "passthrough"


def test_stable_search_keeps_original_log_regularization():
    from src.step_04_train import search_spaces

    trial = optuna.create_study().ask()
    params = search_spaces.suggest_full_params(trial, "lgb", n_rows=1000)
    distribution = trial.distributions["regressor__regressor__reg_alpha"]
    assert distribution.log and distribution.low == 0.001
    assert "preprocessor__imputer__fallback_threshold" not in params


def test_empty_inner_cv_fails_with_explanatory_error():
    from src.pipeline.build_pipeline import create_preprocessing_pipeline
    from src.step_04_train.temporal_cv import PurgedDateSplit
    from src.step_04_train.tuning import _objective

    trial = optuna.create_study().ask()
    X = pd.DataFrame({"FECHA": pd.date_range("2024-01-01", periods=4)})
    with pytest.raises(ValueError, match="no produjo folds"):
        _objective(
            trial,
            X,
            pd.Series([1.0, 2.0, 3.0, 4.0]),
            create_preprocessing_pipeline(),
            PurgedDateSplit(),
            "lgb",
        )


def test_trial_diagnostics_record_real_fold_training(monkeypatch):
    from src.pipeline.build_pipeline import create_preprocessing_pipeline
    from src.step_04_train import tuning
    from src.step_04_train.temporal_cv import PurgedDateSplit

    n = 90
    X = pd.DataFrame(
        {
            "FECHA": pd.date_range("2024-01-01", periods=n),
            "KG/HA": np.linspace(100, 200, n),
            "%INDUS": np.linspace(0.01, 0.2, n),
            "DPC": np.linspace(5, 10, n),
            "P/BAYA": np.linspace(1.5, 2.5, n),
            "HA": np.linspace(1, 4, n),
            "DIA_COSECHA": np.arange(n) + 1,
            "FUNDO": ["A9"] * n,
            "FORMATO": ["GRANEL"] * n,
        }
    )
    y = pd.Series(3 + np.sin(np.arange(n) / 12))
    monkeypatch.setattr(
        tuning,
        "suggest_full_params",
        lambda *args, **kw: {
            "regressor__regressor__n_estimators": 5,
            "regressor__regressor__n_jobs": 1,
        },
    )
    trial = optuna.create_study().ask()
    score = tuning._objective(
        trial,
        X,
        y,
        create_preprocessing_pipeline(),
        PurgedDateSplit(n_splits=2, min_train_periods=20),
        "lgb",
        use_sample_weights=False,
    )
    assert np.isfinite(score)
    diagnostics = trial.user_attrs["inner_fold_diagnostics"]
    assert len(diagnostics) == 2
    assert all(d["n_features"] > 0 and d["estimator_limit"] == 5 for d in diagnostics)


def test_constant_monthly_series_has_no_fabricated_statistics():
    dates = pd.Series(pd.date_range("2023-01-01", periods=36, freq="MS"))
    profile = monthly_temporal_profile("constant", pd.Series(np.ones(36)), dates)
    assert profile.acf == []
    assert profile.durbin_watson.statistic is None
    assert profile.stl_seasonal_strength is None


def test_lag_choice_is_isolated_by_variety(monkeypatch):
    from src import variety_config
    from src.pipeline import build_pipeline
    from src.step_03_features.lag_features import LagFeatureTransformer

    monkeypatch.setattr(build_pipeline, "ENABLE_LAG_FEATURES", True)
    monkeypatch.setattr(
        variety_config,
        "VARIETY_OVERRIDES",
        {
            "TEST_A": {"enable_lag_features": False},
            "TEST_B": {"enable_lag_features": True},
        },
    )
    build = build_pipeline.create_preprocessing_pipeline
    assert build(variety_config.for_variety("TEST_A"))["lag_features"] == "passthrough"
    assert isinstance(
        build(variety_config.for_variety("NEW_VARIETY"))["lag_features"], LagFeatureTransformer
    )
    monkeypatch.setattr(build_pipeline, "ENABLE_LAG_FEATURES", False)
    assert isinstance(
        build(variety_config.for_variety("TEST_B"))["lag_features"], LagFeatureTransformer
    )
    assert build(variety_config.for_variety("NEW_VARIETY"))["lag_features"] == "passthrough"
