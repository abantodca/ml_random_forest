from __future__ import annotations

import io

import joblib
import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from src.diagnostics.eda import _json_safe
from src.step_02_clean.imputers import CustomKNNImputer
from src.step_03_features.feature_engineering import FeatureGenerator
from src.step_05_evaluate.explainability.actions import recommended_actions
from src.step_05_evaluate.explainability.bias import residual_bias_by_group


def _raw_features(rows: int = 40) -> pd.DataFrame:
    index = np.arange(rows, dtype=float)
    return pd.DataFrame(
        {
            "KG/HA": 100.0 + index,
            "%INDUS": 10.0 + index % 5,
            "DPC": 1.0 + index % 7,
            "P/BAYA": 2.0 + index % 3,
            "HA": 1.0 + index % 2,
            "DIA_COSECHA": index + 1,
            "FORMATO": np.where(index % 2 == 0, "A", "B"),
            "FUNDO": np.where(index % 3 == 0, "F1", "F2"),
            "FECHA": pd.date_range("2024-01-01", periods=rows, freq="7D"),
        }
    )


def test_feature_generator_roundtrip_preserves_columns_and_values() -> None:
    features = _raw_features()
    target = pd.Series(np.linspace(2.0, 4.0, len(features)))
    generator = FeatureGenerator(add_fundo_formato_interaction=True).fit(features, target)
    expected = generator.transform(features.iloc[-5:])

    payload = io.BytesIO()
    joblib.dump(generator, payload)
    payload.seek(0)
    restored = joblib.load(payload)

    assert restored.get_feature_names_out() == generator.get_feature_names_out()
    assert_frame_equal(restored.transform(features.iloc[-5:]), expected)


def test_knn_imputer_keeps_observed_values_and_fills_missing() -> None:
    features = _raw_features(15)
    observed = features.loc[0, "KG/HA"]
    features.loc[5, "KG/HA"] = np.nan
    imputer = CustomKNNImputer(n_neighbors=3).fit(features)

    transformed = imputer.transform(features)

    assert not transformed[imputer.numeric_cols_].isna().any().any()
    assert np.isclose(transformed.loc[0, "KG/HA"], observed)


def test_explainability_refactor_preserves_subgroup_actions_and_bias() -> None:
    real = np.full(20, 100.0)
    pred = np.r_[np.full(10, 130.0), np.full(10, 100.0)]
    groups = pd.DataFrame({"FUNDO": ["F1"] * 10 + ["F2"] * 10})

    actions = recommended_actions(
        abs_errors=np.abs(real - pred),
        real=real,
        X_aligned=groups,
        global_mape=10.0,
        abs_gap=0.0,
        full_mape=10.0,
    )
    biases = residual_bias_by_group(real=real, pred=pred, X_aligned=groups, min_n=10)

    assert any("F1" in action.title for action in actions)
    assert [(bias.group_value, bias.direction) for bias in biases] == [("F1", "sobreestima")]


def test_eda_json_conversion_removes_non_finite_numpy_values() -> None:
    converted = _json_safe({("a", 1): np.array([1.0, np.nan, np.inf]), "n": np.int64(3)})

    assert converted == {"a-1": [1.0, None, None], "n": 3}
