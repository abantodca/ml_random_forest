from __future__ import annotations

import io

import joblib
import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from src.step_03_features.lag_features import LagFeatureTransformer


def _features(start: str, periods: int) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "FUNDO": ["A9"] * periods,
            "FORMATO": ["GRANEL"] * periods,
            "FECHA": pd.date_range(start, periods=periods, freq="7D"),
            "KG/HA": np.linspace(1000.0, 1400.0, periods),
            "P/BAYA": np.linspace(1.0, 1.4, periods),
            "DPC": np.arange(periods, dtype=float) + 10,
        }
    )


def test_lag_transformer_roundtrip_is_independent_of_runtime_flags(monkeypatch) -> None:
    train = _features("2024-01-01", 16)
    future = _features("2025-01-01", 3)
    target = pd.Series(np.linspace(2.0, 3.0, len(train)))
    transformer = LagFeatureTransformer().fit(train, target)
    expected = transformer.transform(future)

    payload = io.BytesIO()
    joblib.dump(transformer, payload)
    monkeypatch.setenv("ENABLE_SIMPLE_LAGS", "1")
    payload.seek(0)
    restored = joblib.load(payload)

    assert restored.flags_ == transformer.flags_
    assert_frame_equal(restored.transform(future), expected)
