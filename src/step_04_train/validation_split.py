"""Particiones ligeras usadas por early stopping.

Este módulo no importa XGBoost ni LightGBM, de modo que la política temporal
puede probarse sin cargar librerías nativas.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import (
    EARLY_STOPPING_MIN_VAL,
    EARLY_STOPPING_VAL_FRACTION,
)


def temporal_tail_holdout_indices(n_rows: int) -> tuple[np.ndarray, np.ndarray]:
    """Devuelve ``(train, valid)`` usando el tramo final como validación."""

    if n_rows < 2:
        raise ValueError("early stopping requiere al menos dos filas")
    n_val = min(
        max(int(n_rows * EARLY_STOPPING_VAL_FRACTION), EARLY_STOPPING_MIN_VAL),
        n_rows // 3,
    )
    n_val = max(1, n_val)
    split_at = n_rows - n_val
    return np.arange(split_at), np.arange(split_at, n_rows)


def temporal_date_holdout_indices(dates) -> tuple[np.ndarray, np.ndarray]:
    """Reserva fechas completas; nunca divide una fecha entre train y holdout."""
    values = pd.to_datetime(pd.Series(np.asarray(dates)), errors="raise")
    if values.isna().any() or not values.is_monotonic_increasing:
        raise ValueError("Early stopping requiere fechas válidas ordenadas")
    _, tail = temporal_tail_holdout_indices(len(values))
    boundary = values.iloc[tail[0]]
    train = np.flatnonzero((values < boundary).to_numpy())
    valid = np.flatnonzero((values >= boundary).to_numpy())
    if not len(train):
        raise ValueError("Historia insuficiente para separar fechas de early stopping")
    return train, valid
