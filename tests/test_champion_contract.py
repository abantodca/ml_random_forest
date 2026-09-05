from src.step_05_evaluate.champion import ModelResult, select_champion


def _result(name: str, *, mape: float, elapsed: float, gap: float = 0.1) -> ModelResult:
    return ModelResult(
        model_type=name,
        metrics={"nested_cv_gap_mean": gap, "nested_cv_mae_mean": 1.0},
        business_metrics_oof={"mape": mape},
        best_params={},
        mlflow_run_id=f"run-{name}",
        pipeline_path=f"{name}.joblib",
        elapsed_seconds=elapsed,
    )


def test_tied_models_choose_the_fastest() -> None:
    slow = _result("slow", mape=10.0, elapsed=20.0)
    fast = _result("fast", mape=10.4, elapsed=5.0)

    assert select_champion([slow, fast]) is fast


def test_gap_gate_has_priority_over_lower_mape() -> None:
    overfit = _result("overfit", mape=5.0, elapsed=1.0, gap=0.8)
    valid = _result("valid", mape=12.0, elapsed=20.0, gap=0.1)

    assert select_champion([overfit, valid]) is valid


def test_nan_mape_never_wins_when_finite_candidate_exists() -> None:
    invalid = _result("invalid", mape=float("nan"), elapsed=1.0)
    valid = _result("valid", mape=12.0, elapsed=20.0)

    assert select_champion([invalid, valid]) is valid
    assert select_champion([valid, invalid]) is valid
