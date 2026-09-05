"""Metadata de bandas conformal por grupo, calibrada con residuos OOF.

Reemplaza la heuristica ±1.96·std del ensemble que la API servia como "IC
95%" (revision experta 2026-06-11: los K=5 pipelines comparten ~80% del
train y sus predicciones estan correlacionadas — el std entre ellos mide
varianza del estimador, no el ruido residual; cobertura real << nominal).

Diseno:
    - Split conformal (cuantil de |residuo OOF| con correccion finita,
      mismo fundamento que statistical_tests.conformal_intervals) pero
      calibrado POR FUNDO: la heterogeneidad medida es real (q90 LN=0.66
      vs C6=1.57 en POP 2026-06-11) y una banda global miente en ambos
      extremos.
    - Grupos chicos (n < MIN_GROUP) caen al cuantil global (mismo patron
      cascade que OutlierCapper / imputer jerarquico).
    - `known_ff`: combinaciones FUNDO__FORMATO con historia suficiente en
      train. Una fila cuyo grupo NO esta aqui es cold-start: error medido
      ~2x (MAPE 31-36% vs 14%) -> la API debe marcar confidence="baja" y
      ensanchar la banda con `cold_factor`.

La metadata se ADJUNTA al pipeline final como atributo `conformal_`
(dict plano, pickle-safe) en single_run; la API publica bandas cuando la
metadata acredita calibración temporal nested. Los modelos legacy conservan
sus predicciones sin una banda heurística presentada como calibrada.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MIN_GROUP = 100
MIN_FF_KNOWN = 10
COLD_FACTOR = 2.0
RECENT_FRACTION = 0.25
MIN_RECENT = 100


def build_conformal_metadata(
    y_true: np.ndarray,
    y_pred_oof: np.ndarray,
    fundo: pd.Series,
    formato: pd.Series,
    dates: pd.Series | None = None,
    alpha: float = 0.10,
    *,
    temporal_nested: bool = False,
) -> dict[str, object] | None:
    """Construye la metadata de bandas a partir del OOF del nested CV.

    Devuelve dict pickle-safe:
        {
          "alpha": 0.10,
          "q_global": float,            # cuantil |residuo| con corr. finita
          "q_by_fundo": {fundo: q},     # solo fundos con n >= MIN_GROUP
          "known_ff": [..],             # claves FUNDO__FORMATO con historia
          "cold_factor": 2.0,
          "n_calibration": int,
        }
    o None si la procedencia no es temporal nested o no hay residuos
    suficientes (<20, igual que conformal_intervals).
    """
    if not np.isfinite(alpha) or not 0 < alpha < 1:
        raise ValueError("alpha debe estar entre 0 y 1")
    if not temporal_nested:
        return None

    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred_oof, dtype=float)
    if yt.ndim != 1 or yp.shape != yt.shape:
        raise ValueError("Targets y predicciones OOF deben ser vectores alineados")
    if len(fundo) != len(yt) or len(formato) != len(yt):
        raise ValueError("Grupos deben estar alineados con los residuos OOF")
    if dates is not None and len(dates) != len(yt):
        raise ValueError("Fechas deben estar alineadas con los residuos OOF")
    mask = np.isfinite(yt) & np.isfinite(yp)
    if mask.sum() < 20:
        return None

    abs_res = np.abs(yp[mask] - yt[mask])

    def _q(arr: np.ndarray) -> float:
        n = len(arr)
        level = min(1.0, (1 - alpha) * (n + 1) / n)
        return float(np.quantile(arr, level, method="higher"))

    recent_mask = np.zeros(len(abs_res), dtype=bool)
    backtest_coverage = float("nan")
    backtest_n = 0
    period_start = period_end = None
    if dates is not None:
        date_values = pd.to_datetime(dates.reset_index(drop=True), errors="coerce").to_numpy()[mask]
        valid_date_pos = np.flatnonzero(~pd.isna(date_values))
        if len(valid_date_pos):
            period_start = str(pd.Timestamp(date_values[valid_date_pos].min()))
            period_end = str(pd.Timestamp(date_values[valid_date_pos].max()))
        if len(valid_date_pos) >= MIN_RECENT:
            ordered_pos = valid_date_pos[np.argsort(date_values[valid_date_pos])]
            n_recent = max(MIN_RECENT, round(RECENT_FRACTION * len(ordered_pos)))
            recent_mask = date_values >= date_values[ordered_pos[-n_recent]]

            split = max(20, round(0.70 * len(ordered_pos)))
            if split < len(ordered_pos):
                cutoff = date_values[ordered_pos[split]]
                early = date_values < cutoff
                late = date_values >= cutoff
                if early.sum() >= 20 and late.any():
                    q_early = _q(abs_res[early])
                    recent_validation = abs_res[late]
                    backtest_coverage = float(np.mean(recent_validation <= q_early))
                    backtest_n = int(len(recent_validation))

    q_global_all = _q(abs_res)
    q_global_recent = _q(abs_res[recent_mask]) if recent_mask.any() else q_global_all
    q_global = max(q_global_all, q_global_recent)

    fundo_m = fundo.reset_index(drop=True).astype(str).to_numpy()[mask]
    q_by_fundo: dict[str, float] = {}
    for f in np.unique(fundo_m):
        group_mask = fundo_m == f
        res_f = abs_res[group_mask]
        if len(res_f) >= MIN_GROUP:
            q_fundo = _q(res_f)
            recent_group = group_mask & recent_mask
            if recent_group.sum() >= max(30, MIN_GROUP // 2):
                q_fundo = max(q_fundo, _q(abs_res[recent_group]))
            q_by_fundo[str(f)] = q_fundo

    ff_keys = (
        fundo.reset_index(drop=True).astype(str) + "__" + formato.reset_index(drop=True).astype(str)
    )
    counts = ff_keys.value_counts()
    known_ff = sorted(counts[counts >= MIN_FF_KNOWN].index.tolist())

    return {
        "alpha": alpha,
        "calibration_period_start": period_start,
        "calibration_period_end": period_end,
        "q_global": q_global,
        "q_global_all": q_global_all,
        "q_global_recent": q_global_recent,
        "q_by_fundo": q_by_fundo,
        "known_ff": known_ff,
        "cold_factor": COLD_FACTOR,
        "n_calibration": int(mask.sum()),
        "n_recent": int(recent_mask.sum()),
        "backtest_coverage": backtest_coverage,
        "backtest_n": backtest_n,
        "target_coverage": 1.0 - alpha,
        "calibration_mode": (
            "temporal_nested_oof_recent_max" if recent_mask.any() else "temporal_nested_oof"
        ),
        "coverage_guarantee": (
            "empirical_temporal_backtest" if backtest_n > 0 else "not_estimated"
        ),
    }
