"""Regresiones de la auditoría DS/ML: casos límite sin retunear modelos."""

import numpy as np
import pandas as pd
import pytest
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src import config
from src.pipeline import create_training_pipeline
from src.step_01_load.data_loader import _filter_valid_target_rows, _normalize_columns
from src.step_02_clean.imputers import CustomKNNImputer
from src.step_04_train.temporal_cv import PurgedDateSplit, TemporalYearSplit
from src.step_04_train.tuning import _data_fingerprint
from src.step_05_evaluate.champion import ModelResult, select_champion
from src.step_05_evaluate.conformal_bands import build_conformal_metadata
from src.step_05_evaluate.metrics import calculate_regression_metrics, mape_safe
from src.step_06_track.business_validation import _align_and_clean


def test_nonfinite_targets_are_removed_with_business_alignment():
    df = pd.DataFrame({config.TARGET: [2, np.inf, -np.inf, "bad", 3], "H-EF": [4, 5, 6, 7, 8]})
    clean = _filter_valid_target_rows(df, "audit")
    assert clean[config.TARGET].tolist() == [2, 3]
    assert clean["H-EF"].tolist() == [4, 8]


def test_duplicate_normalized_headers_fail_explicitly():
    with pytest.raises(ValueError, match="duplicadas"):
        _normalize_columns(pd.DataFrame([[1, 2]], columns=["HA", " HA "]))


def test_imputation_retains_a_column_empty_in_the_training_fold():
    train = pd.DataFrame({"a": [np.nan] * 4, "b": [1.0, 2.0, 3.0, 4.0]})
    imputer = CustomKNNImputer(numeric_cols=["a", "b"]).fit(train)
    probe = pd.DataFrame({"a": [np.nan, 9.0], "b": [2.0, 3.0]})
    transformed = imputer.transform(probe)
    assert transformed.columns.tolist() == ["a", "b"]
    assert transformed.a.tolist() == [0.0, 9.0]
    pd.testing.assert_frame_equal(transformed.iloc[:1], imputer.transform(probe.iloc[:1]))


def test_preprocessors_do_not_share_fitted_state_between_trials():
    source = Pipeline([("scale", StandardScaler())])
    first = create_training_pipeline("lgb", preprocessor=source)["preprocessor"]
    second = create_training_pipeline("lgb", preprocessor=source)["preprocessor"]
    first.fit(pd.DataFrame({"x": [1.0, 2.0]}))
    assert not hasattr(source["scale"], "mean_")
    assert not hasattr(second["scale"], "mean_")
    second.fit(pd.DataFrame({"x": [100.0, 200.0]}))
    assert first["scale"].mean_[0] == 1.5


def test_optuna_resume_changes_when_effective_objective_changes(monkeypatch):
    X = pd.DataFrame({"x": [1.0, 2.0]})
    y = pd.Series([1.0, 2.0])
    before = _data_fingerprint(X, y, "lgb")
    monkeypatch.setattr(config, "OPTUNA_OBJECTIVE_METRIC", "audit-objective")
    assert _data_fingerprint(X, y, "lgb") != before
    assert _data_fingerprint(X, y, "lgb", training_contract=(42, True)) != _data_fingerprint(
        X, y, "lgb", training_contract=(42, False)
    )


@pytest.mark.parametrize(
    "kwargs",
    [{"gap_periods": -1}, {"n_splits": 0}, {"min_train_periods": 0}, {"min_test_periods": 0}],
)
def test_invalid_temporal_parameters_cannot_overlap_train_and_test(kwargs):
    with pytest.raises(ValueError):
        PurgedDateSplit(**kwargs)


@pytest.mark.parametrize("kwargs", [{"n_splits": 0}, {"min_train_years": 0}])
def test_year_split_requires_positive_training_history(kwargs):
    with pytest.raises(ValueError):
        TemporalYearSplit(**kwargs)


def test_calibration_period_excludes_warmup_without_oof_predictions():
    n = 140
    yp = np.ones(n)
    yp[:20] = np.nan
    dates = pd.Series(pd.date_range("2024-01-01", periods=n))
    metadata = build_conformal_metadata(
        np.ones(n), yp, pd.Series(["F"] * n), pd.Series(["G"] * n), dates, temporal_nested=True
    )
    assert metadata is not None
    assert metadata["calibration_period_start"] == str(dates.iloc[20])
    assert metadata["n_calibration"] == 120


def test_calibration_backtest_does_not_split_one_date():
    n = 120
    dates = pd.Series(pd.to_datetime(["2024-01-01"] * n))
    metadata = build_conformal_metadata(
        np.ones(n),
        np.ones(n) * 2,
        pd.Series(["F"] * n),
        pd.Series(["G"] * n),
        dates,
        temporal_nested=True,
    )
    assert metadata is not None
    assert metadata["backtest_n"] == 0
    assert metadata["coverage_guarantee"] == "not_estimated"
    assert metadata["backtest_coverage"] is None
    assert metadata["coverage_status"] == "insufficient_history"


