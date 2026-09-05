"""Validacion de schema y rangos del dataset crudo.

Se ejecuta DESPUES del parseo Excel pero ANTES de que el DataFrame entre al
Pipeline. Detecta problemas estructurales que romperian el modelo o
producirian metricas absurdas:

  - tipos incorrectos (categoricas que vinieron como float, fechas mal parseadas)
  - rangos imposibles (KG/JR_H <= 0, H-EF fuera de [0, 24])
  - duplicados estructurales (mismo FUNDO+FORMATO+FECHA -> dos cosechas
    contradictorias para el mismo dia)
  - columnas con varianza cero (todas las filas con el mismo valor; no
    aporta nada al modelo)

Los problemas críticos del target/features y la identidad algebraica pueden
abortar en modo estricto. Rangos de columnas solo-business y varianza cero
siguen siendo informativos: no alteran el fit del modelo.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from src.config import (
    CATEGORICAL_FEATURES,
    DATE_COLUMN,
    NUMERIC_FEATURES,
    TARGET,
    TARGET_IDENTITY_ABS_TOL,
    TARGET_IDENTITY_REL_TOL,
)

logger = logging.getLogger(__name__)


_NUMERIC_RANGES: dict = {
    TARGET: (0.0, None),
    "KG/HA": (0.0, None),
    "%INDUS": (0.0, 100.0),
    "DPC": (0.0, None),
    "P/BAYA": (0.0, None),
    "HA": (0.0, None),
    "DIA_COSECHA": (1, 366),
    "H-EF": (0.0, 24.0),
    "KG/JR": (0.0, None),
}


def _check_dtypes(df: pd.DataFrame) -> list[str]:
    """Devuelve lista de problemas de tipo detectados."""
    issues: list[str] = []
    for col in NUMERIC_FEATURES + [TARGET, "KG/JR", "H-EF"]:
        if col in df.columns and not pd.api.types.is_numeric_dtype(df[col]):
            converted = pd.to_numeric(df[col], errors="coerce")
            n_non_numeric = (df[col].notna() & converted.isna()).sum()
            if n_non_numeric > 0:
                issues.append(
                    f"'{col}' tiene {n_non_numeric} valor(es) no numerico(s) "
                    f"que se convertiran a NaN"
                )
    if DATE_COLUMN in df.columns and not pd.api.types.is_datetime64_any_dtype(df[DATE_COLUMN]):
        try:
            pd.to_datetime(df[DATE_COLUMN], errors="raise")
        except Exception as exc:
            issues.append(f"'{DATE_COLUMN}' no parsea como fecha: {exc}")
    return issues


def _check_numeric_ranges(df: pd.DataFrame) -> list[str]:
    """Reporta filas con valores fuera del rango sano por columna."""
    issues: list[str] = []
    for col, (lo, hi) in _NUMERIC_RANGES.items():
        if col not in df.columns:
            continue
        s = pd.to_numeric(df[col], errors="coerce")
        n_infinite = int(np.isinf(s).sum())
        if n_infinite:
            issues.append(f"'{col}': {n_infinite} fila(s) con valor infinito")
        bad_lo = (s < lo).sum() if lo is not None else 0
        bad_hi = (s > hi).sum() if hi is not None else 0
        if bad_lo > 0:
            issues.append(f"'{col}': {int(bad_lo)} fila(s) con valor < {lo}")
        if bad_hi > 0:
            issues.append(f"'{col}': {int(bad_hi)} fila(s) con valor > {hi}")
    return issues


def _check_full_row_duplicates(df: pd.DataFrame) -> list[str]:
    """Detecta filas COMPLETAMENTE duplicadas (todas las columnas iguales).

    NO chequeamos por (FUNDO+FORMATO+FECHA) porque en datos agricolas varias
    cosechas el mismo dia para el mismo (fundo, formato) son legitimas
    (distintas cuadrillas, turnos, lotes). Solo flaggeamos filas exactamente
    duplicadas que probablemente vinieron de un export duplicado del Excel.
    """
    n_dup = df.duplicated(keep="first").sum()
    if n_dup > 0:
        return [f"{int(n_dup)} fila(s) exactamente duplicadas (todas las cols iguales)"]
    return []


def _check_zero_variance(df: pd.DataFrame) -> list[str]:
    """Columnas con varianza 0 (todos los valores iguales). No aportan al modelo."""
    issues: list[str] = []
    for col in NUMERIC_FEATURES:
        if col not in df.columns:
            continue
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        if len(s) > 0 and s.nunique() == 1:
            issues.append(f"'{col}' tiene varianza 0 (todos los valores = {s.iloc[0]})")
    for col in CATEGORICAL_FEATURES:
        if col not in df.columns:
            continue
        s = df[col].dropna()
        if len(s) > 0 and s.nunique() == 1:
            issues.append(f"'{col}' tiene un unico nivel ({s.iloc[0]!r})")
    return issues


def _check_target_identity(df: pd.DataFrame) -> list[str]:
    """Valida KG/JR_H ~= KG/JR / H-EF cuando las tres columnas existen."""
    required = {TARGET, "KG/JR", "H-EF"}
    if not required.issubset(df.columns):
        return []
    target = pd.to_numeric(df[TARGET], errors="coerce").to_numpy(dtype=float)
    kg_jr = pd.to_numeric(df["KG/JR"], errors="coerce").to_numpy(dtype=float)
    h_ef = pd.to_numeric(df["H-EF"], errors="coerce").to_numpy(dtype=float)
    valid = np.isfinite(target) & np.isfinite(kg_jr) & np.isfinite(h_ef) & (h_ef > 0)
    if not valid.any():
        return ["identidad del target no verificable: no hay filas KG/JR y H-EF válidas"]
    expected = kg_jr[valid] / h_ef[valid]
    close = np.isclose(
        target[valid],
        expected,
        atol=TARGET_IDENTITY_ABS_TOL,
        rtol=TARGET_IDENTITY_REL_TOL,
    )
    n_bad = int((~close).sum())
    if not n_bad:
        return []
    max_abs = float(np.max(np.abs(target[valid][~close] - expected[~close])))
    return [
        f"identidad '{TARGET} = KG/JR / H-EF' incumplida en {n_bad} fila(s) "
        f"(máximo error absoluto={max_abs:.6g})"
    ]


def validate_dataset(df: pd.DataFrame, *, strict: bool = False) -> list[str]:
    """Corre todos los chequeos de schema. Devuelve lista de issues encontrados.

    Con ``strict=True`` aborta ante issues críticos. Las señales de varianza
    cero se reportan, pero no bloquean variedades legítimamente homogéneas.
    """
    dtype_issues = _check_dtypes(df)
    range_issues = _check_numeric_ranges(df)
    business_prefixes = ("'KG/JR'", "'H-EF'")
    critical: list[str] = [
        issue for issue in dtype_issues + range_issues if not issue.startswith(business_prefixes)
    ]
    critical.extend(_check_target_identity(df))
    informational = (
        [issue for issue in dtype_issues + range_issues if issue.startswith(business_prefixes)]
        + _check_full_row_duplicates(df)
        + _check_zero_variance(df)
    )
    issues = critical + informational

    for issue in issues:
        logger.warning(f"[schema] {issue}")

    if strict and critical:
        raise ValueError("Dataset inválido: " + "; ".join(critical))

    return issues
