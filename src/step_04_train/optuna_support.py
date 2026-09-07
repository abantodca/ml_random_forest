"""Sampler reproducible por número de trial y diagnóstico persistible del estudio."""

from __future__ import annotations

import hashlib
import logging
import math

import optuna
from optuna.samplers import BaseSampler, TPESampler
from optuna.trial import TrialState


class TrialSeedTPESampler(BaseSampler):
    """TPE con RNG derivado de (seed, trial.number), también tras reanudación.

    El historial reside en el storage. Un sampler efímero por trial evita depender
    de un pickle del RNG y conserva la secuencia al reabrir estudios secuenciales.
    La ejecución distribuida puede ver historiales distintos: no promete la misma
    secuencia que una ejecución secuencial.
    """

    def __init__(self, seed: int, n_startup_trials: int = 10):
        if n_startup_trials < 1:
            raise ValueError("OPTUNA_STARTUP_TRIALS debe ser >= 1")
        self.seed = seed
        self.n_startup_trials = n_startup_trials
        self._samplers: dict[int, TPESampler] = {}

    def _sampler(self, trial):
        if trial.number not in self._samplers:
            seed = int(hashlib.sha256(f"{self.seed}:{trial.number}".encode()).hexdigest()[:8], 16)
            self._samplers[trial.number] = TPESampler(
                seed=seed,
                multivariate=True,
                group=True,
                warn_independent_sampling=True,
                n_startup_trials=self.n_startup_trials,
            )
        return self._samplers[trial.number]

    def before_trial(self, study, trial):
        self._sampler(trial).before_trial(study, trial)

    def infer_relative_search_space(self, study, trial):
        return self._sampler(trial).infer_relative_search_space(study, trial)

    def sample_relative(self, study, trial, search_space):
        return self._sampler(trial).sample_relative(study, trial, search_space)

    def sample_independent(self, study, trial, param_name, param_distribution):
        return self._sampler(trial).sample_independent(study, trial, param_name, param_distribution)

    def after_trial(self, study, trial, state, values):
        self._sampler(trial).after_trial(study, trial, state, values)
        self._samplers.pop(trial.number, None)


def study_report(study: optuna.Study) -> dict:
    """JSON por estudio: estados, tiempos, parámetros y folds de TODOS los trials."""
    rows = []
    for trial in study.get_trials(deepcopy=False):
        rows.append(
            {
                "number": trial.number,
                "state": trial.state.name,
                "value": trial.value
                if trial.value is not None and math.isfinite(trial.value)
                else None,
                "duration_seconds": trial.duration.total_seconds() if trial.duration else None,
                "params": trial.params,
                "diagnostics": trial.user_attrs,
                "intermediate_values": {
                    str(k): v if math.isfinite(v) else None
                    for k, v in trial.intermediate_values.items()
                },
            }
        )
    return {
        "study_name": study.study_name,
        "sampler": type(study.sampler).__name__,
        "seed": getattr(study.sampler, "seed", None),
        "startup_trials": getattr(study.sampler, "n_startup_trials", None),
        "pruner": type(study.pruner).__name__,
        "counts": {s.name: sum(t["state"] == s.name for t in rows) for s in TrialState},
        "trials": rows,
    }


def optimize_study(study, objective, n_trials, *, label, callback=None):
    """Guarda diagnóstico incluso ante fallos; no oculta errores de programación."""

    def measured(trial):
        try:
            value = float(objective(trial))
            if not math.isfinite(value):
                raise ValueError("El objetivo produjo un score no finito")
            return value
        except optuna.TrialPruned:
            trial.set_user_attr("stop_reason", "median_after_inner_fold")
            raise
        except Exception as exc:
            trial.set_user_attr("failure", f"{type(exc).__name__}: {exc}")
            raise

    try:
        study.optimize(
            measured,
            n_trials=n_trials,
            show_progress_bar=False,
            gc_after_trial=True,
            catch=(ValueError, FloatingPointError),
        )
    finally:
        report = study_report(study)
        logging.getLogger(__name__).info("Optuna %s | estados=%s", label, report["counts"])
        if callback is not None:
            callback(label, report)
    if not any(
        t.state == TrialState.COMPLETE and t.value is not None and math.isfinite(t.value)
        for t in study.trials
    ):
        raise RuntimeError(f"Optuna {label}: ningún ensayo completo con score finito")
