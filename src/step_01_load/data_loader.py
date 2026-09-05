"""Carga del dataset de entrenamiento desde Excel.

Devuelve un DataFrame con las columnas RAW (incluyendo la columna de fecha).
La derivacion de features ciclicas y el one-hot ocurren mas adelante, en el
preprocesador, para que `fit` solo vea train fold y no haya fugas.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import (
    ADAPT_RARE_MIN_COUNT,
    CATEGORICAL_FEATURES,
    DATE_COLUMN,
    DEFAULT_VARIETIES,
    LEAKAGE_COLUMNS,
    NUMERIC_FEATURES,
    RARE_GROUP_COLS,
    RARE_MIN_COUNT,
    RARE_MIN_COUNT_FLOOR,
    RARE_MIN_COUNT_FRAC,
    RAW_FEATURE_COLUMNS,
    STRICT_DATA_VALIDATION,
    TARGET,
    TRAINING_FILE,
    USELESS_COLUMNS,
)
from src.step_01_load.validation import validate_dataset

logger = logging.getLogger(__name__)


def list_varieties(path: str | Path | None = None) -> list[str]:
    """Devuelve los nombres de hoja (variedades) presentes en el Excel."""
    file_path = Path(path) if path else TRAINING_FILE
    if not file_path.exists():
        raise FileNotFoundError(f"No existe el archivo de datos: {file_path}")
    return pd.ExcelFile(file_path).sheet_names


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Quita espacios en blanco a los nombres de columna (defensivo)."""
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    if df.columns.duplicated().any():
        raise ValueError("Columnas duplicadas después de normalizar los nombres")
    return df


def _resolve_default_sheet() -> str:
    """Toma la PRIMERA variedad de DEFAULT_VARIETIES como fallback.

    DEFAULT_VARIETIES puede ser CSV ("POP,JUPITER") o "all" para uso CLI.
    Como sheet de Excel no acepta esos formatos, el fallback se queda con
    el primer nombre concreto. En produccion casi nunca aplica: los
    callers (single_run, variety_runner) pasan sheet=variety explicito.
    """
    raw = (DEFAULT_VARIETIES or "").strip()
    if not raw or raw.lower() == "all":
        return raw
    return raw.split(",", 1)[0].strip()


def _filter_valid_target_rows(df: pd.DataFrame, sheet_name: str) -> pd.DataFrame:
    """Descarta targets ausentes, no numéricos o imposibles conservando alineación."""
    n_before = len(df)
    df = df.dropna(subset=[TARGET]).reset_index(drop=True)
    n_dropped_target = n_before - len(df)
    if n_dropped_target:
        logger.warning(f"{n_dropped_target} filas descartadas por target NaN ({sheet_name})")

    target_num = pd.to_numeric(df[TARGET], errors="coerce")
    invalid_numeric = ~np.isfinite(target_num)
    if invalid_numeric.any():
        logger.warning(
            f"{int(invalid_numeric.sum())} fila(s) con target no numérico o no finito descartadas "
            f"({sheet_name})"
        )
        df = df.loc[~invalid_numeric].copy()
        target_num = target_num.loc[~invalid_numeric]
        df[TARGET] = target_num.to_numpy(dtype=float)

    impossible = target_num <= 0
    if impossible.any():
        ejemplos = target_num[impossible].round(3).tolist()[:5]
        logger.warning(
            f"{int(impossible.sum())} fila(s) con target <= 0 descartadas ({sheet_name}) "
            f"- KG/JR_H imposible <= 0; ejemplos={ejemplos}"
        )
        df = df.loc[~impossible].reset_index(drop=True)
    return df


def _drop_structural_duplicates(df: pd.DataFrame, sheet_name: str) -> pd.DataFrame:
    n_before = len(df)
    result = df.drop_duplicates(keep="first").reset_index(drop=True)
    n_dropped = n_before - len(result)
    if n_dropped:
        logger.warning(f"{n_dropped} duplicados estructurales descartados ({sheet_name})")
    return result


