"""Regresiones de los hallazgos: fallos, procedencia, períodos y datos business."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from concurrent.futures import Future
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest

from src.diagnostics.local_variation import local_variation_report
from src.orchestration import runners
from src.step_03_features.lag_features import ClosedYearLagTransformer
from src.step_04_train.temporal_cv import AnnualInnerSplit
from src.step_05_evaluate.conformal_bands import build_conformal_metadata
from src.step_06_track.business_validation import validate_against_business_unit


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize(
    "failed_models,champion", [(["lgb", "xgb"], None), (["lgb"], {"model": "xgb"})]
)
def test_failed_backends_propagate(monkeypatch, parallel, failed_models, champion):
    summary = {"model_types_failed": failed_models, "champion": champion}
    monkeypatch.setattr(runners, "train_variety", lambda *a, **k: summary)
    monkeypatch.setattr(runners, "cleanup_state", lambda *a: None)
    if parallel:

        class Executor:
            def __init__(self, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def submit(self, *args):
                future = Future()
                future.set_result(summary)
                return future

        monkeypatch.setattr(runners, "ProcessPoolExecutor", Executor)
    run = runners.run_parallel if parallel else runners.run_sequential
    _, failed = run(
        ["POP"],
        ["lgb", "xgb"],
        argparse.Namespace(),
        {},
        logging.getLogger(),
        **({"n_workers": 1} if parallel else {}),
    )
    assert failed == ["POP"]


def test_business_invalid_and_uncovered_are_separate():
    X = pd.DataFrame({"x": range(6)})
    business = pd.DataFrame(
        {"H-EF": [0.0, -1.0, 25.0, 8.0, 8.0, 8.0], "KG/JR": [2.0, 2.0, 50.0, 16.0, 24.0, 32.0]}
    )
    model = NS(predict=lambda x: np.array([2.0, 2.0, 2.0, 2.0, 3.0, 4.0]))
    result = validate_against_business_unit(
        {"y_pred": np.array([2.0, 2.0, 2.0, np.nan, 3.0, 4.0])}, model, X, business
    )
    assert result.n_dropped_business == 3
    assert result.n_without_oof == 1
    assert result.n_oof == 2
    assert result.n_insample == 3
    assert result.metrics_oof["mae"] == 0


def test_eda_ties_are_permutation_invariant():
    frame = pd.DataFrame(
        {
            "FUNDO": ["A"] * 12,
            "FORMATO": ["G"] * 12,
            "FECHA": pd.Timestamp("2024-01-01"),
            "KG/HA": 100.0,
            "KG/JR_H": np.arange(12.0),
        }
    )
    expected = local_variation_report(frame)
    for seed in range(10):
        assert local_variation_report(frame.sample(frac=1, random_state=seed)) == expected
    assert expected["n_supported"] == 12


def test_eda_only_attaches_matching_dataset(tmp_path, monkeypatch):
    from src.diagnostics import eda

    data = tmp_path / "data.xlsx"
    data.write_bytes(b"current")
    monkeypatch.setattr(eda, "TRAINING_FILE", data)
    stale = tmp_path / "EDA_POP_stale.json"
    stale.write_text(json.dumps({"variety": "POP", "dataset_sha256": "old"}))
    assert eda.find_latest_eda_sidecar("POP", tmp_path) is None
    good = tmp_path / "EDA_POP_good.json"
    good.write_text(
        json.dumps({"variety": "POP", "dataset_sha256": hashlib.sha256(b"current").hexdigest()})
    )
    assert eda.find_latest_eda_sidecar("POP", tmp_path) == good
    data.write_bytes(b"updated")
    assert eda.find_latest_eda_sidecar("POP", tmp_path) is None


def annual_data():
    dates = list(pd.date_range("2023-01-01", periods=15)) + list(
        pd.date_range("2024-01-01", periods=15)
    )
    return pd.DataFrame(
        {"FUNDO": "A", "FORMATO": "G", "FECHA": dates, "KG/HA": np.arange(30.0) + 100}
    )


def test_annual_lags_never_use_same_year_labels():
    X = annual_data()
    y = pd.Series(np.arange(30.0) + 1)
    one = ClosedYearLagTransformer().fit_transform(X, y)
    y.iloc[15:] += 10000
    model = ClosedYearLagTransformer()
    two = model.fit_transform(X, y)
    pd.testing.assert_frame_equal(one, two)
    pd.testing.assert_frame_equal(two, model.transform(X.copy()))
    pd.testing.assert_frame_equal(two, model.transform(X.iloc[::-1]).iloc[::-1])
    assert one.iloc[:15]["KG_JR_H_lag_FF_7"].eq(-1.0).all()
    assert one.iloc[15:]["KG_JR_H_lag_FF_7"].nunique() == 1


def test_inner_years_do_not_mix_campaigns():
    X = annual_data()
    splits = list(AnnualInnerSplit().split(X))
    assert len(splits) == 1
    for tr, te in splits:
        assert X.iloc[tr].FECHA.dt.year.max() < X.iloc[te].FECHA.dt.year.min()


def test_cascade_backtest_distinguishes_failed_coverage():
    dates = pd.Series(
        list(pd.date_range("2023-01-01", periods=120))
        + list(pd.date_range("2024-01-01", periods=60))
    )
    metadata = build_conformal_metadata(
        np.ones(180),
        np.r_[np.ones(120), np.ones(60) + 100],
        pd.Series(["A"] * 180),
        pd.Series(["G"] * 180),
        dates,
        temporal_nested=True,
    )
    assert metadata["backtest_coverage"] == 0
    assert metadata["coverage_status"] == "below_target"
    assert metadata["coverage_by_group"][0]["mean_width"] == 0
    assert metadata["q_global"] == 100  # no usar retrospectivamente esta banda en el backtest


def test_no_previous_summary_attached(tmp_path, monkeypatch):
    from src.diagnostics import eda
    from src.orchestration import variety_runner

    monkeypatch.setattr(variety_runner, "ARTIFACTS_DIR", tmp_path)
    monkeypatch.setattr(eda, "find_latest_eda_sidecar", lambda *args, **kwargs: None)
    (tmp_path / "variety_summary_POP.json").write_text('{"old": true}')
    artifacts = variety_runner._champion_artifacts(
        "POP", {"new": True}, None, None, logging.getLogger()
    )
    assert [p for p, folder in artifacts] == [str(tmp_path / "champion_POP.json")]


def test_version_pagination_and_deleted_runs(monkeypatch):
    from src.step_06_track import mlflow_registry

    class Page(list):
        pass

    one = Page([NS(data=NS(tags={"version": "v25"}))])
    one.token = "next"
    two = Page([NS(data=NS(tags={"version": "v100"}))])
    two.token = None
    client = Mock()
    client.get_experiment_by_name.return_value = NS(experiment_id="1")
    client.search_runs.side_effect = [one, two]
    monkeypatch.setattr(mlflow_registry.mlflow.tracking, "MlflowClient", lambda: client)
    assert mlflow_registry.next_run_version("experiment", "lgb") == 101
    assert client.search_runs.call_args.kwargs["page_token"] == "next"
    client.get_experiment_by_name.side_effect = RuntimeError("offline")
    with pytest.raises(RuntimeError):
        mlflow_registry.next_run_version("experiment", "lgb")


def test_common_evaluation_uses_only_future_years():
    from src.orchestration.common_evaluation import compare_frozen_models

    class Frozen(dict):
        def predict(self, frame):
            return np.ones(len(frame)) * 2

    def model(date):
        return Frozen(
            preprocessor=NS(
                named_steps={
                    "lag_features": NS(history_=pd.DataFrame({"FECHA": [pd.Timestamp(date)]}))
                }
            )
        )

    X = pd.DataFrame({"FECHA": pd.to_datetime(["2024-12-31"] * 30 + ["2025-01-01"] * 30)})
    business = pd.DataFrame({"H-EF": [8.0] * 60, "KG/JR": [16.0] * 60})
    proof = compare_frozen_models(model("2023-12-31"), model("2024-01-01"), X, business)
    assert len(proof["truth"]) == 30
    assert proof["first_evaluation_year"] == 2025
    assert proof["candidate_metrics"]["mae"] == 0
    with pytest.raises(ValueError, match=">=30"):
        compare_frozen_models(model("2025-01-01"), model("2024-01-01"), X, business)


def test_common_evidence_binds_runs_and_recomputes_metrics(tmp_path):
    from mlflow.exceptions import MlflowException

    from src.orchestration.common_evaluation import common_evaluation_improves

    runs = [
        NS(
            info=NS(run_id=role),
            data=NS(
                tags={
                    "pipeline_sha256": role,
                    "variety": "POP",
                    "training_last_date": "2024-12-31",
                }
            ),
        )
        for role in ["candidate", "incumbent"]
    ]
    truth = np.arange(30.0) + 10
    proof = {
        "schema": 1,
        "dataset_sha256": "a" * 64,
        "variety": "POP",
        "training_cutoffs": ["2024-12-31", "2024-12-31"],
        "dates": ["2025-01-01"] * 30,
        "truth": truth.tolist(),
        "candidate_pred": truth.tolist(),
        "incumbent_pred": (truth + 10).tolist(),
    }
    for role in ["candidate", "incumbent"]:
        proof[f"{role}_run_id"] = role
        proof[f"{role}_pipeline_sha256"] = role
    path = tmp_path / "proof.json"
    client = Mock(download_artifacts=Mock(return_value=str(path)))
    path.write_text(json.dumps(proof))
    assert common_evaluation_improves(client, *runs)
    proof["candidate_pred"] = (truth + 20).tolist()
    proof["candidate_metrics"] = {"mape": 0.0, "r2": 1.0}
    path.write_text(json.dumps(proof))
    assert not common_evaluation_improves(client, *runs)
    proof["candidate_pred"] = truth.tolist()
    proof["training_cutoffs"] = ["2023-12-31", "2023-12-31"]
    path.write_text(json.dumps(proof))
    assert not common_evaluation_improves(client, *runs)
    client.download_artifacts.side_effect = MlflowException("missing")
    assert not common_evaluation_improves(client, *runs)


def test_descriptive_verdict_never_authorizes_production():
    from src.step_05_evaluate.explainability.verdict import compute_verdict

    verdict = compute_verdict(full_mape_pct=1.0, abs_gap=0.001)
    assert "Listo para producción" not in str(verdict)
    assert "Error OOF bajo" in str(verdict)


def test_failed_execution_preserves_its_own_summary(tmp_path, monkeypatch):
    from src.orchestration import variety_runner

    monkeypatch.setattr(variety_runner, 'ARTIFACTS_DIR', tmp_path)
    monkeypatch.setattr(variety_runner, 'set_experiment', lambda *a: None)
    monkeypatch.setattr(variety_runner, '_run_model_loop', lambda **k: ([], ['lgb', 'xgb']))
    args = argparse.Namespace(experiment_prefix='test-')
    one = variety_runner.train_variety('POP', ['lgb', 'xgb'], args, {}, logging.getLogger())
    two = variety_runner.train_variety('POP', ['lgb', 'xgb'], args, {}, logging.getLogger())
    assert one['execution_id'] != two['execution_id']
    for result in (one, two):
        path = tmp_path / 'executions' / result['execution_id'] / 'variety_summary_POP.json'
        assert json.loads(path.read_text()) == result
        assert result['status'] == 'failed'
