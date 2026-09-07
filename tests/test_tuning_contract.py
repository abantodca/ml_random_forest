from types import SimpleNamespace

import numpy as np
import optuna
import pandas as pd
import pytest

from src import config
from src.step_04_train import tuning
from src.step_04_train.tuning import _data_fingerprint


def test_optuna_fingerprint_includes_target() -> None:
    X = pd.DataFrame({"x": [1.0, 2.0], "FECHA": pd.to_datetime(["2024-01-01", "2024-01-02"])})
    y_a = pd.Series([1.0, 2.0])
    y_b = pd.Series([1.0, 3.0])

    assert _data_fingerprint(X, y_a, "xgb") != _data_fingerprint(X, y_b, "xgb")


@pytest.mark.parametrize("setting", ["PRUNER_STARTUP_TRIALS", "PRUNER_WARMUP_STEPS"])
def test_optuna_fingerprint_includes_pruner_settings(monkeypatch, setting):
    X = pd.DataFrame({"x": [1.0, 2.0]})
    y = pd.Series([1.0, 2.0])
    before = _data_fingerprint(X, y, "lgb")
    monkeypatch.setattr(config, setting, getattr(config, setting) + 1)
    assert _data_fingerprint(X, y, "lgb") != before


def _controlled_objective(monkeypatch, scores):
    """Keep real Optuna decisions; replace expensive fits with known fold errors."""
    fits = []

    class Splitter:
        def get_n_splits(self, *args):
            return 9  # Requested count need not equal the actual temporal splits.

        def split(self, X, y):
            for index in range(len(scores)):
                yield np.array([0, 1]), np.array([index + 2])

    class Pipeline:
        def set_params(self, **params):
            return self

        def __getitem__(self, key):
            return SimpleNamespace(regressor_=SimpleNamespace(get_params=lambda: {}))

        def predict(self, X):
            return np.array([scores[i - 2] if i >= 2 else 0.0 for i in X.index])

    monkeypatch.setattr(tuning, "suggest_full_params", lambda *a, **kw: {})
    monkeypatch.setattr(tuning, "create_training_pipeline", lambda *a, **k: Pipeline())
    monkeypatch.setattr(tuning, "prepare_sample_weights", lambda *a, **kw: None)
    monkeypatch.setattr(
        tuning, "fit_with_optional_sample_weight", lambda *a, **kw: fits.append(True)
    )
    monkeypatch.setattr(config, "OPTUNA_OBJECTIVE_METRIC", "mae")
    monkeypatch.setattr(config, "OPTUNA_OBJECTIVE_STD_PENALTY", 0.0)
    monkeypatch.setattr(config, "OPTUNA_OBJECTIVE_GAP_PENALTY", 0.0)
    X = pd.DataFrame({"x": np.arange(len(scores) + 2)})
    y = pd.Series(np.zeros(len(X)))

    def objective(trial):
        return tuning._objective(trial, X, y, None, Splitter(), "lgb")

    return objective, fits


@pytest.mark.parametrize(
    ("scores", "expected_state", "expected_fits"),
    [
        ([10.0], optuna.trial.TrialState.COMPLETE, 1),
        ([10.0, 10.0], optuna.trial.TrialState.COMPLETE, 2),
        ([10.0, 10.0, 10.0], optuna.trial.TrialState.PRUNED, 2),
        ([0.5, 0.5, 10.0], optuna.trial.TrialState.COMPLETE, 3),
    ],
)
def test_median_pruning_only_saves_pending_folds(
    monkeypatch, scores, expected_state, expected_fits
):
    objective, fits = _controlled_objective(monkeypatch, scores)
    # Even an aggressive pruner cannot discard the first or final fold.
    study = optuna.create_study(
        sampler=optuna.samplers.TPESampler(seed=42, multivariate=True),
        pruner=optuna.pruners.MedianPruner(n_startup_trials=0, n_warmup_steps=0),
    )
    study.add_trial(
        optuna.trial.create_trial(
            value=1.0, intermediate_values=dict.fromkeys(range(len(scores)), 1.0)
        )
    )
    study.optimize(objective, n_trials=1)
    trial = study.trials[-1]
    assert trial.state == expected_state
    assert len(fits) == expected_fits
    assert len(trial.user_attrs["inner_fold_diagnostics"]) == expected_fits
    if expected_state == optuna.trial.TrialState.COMPLETE:
        assert trial.value == pytest.approx(np.mean(scores))
        assert trial.intermediate_values[len(scores) - 1] == trial.value


def test_pruning_reports_the_penalized_objective(monkeypatch):
    objective, _ = _controlled_objective(monkeypatch, [2.0, 4.0])
    monkeypatch.setattr(config, "OPTUNA_OBJECTIVE_STD_PENALTY", 0.5)
    monkeypatch.setattr(config, "OPTUNA_OBJECTIVE_GAP_PENALTY", 0.25)
    study = optuna.create_study(pruner=optuna.pruners.NopPruner())
    study.optimize(objective, n_trials=1)
    trial = study.trials[0]
    assert trial.value == pytest.approx(4.25)
    assert trial.intermediate_values == {0: 2.5, 1: 4.25}