def _normalize_and_filter_dates(df: pd.DataFrame, sheet_name: str) -> pd.DataFrame:
    if DATE_COLUMN not in df.columns:
        return df

    parsed_dates = pd.to_datetime(df[DATE_COLUMN], errors="coerce")
    invalid_dates = parsed_dates.isna()
    if invalid_dates.any():
        logger.warning(
            f"{int(invalid_dates.sum())} fila(s) sin fecha válida descartadas ({sheet_name})"
        )
        df = df.loc[~invalid_dates].copy()
        parsed_dates = parsed_dates.loc[~invalid_dates]
    df[DATE_COLUMN] = parsed_dates.to_numpy()
    return df.sort_values(DATE_COLUMN, kind="mergesort", na_position="last").reset_index(drop=True)


def _load_sheet_aligned(
    path: str | Path | None,
    sheet: str | None,
) -> tuple[pd.DataFrame, Path, str]:
    """Lee Excel + normaliza columnas + dropna(TARGET) + reset_index.

    Devuelve (df, file_path, sheet_name) con la misma alineacion fila a
    fila que `load_data` y `load_business_columns`. Centralizar este paso
    aqui evita que cualquier consumidor cambie el filtro en uno y olvide
    el otro -> KG/JR quedaria desalineado con (X, y) silenciosamente.

    `sheet` siempre lo pasan los callers reales (single_run, variety_runner)
    con la variedad concreta. El fallback solo aplica en uso interactivo.
    """
    file_path = Path(path) if path else TRAINING_FILE
    sheet_name = sheet or _resolve_default_sheet()

    if not file_path.exists():
        raise FileNotFoundError(f"No existe el archivo de datos: {file_path}")

    df = pd.read_excel(file_path, sheet_name=sheet_name)
    df = _normalize_columns(df)
    if TARGET not in df.columns:
        raise ValueError(
            f"Columna target '{TARGET}' faltante en {file_path.name}/{sheet_name}. "
            f"Disponibles: {list(df.columns)}"
        )
    df = _filter_valid_target_rows(df, sheet_name)
    df = _drop_structural_duplicates(df, sheet_name)
    df = _normalize_and_filter_dates(df, sheet_name)
    return df, file_path, sheet_name


def _resolve_rare_min_count(df_size: int, configured: int | None) -> int:
    if configured is not None:
        return configured
    if not ADAPT_RARE_MIN_COUNT:
        return RARE_MIN_COUNT
    return min(
        RARE_MIN_COUNT,
        max(RARE_MIN_COUNT_FLOOR, round(RARE_MIN_COUNT_FRAC * df_size)),
    )


def _collapse_rare_categories(df: pd.DataFrame, min_count: int) -> None:
    """Agrupa niveles infrecuentes in-place sobre el frame privado del loader."""
    for col in RARE_GROUP_COLS:
        if col not in df.columns:
            continue
        counts = df[col].value_counts()
        rare = counts[counts < min_count].index.tolist()
        if not rare:
            continue
        df[col] = df[col].where(~df[col].isin(rare), other="OTROS")
        logger.info(
            f"Agrupados en 'OTROS' por n<{min_count} en {col}: "
            f"{rare} (filas afectadas={int(df[col].eq('OTROS').sum())})"
        )


