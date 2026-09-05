"""Sesgo direccional por subgrupo (sobreestima o subestima sistematicamente).

Diferencia clave vs `actions.recommended_actions`:
  - `recommended_actions` mira MAGNITUD del error (MAPE > 1.5x global).
  - Este mira DIRECCION del error (mean(signed_residual) consistente).

Un subgrupo con MAPE razonable PERO con bias=+8% sostenido le cuesta
dinero al negocio sin disparar el filtro de magnitud. Las predicciones
llegan en rango aceptable pero todas hacia el mismo lado, generando
subestimacion estructural.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class GroupBias:
    """Sesgo direccional del modelo en un subgrupo (FUNDO / FORMATO)."""

    group_value: str
    n: int
    mean_signed_bias: float
    bias_pct_of_real_mean: float
    direction: str


def _group_bias(
    category: str,
    mask: np.ndarray,
    real: np.ndarray,
    pred: np.ndarray,
    *,
    min_n: int,
    bias_threshold_pct: float,
) -> GroupBias | None:
    n_rows = int(mask.sum())
    if n_rows < min_n:
        return None
    category_real = real[mask]
    mean_real = float(np.mean(category_real))
    if abs(mean_real) < 1e-9:
        return None
    signed_bias = float(np.mean(pred[mask] - category_real))
    bias_pct = signed_bias / mean_real * 100.0
    if abs(bias_pct) < bias_threshold_pct:
        return None
    direction = "sobreestima" if bias_pct > 0 else "subestima" if bias_pct < 0 else "neutro"
    return GroupBias(
        group_value=str(category),
        n=n_rows,
        mean_signed_bias=signed_bias,
        bias_pct_of_real_mean=bias_pct,
        direction=direction,
    )


def residual_bias_by_group(
    *,
    real: np.ndarray,
    pred: np.ndarray,
    X_aligned: pd.DataFrame | None,
    col: str = "FUNDO",
    min_n: int = 10,
    bias_threshold_pct: float = 5.0,
) -> list[GroupBias]:
    """Devuelve solo grupos con |bias_pct| >= bias_threshold_pct, ordenados
    por |bias_pct| descendente. Lista vacia = sin sesgos significativos.
    """
    out: list[GroupBias] = []
    if X_aligned is None or col not in X_aligned.columns:
        return out
    real = np.asarray(real, dtype=float)
    pred = np.asarray(pred, dtype=float)
    if real.size == 0 or len(X_aligned) != real.size:
        return out

    groups = X_aligned[col].astype(str).reset_index(drop=True)
    for cat in groups.unique():
        if pd.isna(cat) or cat == "":
            continue
        mask = (groups == cat).to_numpy()
        bias = _group_bias(
            cat,
            mask,
            real,
            pred,
            min_n=min_n,
            bias_threshold_pct=bias_threshold_pct,
        )
        if bias is not None:
            out.append(bias)
    return sorted(out, key=lambda g: -abs(g.bias_pct_of_real_mean))
