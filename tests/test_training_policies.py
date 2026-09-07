"""Políticas numéricas reutilizables sin dependencia del orquestador Optuna."""
import subprocess
import sys

import numpy as np
import pytest

from src import config
from src.step_04_train.objective_scoring import score_predictions


@pytest.mark.parametrize('metric', ['mae', 'mae_log', 'mape', 'unknown'])
def test_objective_preserves_its_scale(monkeypatch, metric):
    monkeypatch.setattr(config, 'OPTUNA_OBJECTIVE_METRIC', metric)
    truth = np.array([2., 4., 8.])
    pred = np.array([3., 2., 7.])
    if metric == 'mae_log':
        expected = np.abs(np.log1p(truth) - np.log1p(pred)).mean()
    elif metric == 'mape':
        expected = (np.abs(truth-pred)/truth).mean()*100
    else:
        expected = np.abs(truth-pred).mean()
    assert score_predictions(truth, pred) == pytest.approx(expected)


@pytest.mark.parametrize('backend', ['lgb', 'xgb'])
def test_weighted_fit_and_selection_import_do_not_load_tuning(backend):
    # Proceso nuevo: la suite principal ya importa tuning en otros contratos.
    code = '''
import sys
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from src.pipeline import create_training_pipeline
from src.step_04_train.ensemble_selection import select_ensemble_params
from src.step_04_train.sample_weights import prepare_sample_weights
import logging
X = pd.DataFrame({'FECHA': pd.date_range('2024-01-01', periods=180),
                  'value': np.sin(np.arange(180)/9)})
y = pd.Series(3 + X.value)
weights = prepare_sample_weights(y, True, logging.getLogger(), X=X, emit_log=False)
pre = Pipeline([('numeric', ColumnTransformer([('value', 'passthrough', ['value'])]))])
model = create_training_pipeline(sys.argv[1], preprocessor=pre, params={
    'regressor__regressor__n_estimators': 8, 'regressor__regressor__n_jobs': 1})
model.fit(X, y, regressor__sample_weight=weights)
assert model.early_stopping_diagnostics_['calibration_available']
assert np.isfinite(model.predict(X)).all()
assert 'src.step_04_train.tuning' not in sys.modules
'''
    subprocess.run([sys.executable, '-c', code, backend], check=True, capture_output=True, text=True)


def test_xgb_fundo_balance_uses_only_training_frequencies():
    import logging

    import pandas as pd

    from src.step_04_train.sample_weights import prepare_sample_weights

    # Target constante aísla el balance del peso por densidad. El grupo menor
    # tiene 4 veces menos filas: su factor relativo debe ser sqrt(4), no 4.
    X = pd.DataFrame({'FUNDO': ['A9'] * 8 + ['LN'] * 2})
    y = pd.Series(np.ones(10))
    weights = prepare_sample_weights(
        y, True, logging.getLogger(), X=X, model_type='xgb',
        high_season_toggle=False, emit_log=False,
    )
    assert weights.mean() == pytest.approx(1)
    assert weights[-1] / weights[0] == pytest.approx(2)
    # Una partición con un solo fundo no hereda el desequilibrio del padre.
    subset = prepare_sample_weights(
        y.iloc[:8], True, logging.getLogger(), X=X.iloc[:8], model_type='xgb',
        high_season_toggle=False, emit_log=False,
    )
    np.testing.assert_allclose(subset, np.ones(8))
    legacy = prepare_sample_weights(
        y, True, logging.getLogger(), X=X, high_season_toggle=False, emit_log=False,
    )
    lgb = prepare_sample_weights(
        y, True, logging.getLogger(), X=X, model_type='lgb',
        high_season_toggle=False, emit_log=False,
    )
    np.testing.assert_array_equal(legacy, lgb)
    assert prepare_sample_weights(y, False, logging.getLogger(), X=X, model_type='xgb') is None


@pytest.mark.parametrize('backend', ['lgb', 'xgb'])
def test_backend_weight_policy_survives_pipeline_clone(backend):
    from sklearn.base import clone

    from src.pipeline import create_training_pipeline

    model = clone(create_training_pipeline(backend))
    assert model.weight_options['model_type'] == backend
