"""Selección de iteraciones aislada seguida de refit sobre todo el train.

Los pipelines antiguos conservan sus clases y su predict. Solo los nuevos
fits usan esta subclase; el test externo nunca participa en la calibración.
"""

from __future__ import annotations

import logging
import time

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor, early_stopping
from sklearn.base import clone
from sklearn.pipeline import Pipeline
from xgboost import XGBRegressor

from src.config import DATE_COLUMN, EARLY_STOPPING_MIN_ROWS, EARLY_STOPPING_ROUNDS
from src.step_04_train.early_stopping import (
    EarlyStoppingLGBMRegressor,
    EarlyStoppingXGBRegressor,
)
from src.step_04_train.target_transform import CAP_PERCENTILE
from src.step_04_train.validation_split import temporal_date_holdout_indices


class TemporalTrainingPipeline(Pipeline):
    """Pipeline sklearn con holdout antes de aprender cualquier transformación."""

    def __init__(self, steps, *, memory=None, verbose=False, weight_options=None):
        super().__init__(steps, memory=memory, verbose=verbose)
        self.weight_options = weight_options

    def fit(self, X, y=None, **params):
        started = time.perf_counter()
        if any(not key.startswith("regressor__") for key in params):
            raise ValueError("TemporalTrainingPipeline solo acepta parámetros de fit del regressor")
        base = self["regressor"].regressor
        if not isinstance(base, (EarlyStoppingLGBMRegressor, EarlyStoppingXGBRegressor)):
            return super().fit(X, y, **params)
        limit = int(base.n_estimators)
        selected = limit
        self.early_stopping_diagnostics_ = {
            "estimator_limit": limit,
            "refit_rows": len(X),
            "calibration_rows": 0,
            "holdout_rows": 0,
            "selected_iterations": limit,
        }
        lag_step = self["preprocessor"].named_steps.get("lag_features") if hasattr(self["preprocessor"], "named_steps") else None
        from src.step_03_features.lag_features import ClosedYearLagTransformer

        annual = isinstance(lag_step, ClosedYearLagTransformer)
        dates = pd.to_datetime(X[DATE_COLUMN])
        annual_train = np.flatnonzero((dates.dt.year < dates.dt.year.max()).to_numpy())
        annual_valid = np.flatnonzero((dates.dt.year == dates.dt.year.max()).to_numpy())
        can_calibrate = not annual or (len(annual_train) >= 30 and len(annual_valid) >= 12)
        if len(X) >= EARLY_STOPPING_MIN_ROWS and can_calibrate:
            tr, va = (annual_train, annual_valid) if annual else temporal_date_holdout_indices(X[DATE_COLUMN])
            Xt, Xv = X.iloc[tr], X.iloc[va]
            yt, yv = np.asarray(y)[tr], np.asarray(y)[va]
            pre = clone(self["preprocessor"])
            transformed_train = pre.fit_transform(Xt, yt)
            transformed_valid = pre.transform(Xv)
            cap = float(np.nanpercentile(yt, CAP_PERCENTILE))
            target_train = np.log1p(np.clip(yt, 0.0, cap))
            target_valid = np.log1p(np.clip(yv, 0.0, cap))
            weights = None
            if params.get("regressor__sample_weight") is not None:
                # Recalcular sin las etiquetas del holdout, no cortar pesos que
                # ya aprendieron su distribución. El refit conserva los originales.
                from src.step_04_train.sample_weights import prepare_sample_weights

                weights = prepare_sample_weights(
                    yt,
                    True,
                    logging.getLogger(__name__),
                    X=Xt,
                    emit_log=False,
                    **(self.weight_options or {}),
                )
            kwargs = base.get_params(deep=False)
            if isinstance(base, EarlyStoppingLGBMRegressor):
                calibrator = LGBMRegressor(**kwargs)
                calibrator.fit(
                    transformed_train,
                    target_train,
                    sample_weight=weights,
                    eval_set=[(transformed_valid, target_valid)],
                    eval_metric="l1",
                    callbacks=[early_stopping(EARLY_STOPPING_ROUNDS, verbose=False)],
                )
                selected = int(calibrator.best_iteration_ or limit)
            else:
                kwargs["early_stopping_rounds"] = EARLY_STOPPING_ROUNDS
                calibrator = XGBRegressor(**kwargs)
                calibrator.fit(
                    transformed_train,
                    target_train,
                    sample_weight=weights,
                    eval_set=[(transformed_valid, target_valid)],
                    verbose=False,
                )
                selected = int(calibrator.best_iteration) + 1
            self.early_stopping_diagnostics_.update(
                calibration_rows=len(tr),
                holdout_rows=len(va),
                selected_iterations=selected,
                calibration_last_date=str(Xt[DATE_COLUMN].max()),
                holdout_first_date=str(Xv[DATE_COLUMN].min()),
            )
        self.early_stopping_diagnostics_["history_policy"] = "closed_year" if annual else "legacy"
        self.early_stopping_diagnostics_["calibration_available"] = bool(self.early_stopping_diagnostics_["holdout_rows"])
        # No escalado heurístico de árboles. El preprocesador y el TTR se
        # reajustan con todo el train; la calibración nunca queda como modelo final.
        original = base.n_estimators
        base.n_estimators = selected
        try:
            # Guardar predicciones sobre EXACTAMENTE las features causales usadas
            # en fit. predict(X_train) reconstruye lags desde el historial y puede
            # incluir la propia etiqueta. No cambiar predict ni los pickles antiguos.
            transformed = self["preprocessor"].fit_transform(X, y)
            fit_params = {k.removeprefix("regressor__"): v for k, v in params.items()}
            fit_params["skip_internal_early_stopping"] = True
            self["regressor"].fit(transformed, y, **fit_params)
            self.training_columns_ = list(X.columns)
            keys = pd.util.hash_pandas_object(X, index=True).to_numpy()
            if len(np.unique(keys)) != len(keys):
                raise ValueError(
                    "La evaluación de entrenamiento requiere filas con identidad única"
                )
            self.training_predictions_ = pd.Series(
                self["regressor"].predict(transformed),
                index=keys,
            )
            self.early_stopping_diagnostics_.update(
                fit_seconds=time.perf_counter() - started,
                near_estimator_limit=selected >= 0.95 * limit,
                reached_estimator_limit=selected == limit,
            )
            return self
        finally:
            base.n_estimators = original

    def predict_training(self, X):
        """Evaluación histórica por identidad de fila, preservada al serializar.

        Filas presentes en fit usan su predicción causal guardada; las demás
        usan inferencia normal (necesario para los miembros del ensemble).
        No es una estimación OOF y nunca se usa para puntuar el test externo.
        """
        if not hasattr(self, "training_predictions_"):
            return self.predict(X)  # artefactos anteriores
        keys = pd.util.hash_pandas_object(X[self.training_columns_], index=True).to_numpy()
        result = self.training_predictions_.reindex(keys).to_numpy(copy=True)
        missing = np.isnan(result)
        if missing.any():
            result[missing] = self.predict(X.iloc[np.flatnonzero(missing)])
        return result