def load_data(
    path: str | Path | None = None,
    sheet: str | None = None,
    rare_min_count: int | None = None,
    collapse_rare_categories: bool = True,
) -> tuple[pd.DataFrame, pd.Series]:
    """Carga el dataset y devuelve (X_raw, y).

    - Lee Excel y normaliza nombres de columna.
    - Valida presencia de target + features.
    - Elimina filas con target NaN (no se pueden usar para entrenar).
    - Castea categoricas a string y numericas a float.
    - Mantiene la columna de fecha como datetime para derivadas posteriores.
    - Loggea explicitamente las columnas excluidas por leakage o nula info.

    `rare_min_count` (P0.2, VarietyConfig): umbral por VARIEDAD para
    colapsar categorias raras en 'OTROS'. None = config.RARE_MIN_COUNT.
    OJO: el training y la recarga para reportes (variety_runner) deben
    usar el MISMO valor o las categorias no calzan con el pipeline.
    """
    df, file_path, sheet_name = _load_sheet_aligned(path, sheet)

    logger.info(f"Leyendo {file_path.name} | hoja={sheet_name}")

    needed = [TARGET, *RAW_FEATURE_COLUMNS]
    missing = [c for c in needed if c not in df.columns]
    if missing:
        raise ValueError(
            f"Columnas faltantes en {file_path.name}/{sheet_name}: {missing}. "
            f"Disponibles: {list(df.columns)}"
        )

    leakage_present = [c for c in LEAKAGE_COLUMNS if c in df.columns]
    if leakage_present:
        logger.info(f"Descartadas por LEAKAGE (no van al modelo): {leakage_present}")

    useless_present = [c for c in USELESS_COLUMNS if c in df.columns]
    if useless_present:
        logger.info(
            f"Descartadas como raw {useless_present} "
            f"(MES se reinyecta como ciclicas desde FECHA en FeatureGenerator)"
        )

    # Se valida el frame completo antes de descartar KG/JR y H-EF: esas
    # columnas no entran al modelo, pero prueban el contrato algebraico del
    # target y evitan entrenar sobre una etiqueta mal construida.
    validate_dataset(df, strict=STRICT_DATA_VALIDATION)

    df = df.loc[:, needed].copy()

    for col in CATEGORICAL_FEATURES:
        df[col] = df[col].astype(str).str.strip()

    if collapse_rare_categories:
        _collapse_rare_categories(df, _resolve_rare_min_count(len(df), rare_min_count))

    for col in NUMERIC_FEATURES:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df[DATE_COLUMN] = pd.to_datetime(df[DATE_COLUMN], errors="coerce")

    n_no_date = df[DATE_COLUMN].isna().sum()
    if n_no_date:
        logger.warning(f"{n_no_date} filas sin fecha valida (se imputaran al transformar)")

    X = df.drop(columns=[TARGET])
    y = df[TARGET].astype(float)

    logger.info(
        f"Dataset cargado | filas={len(df)} | features_raw={X.shape[1]} | "
        f"target='{TARGET}' (mean={y.mean():.3f}, std={y.std():.3f}, "
        f"p95={y.quantile(0.95):.3f})"
    )
    logger.info(f"X (features raw) = {list(X.columns)}")
    logger.info(
        f"y (target) = '{TARGET}' | lags FF/F/FMT y ciclicas de FECHA se "
        f"computan dentro del Pipeline (LagFeatureTransformer + FeatureGenerator)"
    )
    return X, y


def load_business_columns(
    path: str | Path | None = None,
    sheet: str | None = None,
) -> pd.DataFrame:
    """Carga las columnas KG/JR y H-EF alineadas por indice con load_data().

    Comparte el helper `_load_sheet_aligned` con `load_data` para garantizar
    alineacion 1:1 fila-a-fila con el (X, y) que devuelve load_data: si el
    filtro de target cambia en un sitio cambia en ambos.

    Devuelve un DataFrame con columnas ['KG/JR', 'H-EF']; las columnas que no
    existan en el Excel salen como NaN (defensivo: el caller debe chequear).

    Why: KG/JR y H-EF son LEAKAGE para entrenar (config.LEAKAGE_COLUMNS), pero
    necesarias para validar el modelo en la unidad de negocio:
        KG/JR_estimado = pred(KG/JR_H) * H-EF       (mide step_06)
    """
    df, _, _ = _load_sheet_aligned(path, sheet)

    out = pd.DataFrame(index=df.index)
    for col in LEAKAGE_COLUMNS:
        out[col] = pd.to_numeric(df[col], errors="coerce") if col in df.columns else float("nan")
    return out
