import numpy as np
import pandas as pd
import pytest

from src.step_03_features.lag_features import (
    LagFeatureTransformer,
    _frozen_history_features,
    _frozen_history_features_reference,
    lag_output_columns,
)


def test_inference_rows_do_not_become_history_for_each_other() -> None:
    history = pd.DataFrame(
        {
            "FUNDO": ["F1"] * 4,
            "FORMATO": ["A"] * 4,
            "FECHA": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-03"]),
            "KG/HA": [1.0, 2.0, 3.0, 4.0],
        }
    )
    transformer = LagFeatureTransformer().fit(history, pd.Series([1.0, 2.0, 3.0, 4.0]))
    query = pd.DataFrame(
        {
            "FUNDO": ["F1", "F1"],
            "FORMATO": ["A", "A"],
            "FECHA": pd.to_datetime(["2024-01-04", "2024-01-05"]),
            "KG/HA": [100.0, 20.0],
        }
    )

    alone = transformer.transform(query.iloc[[1]])
    in_batch = transformer.transform(query).iloc[[1]].reset_index(drop=True)
    columns = lag_output_columns(transformer.flags_)

    assert np.allclose(alone[columns], in_batch[columns], equal_nan=True)
    assert alone.loc[0, "KG_HA_lag_FF_7"] == 2.5
    assert alone.loc[0, "days_since_last_FF"] == 2.0

    reference = _frozen_history_features_reference(
        query,
        transformer.history_,
        transformer.flags_,
        transformer.fundo_first_seen_,
    )
    assert np.allclose(transformer.transform(query)[columns], reference[columns], equal_nan=True)


@pytest.mark.parametrize("exante", [False, True])
def test_vectorized_lags_match_scalar_oracle_with_all_feature_families(exante: bool) -> None:
    rows = 90
    index = np.arange(rows, dtype=float)
    history = pd.DataFrame(
        {
            "FUNDO": np.where(index % 2 == 0, "F1", "F2"),
            "FORMATO": np.where(index % 3 == 0, "A", "B"),
            "FECHA": pd.date_range("2022-01-01", periods=rows, freq="14D"),
            "KG/HA": 100.0 + index,
            "P/BAYA": 1.0 + index / 100.0,
            "DPC": 5.0 + index / 10.0,
            "KG/JR_H": 2.0 + index / 50.0,
        }
    )
    query = history.iloc[-12:].drop(columns="KG/JR_H").reset_index(drop=True)
    query["FECHA"] = query["FECHA"] + pd.Timedelta(days=500)
    flags = {
        "simple_lags": True,
        "target_volatility": True,
        "feature_lags": True,
        "seasonal_2y": True,
        "log_derived": True,
        "exante": exante,
    }
    first_seen = history.groupby("FUNDO")["FECHA"].min().to_dict()

    actual = _frozen_history_features(query, history, flags, first_seen)
    expected = _frozen_history_features_reference(query, history, flags, first_seen)
    columns = lag_output_columns(flags)

    assert np.allclose(actual[columns], expected[columns], equal_nan=True)