@pytest.mark.parametrize("metric", [mape_safe, calculate_regression_metrics])
def test_metric_shapes_cannot_silently_broadcast(metric):
    with pytest.raises(ValueError, match="alineados"):
        metric(np.array([[1.0], [2.0]]), np.array([1.0, 3.0]))


@pytest.mark.parametrize("denom", [0.0, -1.0, np.nan, np.inf])
def test_mape_requires_a_valid_denominator_floor(denom):
    with pytest.raises(ValueError):
        mape_safe([1.0, 2.0], [1.0, 2.0], min_denom=denom)


def test_business_conversion_rejects_broadcasting():
    with pytest.raises(ValueError, match="alineados"):
        _align_and_clean(np.ones(2), np.ones((2, 1)), np.ones(2))


def test_nan_gap_does_not_displace_a_valid_champion():
    def result(name, gap, mape):
        return ModelResult(
            name,
            {"nested_cv_gap_mean": gap, "nested_cv_mae_mean": 1.0},
            {},
            name,
            name,
            1.0,
            {"mape": mape},
        )

    invalid = result("invalid", np.nan, 1.0)
    valid = result("valid", 0.1, 12.0)
    assert select_champion([invalid, valid]) is valid


def test_lof_imputation_does_not_depend_on_other_request_rows():
    from src.step_02_clean.outlier_score import LOFOutlierScorer

    train = pd.DataFrame({"a": np.arange(1.0, 31.0), "b": np.arange(31.0, 61.0)})
    scorer = LOFOutlierScorer(numeric_cols=["a", "b"], n_neighbors=5).fit(train)
    batch = pd.DataFrame({"a": [np.nan, 1000.0], "b": [40.0, 60.0]})
    alone = scorer.transform(batch.iloc[:1])
    together = scorer.transform(batch)
    assert alone.lof_score.iloc[0] == together.lof_score.iloc[0]


def test_local_artifacts_cannot_overwrite_a_previous_run(tmp_path, monkeypatch):
    import logging

    from src.orchestration import _run_outputs as outputs

    monkeypatch.setattr(outputs, "ARTIFACTS_DIR", tmp_path)
    oof = {
        "y_true": np.array([1.0, 2.0]),
        "y_pred": np.array([1.0, 2.0]),
        "fold_id": np.array([0, 0]),
        "baseline_y_pred": np.array([1.5, 1.5]),
    }
    args = dict(
        final_pipeline={"sentinel": 1},
        oof=oof,
        variety="POP",
        run_name="audit",
        log=logging.getLogger(__name__),
    )
    pipeline, array = outputs.persist_pipeline_and_oof_locally(**args)
    before = pipeline.read_bytes(), array.read_bytes()
    assert "baseline_y_pred" in np.load(array, allow_pickle=False)
    with pytest.raises(FileExistsError):
        outputs.persist_pipeline_and_oof_locally(**args)
    assert (pipeline.read_bytes(), array.read_bytes()) == before


def test_legacy_ensemble_std_is_not_exported_as_a_predictive_interval():
    from src.step_06_track.business_export.builders import build_predictions_df

    frame = build_predictions_df(
        pd.DataFrame({"HA": [1.0, 2.0]}),
        pd.DataFrame({"H-EF": [8.0, 8.0], "KG/JR": [16.0, 24.0]}),
        np.array([2.0, 3.0]),
        np.array([2.0, 3.0]),
        y_h_std=np.ones(2),
    )
    assert "Estimación baja (kg/jornal)" not in frame
    assert "Estimación alta (kg/jornal)" not in frame


def test_warm_start_uses_served_champion_not_a_newer_pending_model():
    from types import SimpleNamespace

    from src.step_04_train.warm_start import _fetch_champion_space

    class Client:
        def get_model_version_by_alias(self, name, alias):
            assert alias == "champion"
            return SimpleNamespace(version="2", run_id="served")

        def get_run(self, run_id):
            assert run_id == "served"
            return SimpleNamespace(
                data=SimpleNamespace(params={"regressor__regressor__num_leaves": "25"}, metrics={})
            )

        def search_model_versions(self, query):
            raise AssertionError("La versión más reciente puede ser pending, no champion")

    result = _fetch_champion_space(Client(), "rnd-forest-POP")
    assert result[1:3] == ("2", "served")


def test_infinite_feature_is_rejected_before_fitting():
    from src.step_01_load.validation import validate_dataset

    with pytest.raises(ValueError, match="infinito"):
        validate_dataset(pd.DataFrame({"HA": [1.0, np.inf]}), strict=True)
