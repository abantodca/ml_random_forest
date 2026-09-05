import pandas as pd

from src.step_04_train.tuning import _data_fingerprint


def test_optuna_fingerprint_includes_target() -> None:
    X = pd.DataFrame({"x": [1.0, 2.0], "FECHA": pd.to_datetime(["2024-01-01", "2024-01-02"])})
    y_a = pd.Series([1.0, 2.0])
    y_b = pd.Series([1.0, 3.0])

    assert _data_fingerprint(X, y_a, "xgb") != _data_fingerprint(X, y_b, "xgb")
