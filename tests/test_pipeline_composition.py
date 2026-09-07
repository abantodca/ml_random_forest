"""Contrato de composición: aislamiento, parametrización y equivalencia numérica."""

from __future__ import annotations

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline

from src.pipeline import (
    create_ensemble_pipeline,
    create_preprocessing_pipeline,
    create_training_pipeline,
)
from src.step_04_train.oof_ensemble import OOFEnsembleRegressor
from src.step_04_train.registry import get_backend
from src.step_04_train.temporal_pipeline import TemporalTrainingPipeline
from src.variety_config import VarietyConfig


@pytest.mark.parametrize("backend", ["lgb", "xgb"])
def test_composed_fit_matches_previous_assembly(backend, tmp_path):
    X = pd.DataFrame(
        {"FECHA": pd.date_range("2023-01-01", periods=180), "value": np.sin(np.arange(180) / 9)}
    )
    y = pd.Series(3 + X.value + np.arange(180) / 180)
    pre = Pipeline([("numeric", ColumnTransformer([("value", "passthrough", ["value"])]))])
    params = {
        "regressor__regressor__n_estimators": 8,
        "regressor__regressor__n_jobs": 1,
        "regressor__regressor__max_depth": 3,
    }
    cfg = VarietyConfig(variety="POP", sample_weight_high_season=False)
    # Referencia de la composición anterior: no usa la fábrica bajo prueba.
    old = TemporalTrainingPipeline(
        [("preprocessor", clone(pre)), ("regressor", get_backend(backend).factory())],
        weight_options={"high_season_months": None, "high_season_toggle": False},
    ).set_params(**params)
    expected = OOFEnsembleRegressor(old, n_models=2, random_state=17).fit(X, y)
    actual = create_ensemble_pipeline(
        backend, preprocessor=pre, variety_cfg=cfg, params=params, n_models=2, random_state=17
    )
    clone(actual).fit(X, y)  # contrato sklearn: constructor no aprende ni comparte estado
    actual.fit(X, y)
    np.testing.assert_array_equal(actual.predict(X), expected.predict(X))
    np.testing.assert_array_equal(actual.predict_training(X), expected.predict_training(X))
    assert actual.models_[0]["preprocessor"] is not actual.models_[1]["preprocessor"]
    assert not hasattr(pre["numeric"], "transformers_")
    path = tmp_path / "pipeline.joblib"
    joblib.dump(actual, path)
    np.testing.assert_array_equal(joblib.load(path).predict(X), expected.predict(X))


def test_default_pipeline_contains_preprocessing_and_parameter_routes():
    pipeline = create_training_pipeline("lgb")
    assert list(pipeline.named_steps) == ["preprocessor", "regressor"]
    assert list(pipeline["preprocessor"].named_steps) == list(
        create_preprocessing_pipeline().named_steps
    )
    pipeline.set_params(preprocessor__imputer__n_neighbors=3, regressor__regressor__max_depth=4)
    assert pipeline["preprocessor"]["imputer"].n_neighbors == 3
    assert pipeline["regressor"].regressor.max_depth == 4


def test_factory_rejects_unknown_backend_and_parameter():
    with pytest.raises(ValueError, match="no soportado"):
        create_training_pipeline("unknown")
    with pytest.raises(ValueError, match="Invalid parameter"):
        create_training_pipeline("xgb", params={"obsolete": 1})
