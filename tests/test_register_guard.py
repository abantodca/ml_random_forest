from __future__ import annotations

import argparse
import logging
from types import SimpleNamespace

import mlflow
import pytest

from src import config
from src.orchestration.quality_gate import apply_quality_gate
from src.step_05_evaluate.champion import ModelResult


def _champion() -> ModelResult:
    return ModelResult(
        model_type="xgb",
        metrics={
            "nested_cv_gap_mean": 0.1,
            "nested_cv_mae_mean": 1.0,
            "baseline_skill_mae": 0.2,
            "temporal_validation_nested": 1.0,
        },
        business_metrics_oof={"mape": 10.0, "r2": 0.70},
        best_params={},
        mlflow_run_id="run-xgb",
        pipeline_path="xgb.joblib",
        elapsed_seconds=1.0,
    )


def _args(tuning: str = "prod", registry_stage: str = "None") -> argparse.Namespace:
    return argparse.Namespace(
        tuning=tuning,
        register_model=True,
        shadow_temporal_window=False,
        registry_stage=registry_stage,
    )


def _base_policy(monkeypatch) -> None:
    monkeypatch.setattr(config, "REGISTER_ENABLED", True)
    monkeypatch.setattr(config, "EXANTE_MODE", False)
    monkeypatch.setattr(config, "PRODUCT_MODE", "nowcasting")
    monkeypatch.setattr(config, "REQUIRE_TEMPORAL_GATE", False)


def test_smoke_never_registers(monkeypatch) -> None:
    _base_policy(monkeypatch)

    assert apply_quality_gate(_champion(), _args("smoke"), "POP", logging.getLogger()) is False


def test_exante_mode_never_registers(monkeypatch) -> None:
    _base_policy(monkeypatch)
    monkeypatch.setattr(config, "EXANTE_MODE", True)

    assert apply_quality_gate(_champion(), _args(), "POP", logging.getLogger()) is False


def test_temporal_gate_fails_closed_without_evidence(monkeypatch) -> None:
    _base_policy(monkeypatch)
    monkeypatch.setattr(config, "REQUIRE_TEMPORAL_GATE", True)

    assert apply_quality_gate(_champion(), _args(), "POP", logging.getLogger()) is False


def test_product_mode_must_be_explicit(monkeypatch) -> None:
    _base_policy(monkeypatch)
    monkeypatch.setattr(config, "PRODUCT_MODE", "")

    assert apply_quality_gate(_champion(), _args(), "POP", logging.getLogger()) is False


def test_high_gap_blocks_registration(monkeypatch) -> None:
    _base_policy(monkeypatch)
    champion = _champion()
    champion.metrics["nested_cv_gap_mean"] = 0.8

    assert apply_quality_gate(champion, _args(), "POP", logging.getLogger()) is False


def test_temporal_gate_rejects_post_tuning_diagnostic(monkeypatch) -> None:
    _base_policy(monkeypatch)
    monkeypatch.setattr(config, "REQUIRE_TEMPORAL_GATE", True)
    champion = _champion()
    champion.metrics.update(
        {
            "temporal_mape_oof": 10.0,
            "temporal_baseline_skill_mae": 0.2,
            "temporal_n_folds": 3.0,
            "temporal_validation_nested": 0.0,
        }
    )

    assert apply_quality_gate(champion, _args(), "POP", logging.getLogger()) is False


def _mock_incumbent(
    monkeypatch, *, mape: float, r2: float, incumbent_dataset: str = "same-data"
) -> None:
    class Client:
        def get_model_version_by_alias(self, model_name, alias):
            return SimpleNamespace(run_id="incumbent-run")

        def get_run(self, run_id):
            if run_id == "run-xgb":
                return SimpleNamespace(
                    data=SimpleNamespace(
                        metrics={},
                        tags={"dataset_sha256": "same-data", "cv_outer_strategy": "temporal_year", "evaluation_contract_sha256": "same-evaluation"},
                    )
                )
            return SimpleNamespace(
                data=SimpleNamespace(
                    metrics={
                        "business_oof_mape": mape,
                        "business_oof_r2": r2,
                        "temporal_validation_nested": 1.0,
                    },
                    tags={
                        "dataset_sha256": incumbent_dataset,
                        "evaluation_contract_sha256": "same-evaluation",
                        "cv_outer_strategy": "temporal_year",
                    },
                )
            )

    monkeypatch.setattr(mlflow.tracking, "MlflowClient", Client)


def test_production_promotion_requires_lower_error_and_higher_r2(monkeypatch) -> None:
    _base_policy(monkeypatch)
    _mock_incumbent(monkeypatch, mape=11.0, r2=0.75)

    assert (
        apply_quality_gate(
            _champion(), _args(registry_stage="Production"), "POP", logging.getLogger()
        )
        is False
    )


def test_production_promotion_accepts_joint_improvement(monkeypatch) -> None:
    _base_policy(monkeypatch)
    _mock_incumbent(monkeypatch, mape=11.0, r2=0.60)

    assert (
        apply_quality_gate(
            _champion(), _args(registry_stage="Production"), "POP", logging.getLogger()
        )
        is True
    )


def test_production_promotion_rejects_metrics_from_different_datasets(monkeypatch) -> None:
    _base_policy(monkeypatch)
    _mock_incumbent(monkeypatch, mape=11.0, r2=0.60, incumbent_dataset="other-data")

    assert (
        apply_quality_gate(
            _champion(), _args(registry_stage="Production"), "POP", logging.getLogger()
        )
        is False
    )



@pytest.mark.parametrize("field", ["business_mape", "business_r2", "nested_cv_gap_mean",
                                   "nested_cv_mae_mean", "baseline_skill_mae",
                                   "temporal_mape_oof", "temporal_baseline_skill_mae",
                                   "temporal_n_folds", "temporal_validation_nested"])
@pytest.mark.parametrize("invalid", [None, float("nan"), float("inf"), -float("inf"), "bad", True])
@pytest.mark.parametrize("stage", ["None", "Production"])
def test_invalid_evidence_never_registers(monkeypatch, field, invalid, stage):
    _base_policy(monkeypatch)
    monkeypatch.setattr(config, "REQUIRE_TEMPORAL_GATE", True)
    champion = _champion()
    champion.metrics.update(temporal_mape_oof=10.0, temporal_baseline_skill_mae=0.2,
                            temporal_n_folds=3.0)
    if field.startswith("business_"):
        champion.business_metrics_oof[field.removeprefix("business_")] = invalid
    else:
        champion.metrics[field] = invalid
    assert apply_quality_gate(champion, _args(registry_stage=stage), "POP", logging.getLogger()) is False


@pytest.mark.parametrize("folds", [0, -1, 2.5])
def test_invalid_fold_counts_rejected(monkeypatch, folds):
    _base_policy(monkeypatch)
    monkeypatch.setattr(config, "REQUIRE_TEMPORAL_GATE", True)
    champion = _champion()
    champion.metrics.update(temporal_mape_oof=10., temporal_baseline_skill_mae=0.2,
                            temporal_n_folds=folds)
    assert not apply_quality_gate(champion, _args(), "POP", logging.getLogger())
