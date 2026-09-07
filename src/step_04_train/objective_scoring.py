"""Objetivo numérico compartido por Optuna y la selección de ensembles.

No construye modelos, no conoce estudios ni aprende estadísticas fuera del fold.
"""
from __future__ import annotations

import logging

import numpy as np
from sklearn.metrics import mean_absolute_error

logger = logging.getLogger(__name__)


def score_predictions(y_true, y_pred) -> float:
    """Metrica que Optuna minimiza en cada inner fold (ver OPTUNA_OBJECTIVE_METRIC).

    "mae" (default) reproduce EXACTAMENTE el comportamiento historico. Las otras
    dos alinean el tuning con la metrica que decide el campeon (MAPE), porque el
    optimo de MAE y el de MAPE no coinciden en un target derecho-sesgado.

    Cualquier valor no reconocido cae a "mae" con warning: una env var mal escrita
    NO debe cambiar en silencio el criterio de seleccion de hiperparametros.
    """
    from src.config import OPTUNA_OBJECTIVE_METRIC, TEMPORAL_MAPE_REL_FLOOR

    metric = OPTUNA_OBJECTIVE_METRIC
    if metric == "mae":
        return float(mean_absolute_error(y_true, y_pred))

    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)

    if metric == "mae_log":
        return float(
            mean_absolute_error(np.log1p(np.clip(yt, 0.0, None)), np.log1p(np.clip(yp, 0.0, None)))
        )

    if metric == "mape":
        from src.step_05_evaluate.metrics import mape_safe

        med = float(np.nanmedian(np.abs(yt))) if len(yt) else 0.0
        floor = max(1e-9, TEMPORAL_MAPE_REL_FLOOR * med)
        score = mape_safe(yt, yp, min_denom=floor)
        return float(score) if np.isfinite(score) else float("inf")

    logger.warning(
        "OPTUNA_OBJECTIVE_METRIC=%r no reconocido (validos: mae, mape, mae_log); usando 'mae'",
        metric,
    )
    return float(mean_absolute_error(y_true, y_pred))


