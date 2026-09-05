import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest

from src.step_05_evaluate.conformal_bands import build_conformal_metadata


@pytest.fixture
def predict_with_halfwidths():
    # Load the numerical serving contract without booting the API service facade.
    path = Path(__file__).resolve().parents[1] / "api/app/services/uncertainty.py"
    spec = importlib.util.spec_from_file_location("uncertainty_contract", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.predict_with_halfwidths


@pytest.mark.parametrize("metadata", [None, {"q_global": 1.0}])
def test_legacy_prediction_is_preserved_without_uncalibrated_band(metadata, predict_with_halfwidths):
    frame = pd.DataFrame({"FUNDO": ["F1"], "FORMATO": ["A"]})
    model = SimpleNamespace(predict=Mock(return_value=np.array([3.0])), conformal_=metadata)

    predictions, widths = predict_with_halfwidths(model, frame)

    np.testing.assert_array_equal(predictions, [3.0])
    assert widths is None
    model.predict.assert_called_once_with(frame)


def test_temporal_calibration_reaches_serving_with_cold_start_adjustment(predict_with_halfwidths):
    n = 120
    metadata = build_conformal_metadata(
        np.full(n, 3.0), np.full(n, 2.0),
        pd.Series(["F1"] * n), pd.Series(["A"] * n),
        dates=pd.Series(pd.date_range("2024-01-01", periods=n)),
        temporal_nested=True,
    )
    assert metadata is not None
    assert metadata["n_calibration"] == n
    assert metadata["coverage_guarantee"] == "empirical_temporal_backtest"
    frame = pd.DataFrame({"FUNDO": ["F1", "F2"], "FORMATO": ["A", "B"]})
    model = SimpleNamespace(
        predict=Mock(return_value=np.array([3.0, 4.0])), conformal_=metadata,
    )

    predictions, widths = predict_with_halfwidths(model, frame)

    np.testing.assert_array_equal(predictions, [3.0, 4.0])
    np.testing.assert_array_equal(widths, [1.0, 2.0])


def test_non_temporal_residuals_cannot_publish_calibration():
    assert build_conformal_metadata(
        np.ones(120), np.zeros(120), pd.Series(["F1"] * 120),
        pd.Series(["A"] * 120), temporal_nested=False,
    ) is None
