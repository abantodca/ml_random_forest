"""Diagnóstico descriptivo OOF por período/fundo/formato, sin calibrar con el test."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import DATE_COLUMN, GROUP_DIAGNOSTICS_MIN_ROWS


def grouped_oof_report(X, y_true, y_pred, *, min_rows=GROUP_DIAGNOSTICS_MIN_ROWS):
    """Años calendario explícitos: no inferir límites de campaña desconocidos.

    Los grupos pequeños se muestran con low_support, nunca sugieren correcciones.
    Este reporte no participa en la selección de parámetros ni altera predicciones.
    """
    if min_rows < 1:
        raise ValueError("min_rows debe ser >= 1")
    truth, prediction = np.asarray(y_true, dtype=float), np.asarray(y_pred, dtype=float)
    if truth.ndim != 1 or prediction.shape != truth.shape or len(X) != len(truth):
        raise ValueError("OOF y filas deben estar alineados")
    frame = pd.DataFrame({"truth": truth, "prediction": prediction})
    frame["year"] = pd.to_datetime(X[DATE_COLUMN], errors="raise").dt.year.to_numpy()
    if frame.year.isna().any():
        raise ValueError("Diagnóstico temporal requiere fechas válidas")
    for col in ("FUNDO", "FORMATO"):
        if col in X:
            frame[col] = X[col].astype("string").fillna("<missing>").to_numpy()
    valid = np.isfinite(truth) & np.isfinite(prediction)
    frame = frame.loc[valid].copy()
    frame["error"] = frame.prediction - frame.truth
    breakdowns = [
        ["year"],
        ["FUNDO"],
        ["FUNDO", "year"],
        ["FUNDO", "FORMATO"],
        ["FUNDO", "FORMATO", "year"],
    ]
    rows = []
    for keys in breakdowns:
        if any(key not in frame for key in keys):
            continue
        for values, group in frame.groupby(keys, observed=True, dropna=False):
            if not isinstance(values, tuple):
                values = (values,)
            identity = {
                key: int(value) if key == "year" else str(value)
                for key, value in zip(keys, values, strict=True)
            }
            rows.append(
                {
                    "group": identity,
                    "n": len(group),
                    "low_support": len(group) < min_rows,
                    "mae": float(group.error.abs().mean()),
                    "bias": float(group.error.mean()),
                    "rmse": float(np.sqrt(np.mean(group.error**2))),
                }
            )
    flips = []
    full = [r for r in rows if len(r["group"]) == 3 and not r["low_support"]]
    for fundo, formato in sorted({(r["group"]["FUNDO"], r["group"]["FORMATO"]) for r in full}):
        periods = sorted(
            (r for r in full if r["group"]["FUNDO"] == fundo and r["group"]["FORMATO"] == formato),
            key=lambda r: r["group"]["year"],
        )
        for before, after in zip(periods, periods[1:], strict=False):
            if before["bias"] * after["bias"] < 0:
                flips.append(
                    {
                        "FUNDO": fundo,
                        "FORMATO": formato,
                        "from_year": before["group"]["year"],
                        "to_year": after["group"]["year"],
                        "bias_before": before["bias"],
                        "bias_after": after["bias"],
                    }
                )
    return {
        "unit": "KG/JR_H",
        "period": "calendar_year",
        "min_rows": min_rows,
        "n_total": len(X),
        "n_oof": int(valid.sum()),
        "n_unscored": int((~valid).sum()),
        "groups": rows,
        "bias_sign_changes": flips,
        "interpretation": "Descriptivo; cambios de signo no prueban significancia ni autorizan calibración",
    }
