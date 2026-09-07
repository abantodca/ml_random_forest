"""Bandas empíricas temporales; modelos legacy conservan predicción sin banda."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.step_05_evaluate.conformal_bands import conformal_halfwidths


def predict_with_halfwidths(target, df: pd.DataFrame):
    """(predicciones, semianchos|None) para cualquier modelo servible.

    `target` es el sklearn real (OOFEnsembleRegressor desempaquetado del
    pyfunc) o el pyfunc mismo si no se pudo desempaquetar.
    """
    conformal = getattr(target, "conformal_", None)
    if (conformal and conformal.get("coverage_guarantee") == "empirical_temporal_backtest"
            and conformal.get("coverage_status") == "passed"):
        preds = np.asarray(target.predict(df), dtype=float)
        return preds, conformal_halfwidths(conformal, df, len(preds))
    return target.predict(df), None
