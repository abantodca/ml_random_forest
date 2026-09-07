from contextlib import contextmanager
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from mlflow.exceptions import MlflowException

from src import config
from src.orchestration import promotion
from src.utils.model_registry import registered_model_name
from src.utils.promotion_lock import promotion_lock


@pytest.fixture
def candidate(monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_TEMPORAL_GATE", True)
    tags = dict(variety="POP", product_mode="nowcasting", exante_mode="false", tuning="prod",
                require_temporal_gate="true", git_commit="a"*40, dataset_sha256="b"*64,
                image_digest="sha256:"+"c"*64, dataset_s3_key="data.xlsx",
                dataset_s3_version_id="v1", evaluation_contract_sha256="d"*64,
                git_dirty="false", cv_outer_strategy="temporal_year")
    metrics = dict(business_oof_mape=5., business_oof_r2=.9, nested_cv_gap_mean=.1,
                   nested_cv_mae_mean=1., baseline_skill_mae=.5, temporal_mape_oof=5.,
                   temporal_baseline_skill_mae=.5, temporal_n_folds=3.,
                   temporal_min_test_rows=100., temporal_annual_validation=1., temporal_validation_nested=1.)
    run = NS(info=NS(status="FINISHED", lifecycle_stage="active"), data=NS(tags=tags, metrics=metrics))
    client = Mock()
    client.get_model_version.return_value = NS(version="2", run_id="run2", source="models:/test")
    client.get_run.return_value = run
    client.get_model_version_by_alias.side_effect = MlflowException("absent", error_code=3002)
    monkeypatch.setattr(promotion, "verify_model_artifacts", lambda candidate: None)
    return client, run


def test_validate_only_never_writes_or_locks(candidate, monkeypatch):
    client, _ = candidate
    monkeypatch.setattr(promotion, "promotion_lock", Mock(side_effect=AssertionError("lock write")))
    promotion.promote_registered_model(client, registered_model_name("POP"), "2",
                                      "https://remote", validate_only=True)
    client.set_registered_model_alias.assert_not_called()
    client.set_model_version_tag.assert_not_called()


def test_registry_access_error_is_not_missing_incumbent(candidate):
    client, _ = candidate
    client.get_model_version_by_alias.side_effect = MlflowException("denied", error_code=1000)
    with pytest.raises(MlflowException):
        promotion.validate_candidate(client, registered_model_name("POP"), "2")
    client.set_registered_model_alias.assert_not_called()


@pytest.mark.parametrize("tag,value", [("git_dirty", "true"), ("tuning", "smoke"),
                                      ("product_mode", "exante"), ("dataset_s3_version_id", "null")])
def test_invalid_lineage_or_product_rejected(candidate, tag, value):
    client, run = candidate
    run.data.tags[tag] = value
    with pytest.raises(ValueError):
        promotion.validate_candidate(client, registered_model_name("POP"), "2")


def test_nonfinite_quality_blocks_explicit_promotion(candidate):
    client, run = candidate
    run.data.metrics["business_oof_mape"] = float("nan")
    with pytest.raises(ValueError):
        promotion.validate_candidate(client, registered_model_name("POP"), "2")


def test_changed_alias_aborts_write(candidate, monkeypatch):
    client, run = candidate
    version = client.get_model_version.return_value
    @contextmanager
    def lock(*args):
        yield
    monkeypatch.setattr(promotion, "promotion_lock", lock)
    monkeypatch.setattr(promotion, "validate_candidate", lambda *a, **k: (version, run, None))
    monkeypatch.setattr(promotion, "_find_served_version", lambda *a: NS(version="3", run_id="run3"))
    with pytest.raises(RuntimeError, match="Alias cambió"):
        promotion.promote_registered_model(client, "model", "2", "https://remote")
    client.set_registered_model_alias.assert_not_called()


def test_local_lock_excludes_second_writer(tmp_path, monkeypatch):
    monkeypatch.delenv("PROMOTION_LOCK_TABLE", raising=False)
    monkeypatch.delenv("AWS_BATCH_JOB_ID", raising=False)
    monkeypatch.delenv("AWS_EXECUTION_ENV", raising=False)
    monkeypatch.setenv("PROMOTION_LOCK_DIR", str(tmp_path))
    with (promotion_lock("model", "http://localhost:5000"),
          pytest.raises(BlockingIOError), promotion_lock("model", "http://localhost:5000")):
        pass


def test_remote_promotion_cannot_use_process_local_lock(monkeypatch):
    monkeypatch.delenv("PROMOTION_LOCK_TABLE", raising=False)
    with pytest.raises(RuntimeError), promotion_lock("model", "https://remote"):
        pass


@pytest.mark.parametrize("metric,value", [("temporal_min_test_rows", 5.),
                                          ("temporal_min_test_rows", 29.),
                                          ("temporal_annual_validation", 0.)])
def test_tiny_or_nonannual_folds_cannot_accredit_promotion(candidate, metric, value):
    client, run = candidate
    run.data.metrics[metric] = value
    with pytest.raises(ValueError):
        promotion.validate_candidate(client, registered_model_name("POP"), "2")
