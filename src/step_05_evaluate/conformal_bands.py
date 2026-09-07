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
    _evaluate: bool = True,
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

    metadata: dict[str, object] = {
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

    if _evaluate:
        metadata.update(_cascade_backtest(yt, yp, fundo, formato, dates, alpha))
    return metadata


def conformal_halfwidths(metadata: dict, frame: pd.DataFrame, n: int) -> np.ndarray:
    """Misma cascada para el backtest y el serving; no consulta etiquetas."""
    if len(frame) != n:
        raise ValueError("Grupos y predicciones deben estar alineados")
    fundos = frame["FUNDO"].astype(str) if "FUNDO" in frame else pd.Series([""] * n)
    formatos = frame["FORMATO"].astype(str) if "FORMATO" in frame else pd.Series([""] * n)
    known = set(metadata.get("known_ff", []))
    values = []
    for fundo, formato in zip(fundos, formatos, strict=True):
        q = metadata.get("q_by_fundo", {}).get(fundo, metadata["q_global"])
        if known and f"{fundo}__{formato}" not in known:
            q *= metadata.get("cold_factor", 2.)
        values.append(q)
    return np.asarray(values, dtype=float)


def _cascade_backtest(yt, yp, fundo, formato, dates, alpha):
    """Calibra en años anteriores y evalúa la cascada completa en el siguiente."""
    result = {"coverage_status": "insufficient_history", "coverage_by_group": [],
              "backtest_n": 0, "backtest_coverage": None,
              "coverage_guarantee": "not_estimated"}
    if dates is None:
        return result
    dates = pd.to_datetime(dates.reset_index(drop=True), errors="coerce")
    years = dates.dt.year.to_numpy()
    valid = np.isfinite(yt) & np.isfinite(yp) & dates.notna().to_numpy()
    frame = pd.DataFrame({"FUNDO": np.asarray(fundo), "FORMATO": np.asarray(formato)})
    coverage, group_rows = [], []
    for year in sorted(np.unique(years[valid])):
        train, test = valid & (years < year), valid & (years == year)
        if train.sum() < 100 or test.sum() < 30:
            continue
        previous = build_conformal_metadata(
            yt[train], yp[train], frame.loc[train, "FUNDO"], frame.loc[train, "FORMATO"],
            dates.loc[train], alpha, temporal_nested=True, _evaluate=False,
        )
        widths = conformal_halfwidths(previous, frame.loc[test], int(test.sum()))
        covered = np.abs(yt[test] - yp[test]) <= widths
        coverage.extend(covered.tolist())
        evaluated = frame.loc[test].reset_index(drop=True)
        evaluated["covered"], evaluated["width"] = covered, 2 * widths
        for (f, fmt), group in evaluated.groupby(["FUNDO", "FORMATO"], dropna=False):
            group_rows.append({"year": int(year), "FUNDO": str(f), "FORMATO": str(fmt),
                               "n": len(group), "low_support": len(group) < 30,
                               "coverage": float(group.covered.mean()),
                               "mean_width": float(group.width.mean())})
    if coverage:
        overall = float(np.mean(coverage))
        passed = overall >= 1 - alpha and all(
            g["coverage"] >= 1 - alpha for g in group_rows if not g["low_support"])
        result.update(coverage_status="passed" if passed else "below_target",
                      backtest_n=len(coverage), backtest_coverage=overall,
                      coverage_by_group=group_rows, coverage_guarantee="empirical_temporal_backtest")
    return result
