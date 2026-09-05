"""Bandas empíricas temporales; modelos legacy conservan predicción sin banda."""

from __future__ import annotations

import numpy as np
import pandas as pd


def conformal_halfwidths(conformal: dict, df: pd.DataFrame, n: int) -> np.ndarray:
    """Semiancho de banda por fila: cuantil conformal del fundo (cascade
    a global) x factor cold-start si el FUNDO__FORMATO no tiene historia
    suficiente en train (factor heurístico, no cobertura garantizada)."""
    q_global = float(conformal.get("q_global", 0.0))
    q_by_fundo = conformal.get("q_by_fundo", {}) or {}
    known_ff = set(conformal.get("known_ff", []) or [])
    cold_factor = float(conformal.get("cold_factor", 2.0))

    fundos = df["FUNDO"].astype(str) if "FUNDO" in df.columns else pd.Series([""] * n)
    formatos = df["FORMATO"].astype(str) if "FORMATO" in df.columns else pd.Series([""] * n)
    out = np.empty(n, dtype=float)
    for i, (f, fmt) in enumerate(zip(fundos, formatos, strict=True)):
        q = q_by_fundo.get(f, q_global)
        if known_ff and f"{f}__{fmt}" not in known_ff:
            q *= cold_factor
        out[i] = q
    return out


def predict_with_halfwidths(target, df: pd.DataFrame):
    """(predicciones, semianchos|None) para cualquier modelo servible.

    `target` es el sklearn real (OOFEnsembleRegressor desempaquetado del
    pyfunc) o el pyfunc mismo si no se pudo desempaquetar.
    """
    conformal = getattr(target, "conformal_", None)
    if conformal and conformal.get("coverage_guarantee") == "empirical_temporal_backtest":
        preds = np.asarray(target.predict(df), dtype=float)
        return preds, conformal_halfwidths(conformal, df, len(preds))
    return target.predict(df), None
