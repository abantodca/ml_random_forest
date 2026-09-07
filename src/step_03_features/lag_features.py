"""Features lag/agregadas por FUNDO+FORMATO, FUNDO y FORMATO usando historial.

Calcula medianas rolling de KG/JR_H y KG/HA por (FUNDO, FORMATO) y
tambien por FUNDO solo y FORMATO solo (mayor densidad para grupos
chicos), en ventanas de N OBSERVACIONES anteriores ordenadas por
FECHA. `shift(1)` excluye la fila actual.

Tambien agrega ratios "este dia vs su lag":
    KG_HA_ratio_30 = KG/HA actual / KG_HA_lag_FF_30

que capturan "la fila esta produciendo mejor/peor que su historico".

API
---
La forma canonica de usar este modulo es a traves de
`LagFeatureTransformer` (sklearn-compat) como PRIMER paso del Pipeline
de preprocesamiento. Asi:

    Pipeline([
        ("lag_features", LagFeatureTransformer()),
        ("missing_flags", MissingFlagger()),
        ...
    ])

El transformer:
  - En `fit(X, y)` memoriza el historial necesario (FUNDO, FORMATO,
    FECHA, KG/HA, target). Ese historial viaja serializado dentro del
    pipeline cuando MLflow guarda el modelo.
  - En `fit_transform(X, y)` ademas devuelve X con los 35 lag features
    calculados sobre el train fold (sin leakage cross-fold).
  - En `transform(X_new)` calcula lags para filas nuevas usando solo el
    historial memorizado. Permite que el backend serve solo necesite
    enviar las 9 columnas raw.

La funcion publica `add_lag_features(df)` se mantiene para compatibilidad
y como helper interno del transformer.

Mejora vs implementacion anterior (en data_loader, pre-CV)
----------------------------------------------------------
Antes los lags se calculaban sobre TODO el dataset antes del CV split, lo
que mezclaba info de test folds con train folds (leakage moderado). Con
el transformer adentro del pipeline, cada fold solo ve su propio train
para construir el historial.

Cold start
----------
Filas sin >=3 observaciones previas en su grupo reciben sentinel
`COLD_START_FILL_VALUE` (-1). Los modelos de arbol manejan -1 como una
hoja distinta sin necesidad de preprocessamiento adicional. Las flags
LAG_FF_COLD/LAG_FF_SEASONAL_COLD existian aqui pero se eliminaron tras
permutation_importance (mayo 2026): el sentinel -1 ya comunica el
cold-start a los arboles, la flag binaria era redundante.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

from src.config import (
    DATE_COLUMN,
    ENABLE_FEATURE_LAGS,
    ENABLE_SEASONAL_2Y,
    ENABLE_SIMPLE_LAGS,
    ENABLE_TARGET_VOLATILITY,
    EXANTE_MODE,
    LAG_LOG_DERIVED,
    TARGET,
)
from src.step_03_features._helpers import safe_ratio

logger = logging.getLogger(__name__)

WINDOWS: tuple[int, ...] = (7, 14, 30, 90)
MIN_PERIODS = 3
COLD_START_FILL_VALUE = -1.0
SLOPE_COLD_FILL_VALUE = -99999.0
KG_HA_COL = "KG/HA"

STD_WINDOW: int = 30
SLOPE_WINDOW: int = 30

SEASONAL_PERIOD_DAYS: int = 365
SEASONAL_TOLERANCE_DAYS: int = 15

GROUP_DEFS: list[tuple[str, list[str]]] = [
    ("FF", ["FUNDO", "FORMATO"]),
    ("F", ["FUNDO"]),
    ("FMT", ["FORMATO"]),
]


def _rolling_lag(
    df_sorted: pd.DataFrame, value_col: str, group_cols: list[str], window: int
) -> pd.Series:
    """Mediana rolling EXCLUYENDO la fila actual (shift(1) + rolling)."""
    return df_sorted.groupby(group_cols, sort=False)[value_col].transform(
        lambda s: s.shift(1).rolling(window, min_periods=MIN_PERIODS).median()
    )


def _daily_series(df_sorted: pd.DataFrame, value_col: str, group_cols: list[str]) -> pd.DataFrame:
    """Serie DIARIA por grupo: 1 punto (mediana) por (grupo, dia).

    Base del modo ex-ante: el shift(1) posicional de `_rolling_lag` incluye
    filas hermanas del MISMO dia (mismo grupo y FECHA) — en nowcasting es
    valido (la cosecha del dia es conocida), en forecast ex-ante es leakage
    del propio evento. Colapsar a un punto por dia garantiza que el shift
    excluya TODO el dia actual.
    """
    return (
        df_sorted.groupby(group_cols + [DATE_COLUMN], sort=False)[value_col]
        .median()
        .reset_index()
        .sort_values(group_cols + [DATE_COLUMN])
    )


def _rolling_lag_exante(
    df_sorted: pd.DataFrame, value_col: str, group_cols: list[str], window: int
) -> pd.Series:
    """Mediana rolling sobre DIAS previos (excluye todo el dia actual).

    La ventana pasa a contar dias-con-observacion en vez de filas; misma
    semantica de MIN_PERIODS. Devuelve Series alineada con df_sorted.index.
    """
    daily = _daily_series(df_sorted, value_col, group_cols)
    daily["__lag"] = daily.groupby(group_cols, sort=False)[value_col].transform(
        lambda s: s.shift(1).rolling(window, min_periods=MIN_PERIODS).median()
    )
    merged = df_sorted[group_cols + [DATE_COLUMN]].merge(
        daily.drop(columns=[value_col]), on=group_cols + [DATE_COLUMN], how="left"
    )
    return pd.Series(merged["__lag"].to_numpy(), index=df_sorted.index)


def _seasonal_lag_for_group(
    dates_d: np.ndarray,
    values: np.ndarray,
    period_days: int = SEASONAL_PERIOD_DAYS,
) -> np.ndarray:
    """Mediana estacional para UN grupo (FUNDO+FORMATO).

    Para cada fila i, mediana de `values` en filas cuya fecha cae en
    [date_i - (period+15)d, date_i - (period-15)d]. Asume `dates_d` ordenado
    ascendente. Devuelve NaN cuando hay <MIN_PERIODS observaciones en la
    ventana (típicamente filas del primer año del dataset).
    `period_days` permite el lag bienal (730) ademas del anual (365).
    """
    n = len(dates_d)
    out = np.full(n, np.nan, dtype=float)
    delta_lo = np.timedelta64(period_days + SEASONAL_TOLERANCE_DAYS, "D")
    delta_hi = np.timedelta64(period_days - SEASONAL_TOLERANCE_DAYS, "D")
    target_lo = dates_d - delta_lo
    target_hi = dates_d - delta_hi
    for i in range(n):
        lo_idx = np.searchsorted(dates_d, target_lo[i], side="left")
        hi_idx = np.searchsorted(dates_d, target_hi[i], side="right")
        if hi_idx - lo_idx >= MIN_PERIODS:
            out[i] = np.median(values[lo_idx:hi_idx])
    return out


def _compute_rolling_lags(df_work: pd.DataFrame, exante: bool = False) -> list[str]:
    """Lags rolling por grupo (FF, F, FMT) x valor (KG_JR_H, KG_HA) x ventana.

    Para cada (alias, group_cols) en GROUP_DEFS y cada ventana en WINDOWS,
    calcula la mediana rolling EXCLUYENDO la fila actual (shift(1) +
    rolling). Resultado: ~24 columnas (3 grupos x 2 valores x 4 ventanas).

    `exante`: usa la variante same-day-safe (`_rolling_lag_exante`) que
    excluye TODO el dia actual, no solo la fila (ver EXANTE_MODE en config).
    """
    lag_fn = _rolling_lag_exante if exante else _rolling_lag
    new_cols: list[str] = []
    for alias, group_cols in GROUP_DEFS:
        df_sorted = df_work.sort_values(group_cols + [DATE_COLUMN])
        for value_col, vname in [(TARGET, "KG_JR_H"), (KG_HA_COL, "KG_HA")]:
            for w in WINDOWS:
                name = f"{vname}_lag_{alias}_{w}"
                df_work.loc[df_sorted.index, name] = lag_fn(df_sorted, value_col, group_cols, w)
                new_cols.append(name)
    return new_cols


def _compute_volatility_and_momentum_lags(df_work: pd.DataFrame, exante: bool = False) -> list[str]:
    """Volatilidad + momentum + cadencia por FUNDO+FORMATO (no usa target).

    Anade 3 features con senal unica verificada (corr <0.85 con cualquier
    rolling lag existente):

    - KG_HA_std_FF_30: desviacion estandar rolling con shift(1). Senal de
      volatilidad del grupo. Aporta capacidad de modular prediccion segun
      cuan estable es el FF y alimenta predict_with_std.
    - KG_HA_slope_FF_30: pendiente de regresion lineal KG/HA vs t en
      ultimas 30 obs (shift(1)). Captura momentum (alza/caida) que la
      mediana rolling no ve. Calculado sobre indices 0..n-1 de cada
      ventana, normalizado para que la unidad sea kg/HA por observacion.
    - days_since_last_FF: gap en dias hasta la observacion previa en el
      mismo FF. Cadencia agronomica: gap largo -> fruta mas madura.

    Operan solo sobre KG/HA y FECHA (no target) -> CV-safe sin logica
    adicional. KG/HA y FECHA estan disponibles en filas nuevas.
    """
    new_cols: list[str] = []
    df_sorted = df_work.sort_values(["FUNDO", "FORMATO", DATE_COLUMN])
    grouped_kgha = df_sorted.groupby(["FUNDO", "FORMATO"], sort=False)[KG_HA_COL]

    def _rolling_slope(s: pd.Series) -> pd.Series:
        s_shift = s.shift(1)
        return s_shift.rolling(SLOPE_WINDOW, min_periods=MIN_PERIODS).apply(
            _slope_of_window, raw=True
        )

    std_name = f"KG_HA_std_FF_{STD_WINDOW}"
    slope_name = f"KG_HA_slope_FF_{SLOPE_WINDOW}"

    if exante:
        daily = _daily_series(df_sorted, KG_HA_COL, ["FUNDO", "FORMATO"])
        g_daily = daily.groupby(["FUNDO", "FORMATO"], sort=False)[KG_HA_COL]
        daily["__std"] = g_daily.transform(
            lambda s: s.shift(1).rolling(STD_WINDOW, min_periods=MIN_PERIODS).std()
        )
        daily["__slope"] = g_daily.transform(_rolling_slope)
        merged = df_sorted[["FUNDO", "FORMATO", DATE_COLUMN]].merge(
            daily.drop(columns=[KG_HA_COL]),
            on=["FUNDO", "FORMATO", DATE_COLUMN],
            how="left",
        )
        df_work.loc[df_sorted.index, std_name] = merged["__std"].to_numpy()
        df_work.loc[df_sorted.index, slope_name] = merged["__slope"].to_numpy()
    else:
        df_work.loc[df_sorted.index, std_name] = grouped_kgha.transform(
            lambda s: s.shift(1).rolling(STD_WINDOW, min_periods=MIN_PERIODS).std()
        )
        df_work.loc[df_sorted.index, slope_name] = grouped_kgha.transform(_rolling_slope)

    new_cols.append(std_name)
    new_cols.append(slope_name)

    days_name = "days_since_last_FF"
    fechas_sorted = pd.to_datetime(df_sorted[DATE_COLUMN])
    diffs = (
        fechas_sorted.groupby([df_sorted["FUNDO"], df_sorted["FORMATO"]], sort=False)
        .diff()
        .dt.days.astype(float)
    )
    df_work.loc[df_sorted.index, days_name] = diffs.values
    new_cols.append(days_name)

    tenure_name = "tenure_FUNDO_days"
    fechas_full = pd.to_datetime(df_work[DATE_COLUMN])
    first_per_fundo = fechas_full.groupby(df_work["FUNDO"]).transform("min")
    df_work[tenure_name] = (fechas_full - first_per_fundo).dt.days.astype(float)
    new_cols.append(tenure_name)

    return new_cols


def _slope_of_window(arr: np.ndarray) -> float:
    """Pendiente OLS de arr[i] vs i (i=0..n-1). NaN-aware via mean centering.

    Cerrada algebraica para evitar la sobrecarga de scipy/sklearn:
        slope = sum((x - x_mean)(y - y_mean)) / sum((x - x_mean)^2)
    """
    n = len(arr)
    if n < MIN_PERIODS:
        return np.nan
    mask = ~np.isnan(arr)
    if mask.sum() < MIN_PERIODS:
        return np.nan
    y = arr[mask]
    x = np.arange(n, dtype=float)[mask]
    x_centered = x - x.mean()
    denom = (x_centered**2).sum()
    if denom <= 0.0:
        return np.nan
    return float((x_centered * (y - y.mean())).sum() / denom)


def _compute_simple_lags_and_diff(df_work: pd.DataFrame) -> list[str]:
    """Lags simples shift(1), shift(2) + diff(1) del target por (FUNDO, FORMATO).

    Complementan los rolling medians (que suavizan): PACF de POP muestra
    lag 1=0.50, lag 2=0.33 — los rolling 7d aplastan esa senal puntual.
    Diff(1) = shift(1) - shift(2): captura direccion del cambio entre las
    dos ultimas obs del FF. CV-safe por construccion (todo via shift, no
    usa valor actual del target).

    Bajos costos: 3 columnas (vs 24+ del rolling). Cold-start: NaN se
    rellena al final con sentinel -1.
    """
    new_cols: list[str] = []
    df_sorted = df_work.sort_values(["FUNDO", "FORMATO", DATE_COLUMN])
    grouped_target = df_sorted.groupby(["FUNDO", "FORMATO"], sort=False)[TARGET]

    shift_1 = grouped_target.transform(lambda s: s.shift(1))
    shift_2 = grouped_target.transform(lambda s: s.shift(2))

    for k, series in [(1, shift_1), (2, shift_2)]:
        name = f"KG_JR_H_lag_FF_simple_{k}"
        df_work.loc[df_sorted.index, name] = series
        new_cols.append(name)

    diff_name = "KG_JR_H_diff_1_FF"
    df_work.loc[df_sorted.index, diff_name] = (shift_1 - shift_2).values
    new_cols.append(diff_name)

    return new_cols


def _compute_seasonal_lags(df_work: pd.DataFrame, seasonal_2y: bool = False) -> list[str]:
    """Lag estacional (mismo periodo del ano anterior, ventana +/-15d).

    Solo para grupo FUNDO+FORMATO. Captura ciclo agronomico anual que
    el rolling 90d no ve. Devuelve 2 columnas (KG_JR_H, KG_HA).

    Con ENABLE_SEASONAL_2Y agrega ademas el lag bienal (730d +/-15d) del
    target: corr intra-FF medida 2026-06-11 = +0.32 (n=4671), senal de
    alternancia que el lag anual (+0.48) no captura. Solo target: KG_HA
    a 2 anios aporto corr mas baja (+0.24) y alta redundancia.
    """
    new_cols: list[str] = []
    df_sorted_ff = df_work.sort_values(["FUNDO", "FORMATO", DATE_COLUMN])
    dates_d_all = pd.to_datetime(df_sorted_ff[DATE_COLUMN]).values.astype("datetime64[D]")
    specs: list[tuple[str, str, int]] = [
        (TARGET, "KG_JR_H_lag_FF_seasonal", SEASONAL_PERIOD_DAYS),
        (KG_HA_COL, "KG_HA_lag_FF_seasonal", SEASONAL_PERIOD_DAYS),
    ]
    if seasonal_2y:
        specs.append((TARGET, "KG_JR_H_lag_FF_seasonal_2y", 2 * SEASONAL_PERIOD_DAYS))
    group_indices = df_sorted_ff.groupby(["FUNDO", "FORMATO"], sort=False).indices
    for value_col, name, period in specs:
        seasonal_arr = np.full(len(df_sorted_ff), np.nan, dtype=float)
        vals_all = df_sorted_ff[value_col].values.astype(float)
        for _, pos_arr in group_indices.items():
            seasonal_arr[pos_arr] = _seasonal_lag_for_group(
                dates_d_all[pos_arr], vals_all[pos_arr], period_days=period
            )
        df_work.loc[df_sorted_ff.index, name] = seasonal_arr
        new_cols.append(name)
    return new_cols


def _compute_feature_lags(df_work: pd.DataFrame) -> list[str]:
    """Medianas rolling por FF de P/BAYA y DPC (ENABLE_FEATURE_LAGS).

    Justificacion (ACF intra-FF 2026-06-11): P/BAYA lag1=+0.74, DPC
    lag1=+0.61 — son las features de mayor drift entre anios y su historia
    de grupo es senal fuerte. El lag de P/BAYA ademas funciona como
    imputacion implicita superior: la raw tiene 39.2% NaN (imputada con
    mediana), pero su mediana rolling del FF refleja el nivel del grupo.
    rolling.median() ignora NaN, asi que el 39% missing no rompe el lag.
    """
    new_cols: list[str] = []
    df_sorted = df_work.sort_values(["FUNDO", "FORMATO", DATE_COLUMN])
    for value_col, vname in [("P/BAYA", "PBAYA"), ("DPC", "DPC")]:
        if value_col not in df_work.columns:
            continue
        for w in (7, 30):
            name = f"{vname}_lag_FF_{w}"
            df_work.loc[df_sorted.index, name] = _rolling_lag(
                df_sorted, value_col, ["FUNDO", "FORMATO"], w
            )
            new_cols.append(name)
    return new_cols


def _compute_target_volatility(df_work: pd.DataFrame) -> list[str]:
    """std rolling 30 del TARGET por FF (ENABLE_TARGET_VOLATILITY).

    Complementa KG_HA_std_FF_30: mide cuan predecible es el grupo en la
    unidad que el modelo intenta predecir. CV-safe: shift(1) excluye la
    fila actual; en transform las filas nuevas tienen TARGET=NaN y el
    rolling lo ignora (solo usa historia).
    """
    df_sorted = df_work.sort_values(["FUNDO", "FORMATO", DATE_COLUMN])
    name = f"KG_JR_H_std_FF_{STD_WINDOW}"
    df_work.loc[df_sorted.index, name] = df_sorted.groupby(["FUNDO", "FORMATO"], sort=False)[
        TARGET
    ].transform(lambda s: s.shift(1).rolling(STD_WINDOW, min_periods=MIN_PERIODS).std())
    return [name]


_LOG_RATIO_COLS = [
    "KG_HA_ratio_FF_30",
    "KG_HA_ratio_FF_90",
    "KG_HA_REL_GLOBAL_30",
    "KG_HA_REL_FORMATO_30",
]
_LOG_POSITIVE_COLS = [
    "days_since_last_FF",
    f"KG_HA_std_FF_{STD_WINDOW}",
    f"KG_JR_H_std_FF_{STD_WINDOW}",
]
_SIGNED_LOG_COLS = [f"KG_HA_slope_FF_{SLOPE_WINDOW}"]


def _apply_log_derived(df_work: pd.DataFrame, cols: list[str]) -> None:
    """Comprime colas de las derivadas listadas (solo las presentes en cols).

    - ratios (>0 por construccion): log1p(x)
    - positivas (days_since, std): log1p(x)
    - slope (signo informativo): sign(x) * log1p(|x|)

    Corre ANTES del sentinel fill (-1): los NaN cold-start se preservan y
    el -1 posterior sigue siendo distinguible (log1p(x>=0) >= 0).
    """
    for c in _LOG_RATIO_COLS + _LOG_POSITIVE_COLS:
        if c in cols and c in df_work.columns:
            v = df_work[c].astype(float)
            df_work[c] = np.log1p(v.clip(lower=0.0))
    for c in _SIGNED_LOG_COLS:
        if c in cols and c in df_work.columns:
            v = df_work[c].astype(float)
            df_work[c] = np.sign(v) * np.log1p(np.abs(v))


def _compute_ratios(df_work: pd.DataFrame) -> list[str]:
    """Ratios "actual vs algo": locales (vs propio lag) y global (vs pool).

    Locales (KG_HA solo: NO usa target):
        KG_HA_ratio_FF_30 = KG_HA_actual / KG_HA_lag_FF_30
        KG_HA_ratio_FF_90 = KG_HA_actual / KG_HA_lag_FF_90

    Global pool (vectorizado con rolling 30 obs sobre dataset ordenado por
    fecha, shift(1) excluye self):
        KG_HA_REL_GLOBAL_30 = KG_HA_actual / median(KG_HA en ultimas 30 obs
                              globales). Capta "este fundo rinde mejor o
                              peor que el promedio del mercado". Sesgo de
                              incluir self-fundo es chico (~1/n_fundos).
                              CV-safe via shift(1).

    Delta short/long del target (ratio entre lags FF, NO usa el target
    actual -> sigue siendo CV-safe):
        delta_KG_JR_H_30_90 = KG_JR_H_lag_FF_30 / KG_JR_H_lag_FF_90

    Requiere que `_compute_rolling_lags` ya haya escrito los lags FF/30 y
    FF/90 (de los cuales este helper depende).
    """
    new_cols: list[str] = []

    df_work["KG_HA_ratio_FF_30"] = safe_ratio(df_work[KG_HA_COL], df_work["KG_HA_lag_FF_30"])
    df_work["KG_HA_ratio_FF_90"] = safe_ratio(df_work[KG_HA_COL], df_work["KG_HA_lag_FF_90"])
    new_cols += ["KG_HA_ratio_FF_30", "KG_HA_ratio_FF_90"]

    df_sorted_date = df_work.sort_values(DATE_COLUMN)
    rolling_global_30 = (
        df_sorted_date[KG_HA_COL].shift(1).rolling(30, min_periods=MIN_PERIODS).median()
    )
    df_work.loc[df_sorted_date.index, "_KG_HA_lag_GLOBAL_30"] = rolling_global_30
    df_work["KG_HA_REL_GLOBAL_30"] = safe_ratio(df_work[KG_HA_COL], df_work["_KG_HA_lag_GLOBAL_30"])
    df_work.drop(columns=["_KG_HA_lag_GLOBAL_30"], inplace=True)
    new_cols.append("KG_HA_REL_GLOBAL_30")

    df_work["delta_KG_JR_H_30_90"] = safe_ratio(
        df_work["KG_JR_H_lag_FF_30"], df_work["KG_JR_H_lag_FF_90"]
    )
    new_cols.append("delta_KG_JR_H_30_90")

    df_work["KG_HA_REL_FORMATO_30"] = safe_ratio(
        df_work["KG_HA_lag_F_30"], df_work["KG_HA_lag_FMT_30"]
    )
    new_cols.append("KG_HA_REL_FORMATO_30")

    return new_cols


def _current_flags() -> dict:
    """Snapshot de los feature flags de lag leidos del entorno ACTUAL.

    Serializacion (fix 2026-06-11, hallazgo de la revision experta): los
    flags se leian del env en CADA llamada, tambien durante `transform` en
    inferencia. Un pipeline entrenado con un flag ON, servido por un proceso
    sin ese env (la API), producia columnas distintas a las esperadas por
    `feature_names_out_` -> skew silencioso o KeyError. Ahora el transformer
    HORNEA este snapshot en `fit` (self.flags_) y `transform` lo reusa: el
    pickle es self-contained.
    """
    return {
        "simple_lags": ENABLE_SIMPLE_LAGS,
        "target_volatility": ENABLE_TARGET_VOLATILITY,
        "feature_lags": ENABLE_FEATURE_LAGS,
        "seasonal_2y": ENABLE_SEASONAL_2Y,
        "log_derived": LAG_LOG_DERIVED,
        "exante": EXANTE_MODE,
    }


def add_lag_features(df: pd.DataFrame, flags: dict | None = None) -> pd.DataFrame:
    """Orquestador thin: rolling lags + seasonal + ratios + sentinel fill.

    Devuelve `df` con orden original preservado. Las columnas agregadas son
    las listadas en `lag_output_columns(flags)`.

    `flags`: snapshot de feature flags (ver `_current_flags`). None = leer
    el entorno actual (uso standalone/notebooks); el transformer SIEMPRE
    pasa su snapshot horneado en fit.

    Pipeline:
        1. _compute_rolling_lags                 : FF/F/FMT x KG_JR_H/KG_HA x 7/14/30/90
        2. _compute_seasonal_lags                : FF x ano-1 +/-15d (y 2y opcional)
        3. _compute_volatility_and_momentum_lags : std + slope + days_since + tenure
        4. _compute_ratios                       : ratios FF/30,FF/90 + global + delta + REL_FORMATO
        5. Sentinel fill (-1)                    : reemplaza NaN cold-start
    """
    flags = flags if flags is not None else _current_flags()
    needed = [c for grp in GROUP_DEFS for c in grp[1]] + [DATE_COLUMN, TARGET, KG_HA_COL]
    missing = [c for c in needed if c not in df.columns]
    if missing:
        raise ValueError(f"add_lag_features: columnas faltantes: {missing}")

    df_work = df.copy()
    exante = bool(flags.get("exante", False))
    new_cols: list[str] = []
    new_cols.extend(_compute_rolling_lags(df_work, exante=exante))
    if flags["simple_lags"]:
        new_cols.extend(_compute_simple_lags_and_diff(df_work))
    seasonal_cols = _compute_seasonal_lags(df_work, seasonal_2y=flags["seasonal_2y"])
    new_cols.extend(seasonal_cols)
    new_cols.extend(_compute_volatility_and_momentum_lags(df_work, exante=exante))
    if flags["target_volatility"]:
        new_cols.extend(_compute_target_volatility(df_work))
    if flags["feature_lags"]:
        new_cols.extend(_compute_feature_lags(df_work))
    new_cols.extend(_compute_ratios(df_work))
    if flags["log_derived"]:
        _apply_log_derived(df_work, new_cols)

    n_cold_pre = int(df_work[[c for c in new_cols if "_lag_FF_" in c]].isna().all(axis=1).sum())
    n_cold_seasonal_pre = int(df_work[seasonal_cols].isna().all(axis=1).sum())

    for c in new_cols:
        fill = SLOPE_COLD_FILL_VALUE if c.startswith("KG_HA_slope") else COLD_START_FILL_VALUE
        df_work[c] = df_work[c].fillna(fill)

    logger.debug(
        f"Lag features agregadas | grupos={[g[0] for g in GROUP_DEFS]} | "
        f"cold_start_FF={n_cold_pre} ({n_cold_pre / len(df_work) * 100:.1f}%) | "
        f"cold_seasonal={n_cold_seasonal_pre} ({n_cold_seasonal_pre / len(df_work) * 100:.1f}%) | "
        f"n_nuevas_cols={len(new_cols)}"
    )
    return df_work


def lag_output_columns(flags: dict | None = None) -> list[str]:
    """Columnas que produce add_lag_features dado un snapshot de flags."""
    f = flags if flags is not None else _current_flags()
    return (
        [
            f"{vname}_lag_{alias}_{w}"
            for alias, _ in GROUP_DEFS
            for vname in ("KG_JR_H", "KG_HA")
            for w in WINDOWS
        ]
        + (
            ["KG_JR_H_lag_FF_simple_1", "KG_JR_H_lag_FF_simple_2", "KG_JR_H_diff_1_FF"]
            if f["simple_lags"]
            else []
        )
        + [
            "KG_JR_H_lag_FF_seasonal",
            "KG_HA_lag_FF_seasonal",
        ]
        + (["KG_JR_H_lag_FF_seasonal_2y"] if f["seasonal_2y"] else [])
        + [
            f"KG_HA_std_FF_{STD_WINDOW}",
            f"KG_HA_slope_FF_{SLOPE_WINDOW}",
            "days_since_last_FF",
            "tenure_FUNDO_days",
        ]
        + ([f"KG_JR_H_std_FF_{STD_WINDOW}"] if f["target_volatility"] else [])
        + (
            ["PBAYA_lag_FF_7", "PBAYA_lag_FF_30", "DPC_lag_FF_7", "DPC_lag_FF_30"]
            if f["feature_lags"]
            else []
        )
        + [
            "KG_HA_ratio_FF_30",
            "KG_HA_ratio_FF_90",
            "delta_KG_JR_H_30_90",
            "KG_HA_REL_GLOBAL_30",
            "KG_HA_REL_FORMATO_30",
        ]
    )


def _history_cols(flags: dict | None = None) -> list[str]:
    """Columnas raw que el transformer memoriza en history_. Con
    feature_lags activo tambien P/BAYA y DPC (sus lags requieren historia
    en inferencia, igual que KG/HA)."""
    f = flags if flags is not None else _current_flags()
    return ["FUNDO", "FORMATO", DATE_COLUMN, KG_HA_COL] + (
        ["P/BAYA", "DPC"] if f["feature_lags"] else []
    )


def _prepare_frozen_inputs(
    X: pd.DataFrame,
    history: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Normaliza query e historial sin permitir mutaciones entre batches."""
    out = X.copy().reset_index(drop=True)
    hist = history.copy()
    hist[DATE_COLUMN] = pd.to_datetime(hist[DATE_COLUMN], errors="coerce")
    hist = hist.dropna(subset=[DATE_COLUMN]).sort_values(DATE_COLUMN, kind="mergesort")
    return out, hist


def _finalize_frozen_features(
    out: pd.DataFrame,
    features: Mapping[str, object],
    flags: dict,
) -> pd.DataFrame:
    """Adjunta, deriva y rellena features con la misma política en ambos motores."""
    for name, values in features.items():
        out[name] = values
    if flags["log_derived"]:
        _apply_log_derived(out, list(features))
    for name in features:
        fill = SLOPE_COLD_FILL_VALUE if name.startswith("KG_HA_slope") else COLD_START_FILL_VALUE
        out[name] = out[name].fillna(fill)
    return out


def _group_key(raw_key) -> tuple[str, ...]:
    values = raw_key if isinstance(raw_key, tuple) else (raw_key,)
    return tuple(str(value) for value in values)


def _group_map(source: pd.DataFrame, cols: list[str]) -> dict[tuple[str, ...], pd.DataFrame]:
    return {
        _group_key(raw_key): frame.sort_values(DATE_COLUMN, kind="mergesort").reset_index(drop=True)
        for raw_key, frame in source.groupby(cols, dropna=False, sort=False)
    }


def _query_cutoffs(
    frame: pd.DataFrame,
    query_dates: pd.Series,
    positions: np.ndarray,
    *,
    same_day: bool,
) -> np.ndarray:
    history_dates = frame[DATE_COLUMN].to_numpy(dtype="datetime64[ns]")
    selected_dates = query_dates.iloc[positions].to_numpy(dtype="datetime64[ns]")
    result = np.zeros(len(positions), dtype=int)
    valid = ~pd.isna(selected_dates)
    result[valid] = np.searchsorted(
        history_dates,
        selected_dates[valid],
        side="right" if same_day else "left",
    )
    return result


def _state_at_cutoff(state: np.ndarray, cutoffs: np.ndarray) -> np.ndarray:
    values = np.full(len(cutoffs), np.nan, dtype=float)
    valid = cutoffs > 0
    values[valid] = state[cutoffs[valid] - 1]
    return values


def _ratio_array(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    result = np.full(len(num), np.nan)
    valid = np.isfinite(num) & np.isfinite(den) & (den != 0)
    result[valid] = num[valid] / den[valid]
    return result


def _reference_groups(
    history: pd.DataFrame,
    cache: dict[tuple[str, tuple[str, ...]], dict[tuple[str, ...], pd.DataFrame]],
    alias: str,
    cols: list[str],
    *,
    daily: bool = False,
) -> dict[tuple[str, ...], pd.DataFrame]:
    cache_alias = f"{alias}_daily" if daily else alias
    cache_key = (cache_alias, tuple(cols))
    if cache_key in cache:
        return cache[cache_key]
    source = history
    if daily:
        source = (
            history.groupby(cols + [DATE_COLUMN], dropna=False, sort=False)[[TARGET, KG_HA_COL]]
            .median()
            .reset_index()
        )
    cache[cache_key] = _group_map(source, cols)
    return cache[cache_key]


def _reference_prior(
    frame: pd.DataFrame | None,
    when: pd.Timestamp,
    history: pd.DataFrame,
    *,
    exante: bool,
) -> pd.DataFrame:
    if frame is None or pd.isna(when):
        return history.iloc[0:0]
    dates = frame[DATE_COLUMN].to_numpy(dtype="datetime64[ns]")
    stop = int(
        np.searchsorted(
            dates,
            np.datetime64(when),
            side="left" if exante else "right",
        )
    )
    return frame.iloc[:stop]


def _rolling_history_value(
    frame: pd.DataFrame,
    col: str,
    window: int,
    *,
    std: bool = False,
) -> float:
    values = pd.to_numeric(frame[col], errors="coerce").tail(window).to_numpy(dtype=float)
    valid = values[np.isfinite(values)]
    if len(valid) < MIN_PERIODS:
        return np.nan
    return float(np.std(valid, ddof=1) if std else np.median(valid))


def _ratio_scalar(num, den) -> float:
    if not np.isfinite(num) or not np.isfinite(den) or den == 0:
        return np.nan
    return float(num / den)


def _frozen_history_features_reference(
    X: pd.DataFrame,
    history: pd.DataFrame,
    flags: dict,
    fundo_first_seen: dict,
) -> pd.DataFrame:
    """Oráculo escalar para verificar la implementación vectorizada.

    Ninguna fila de ``X`` entra al historial de otra fila del mismo batch.
    Esto hace que ``transform([a, b])`` sea idéntico a concatenar los
    resultados de ``transform([a])`` y ``transform([b])``. Se conserva para
    pruebas de regresión; producción usa `_frozen_history_features`.
    """
    out, hist = _prepare_frozen_inputs(X, history)
    exante = bool(flags.get("exante", False))

    group_cache: dict[tuple[str, tuple[str, ...]], dict[tuple[str, ...], pd.DataFrame]] = {}

    features: dict[str, list[float]] = {name: [] for name in lag_output_columns(flags)}
    grouped = {
        alias: _reference_groups(hist, group_cache, alias, cols, daily=exante)
        for alias, cols in GROUP_DEFS
    }
    grouped_rows = {
        alias: _reference_groups(hist, group_cache, alias, cols) for alias, cols in GROUP_DEFS
    }
    global_hist = hist.sort_values(DATE_COLUMN, kind="mergesort").reset_index(drop=True)

    for _, row in out.iterrows():
        when = pd.to_datetime(row[DATE_COLUMN], errors="coerce")
        prior_by_alias: dict[str, pd.DataFrame] = {}
        for alias, cols in GROUP_DEFS:
            key = tuple(str(row[col]) for col in cols)
            frame = grouped[alias].get(key)
            prior_by_alias[alias] = _reference_prior(frame, when, hist, exante=exante)
            for value_col, value_name in ((TARGET, "KG_JR_H"), (KG_HA_COL, "KG_HA")):
                for window in WINDOWS:
                    features[f"{value_name}_lag_{alias}_{window}"].append(
                        _rolling_history_value(prior_by_alias[alias], value_col, window)
                    )

        ff_key = (str(row["FUNDO"]), str(row["FORMATO"]))
        ff_rows = _reference_prior(grouped_rows["FF"].get(ff_key), when, hist, exante=exante)

        if flags["simple_lags"]:
            target_values = pd.to_numeric(ff_rows[TARGET], errors="coerce").dropna().to_numpy()
            lag1 = float(target_values[-1]) if len(target_values) >= 1 else np.nan
            lag2 = float(target_values[-2]) if len(target_values) >= 2 else np.nan
            features["KG_JR_H_lag_FF_simple_1"].append(lag1)
            features["KG_JR_H_lag_FF_simple_2"].append(lag2)
            features["KG_JR_H_diff_1_FF"].append(lag1 - lag2)

        for value_col, name, period in [
            (TARGET, "KG_JR_H_lag_FF_seasonal", SEASONAL_PERIOD_DAYS),
            (KG_HA_COL, "KG_HA_lag_FF_seasonal", SEASONAL_PERIOD_DAYS),
        ] + (
            [(TARGET, "KG_JR_H_lag_FF_seasonal_2y", 2 * SEASONAL_PERIOD_DAYS)]
            if flags["seasonal_2y"]
            else []
        ):
            if pd.isna(when) or ff_rows.empty:
                seasonal = np.nan
            else:
                days = (when - ff_rows[DATE_COLUMN]).dt.days
                values = pd.to_numeric(
                    ff_rows.loc[
                        days.between(
                            period - SEASONAL_TOLERANCE_DAYS, period + SEASONAL_TOLERANCE_DAYS
                        ),
                        value_col,
                    ],
                    errors="coerce",
                ).dropna()
                seasonal = float(values.median()) if len(values) >= MIN_PERIODS else np.nan
            features[name].append(seasonal)

        kgha_tail = pd.to_numeric(ff_rows[KG_HA_COL], errors="coerce").tail(STD_WINDOW)
        features[f"KG_HA_std_FF_{STD_WINDOW}"].append(
            _rolling_history_value(ff_rows, KG_HA_COL, STD_WINDOW, std=True)
        )
        features[f"KG_HA_slope_FF_{SLOPE_WINDOW}"].append(
            _slope_of_window(kgha_tail.to_numpy(dtype=float))
        )
        last_date = ff_rows[DATE_COLUMN].iloc[-1] if not ff_rows.empty else pd.NaT
        features["days_since_last_FF"].append(
            float((when - last_date).days)
            if not pd.isna(when) and not pd.isna(last_date)
            else np.nan
        )
        first_seen = fundo_first_seen.get(row["FUNDO"])
        features["tenure_FUNDO_days"].append(
            float((when - first_seen).days)
            if not pd.isna(when) and first_seen is not None and not pd.isna(first_seen)
            else 0.0
        )

        if flags["target_volatility"]:
            features[f"KG_JR_H_std_FF_{STD_WINDOW}"].append(
                _rolling_history_value(ff_rows, TARGET, STD_WINDOW, std=True)
            )
        if flags["feature_lags"]:
            for value_col, value_name in (("P/BAYA", "PBAYA"), ("DPC", "DPC")):
                for window in (7, 30):
                    features[f"{value_name}_lag_FF_{window}"].append(
                        _rolling_history_value(ff_rows, value_col, window)
                    )

        global_prior = _reference_prior(global_hist, when, hist, exante=exante)
        global_lag = _rolling_history_value(global_prior, KG_HA_COL, 30)
        current_kgha = pd.to_numeric(pd.Series([row[KG_HA_COL]]), errors="coerce").iloc[0]
        ff30 = features["KG_HA_lag_FF_30"][-1]
        ff90 = features["KG_HA_lag_FF_90"][-1]
        target30 = features["KG_JR_H_lag_FF_30"][-1]
        target90 = features["KG_JR_H_lag_FF_90"][-1]
        f30 = features["KG_HA_lag_F_30"][-1]
        fmt30 = features["KG_HA_lag_FMT_30"][-1]

        features["KG_HA_ratio_FF_30"].append(_ratio_scalar(current_kgha, ff30))
        features["KG_HA_ratio_FF_90"].append(_ratio_scalar(current_kgha, ff90))
        features["delta_KG_JR_H_30_90"].append(_ratio_scalar(target30, target90))
        features["KG_HA_REL_GLOBAL_30"].append(_ratio_scalar(current_kgha, global_lag))
        features["KG_HA_REL_FORMATO_30"].append(_ratio_scalar(f30, fmt30))

    return _finalize_frozen_features(out, features, flags)


def _frozen_history_features(
    X: pd.DataFrame,
    history: pd.DataFrame,
    flags: dict,
    fundo_first_seen: dict,
) -> pd.DataFrame:
    """Versión vectorizada y batch-invariant del cálculo sobre historial."""
    out, hist = _prepare_frozen_inputs(X, history)
    query_dates = pd.to_datetime(out[DATE_COLUMN], errors="coerce")
    exante = bool(flags.get("exante", False))
    n_rows = len(out)
    features = {name: np.full(n_rows, np.nan, dtype=float) for name in lag_output_columns(flags)}

    # Rolling principales: se calcula cada estado histórico una sola vez y
    # luego cada query hace lookup por fecha. Complejidad O(historia + batch).
    main_group_maps: dict[str, dict[tuple[str, ...], pd.DataFrame]] = {}
    row_group_maps: dict[str, dict[tuple[str, ...], pd.DataFrame]] = {}
    for alias, cols in GROUP_DEFS:
        source = hist
        if exante:
            source = (
                hist.groupby(cols + [DATE_COLUMN], dropna=False, sort=False)[[TARGET, KG_HA_COL]]
                .median()
                .reset_index()
            )
        main_group_maps[alias] = _group_map(source, cols)
        row_group_maps[alias] = _group_map(hist, cols)
        for raw_key, raw_positions in out.groupby(cols, dropna=False, sort=False).indices.items():
            positions = np.asarray(raw_positions, dtype=int)
            frame = main_group_maps[alias].get(_group_key(raw_key))
            if frame is None:
                continue
            cutoffs = _query_cutoffs(frame, query_dates, positions, same_day=not exante)
            for value_col, value_name in ((TARGET, "KG_JR_H"), (KG_HA_COL, "KG_HA")):
                series = pd.to_numeric(frame[value_col], errors="coerce")
                for window in WINDOWS:
                    state = (
                        series.rolling(window, min_periods=MIN_PERIODS)
                        .median()
                        .to_numpy(dtype=float)
                    )
                    features[f"{value_name}_lag_{alias}_{window}"][positions] = _state_at_cutoff(
                        state, cutoffs
                    )

    # Señales FF adicionales y estacionales.
    ff_cols = ["FUNDO", "FORMATO"]
    for raw_key, raw_positions in out.groupby(ff_cols, dropna=False, sort=False).indices.items():
        positions = np.asarray(raw_positions, dtype=int)
        frame = row_group_maps["FF"].get(_group_key(raw_key))
        if frame is None:
            continue
        cutoffs = _query_cutoffs(frame, query_dates, positions, same_day=not exante)
        target_values = pd.to_numeric(frame[TARGET], errors="coerce").to_numpy(dtype=float)
        kgha_values = pd.to_numeric(frame[KG_HA_COL], errors="coerce")

        if flags["simple_lags"]:
            valid1 = cutoffs >= 1
            valid2 = cutoffs >= 2
            lag1 = np.full(len(positions), np.nan)
            lag2 = np.full(len(positions), np.nan)
            lag1[valid1] = target_values[cutoffs[valid1] - 1]
            lag2[valid2] = target_values[cutoffs[valid2] - 2]
            features["KG_JR_H_lag_FF_simple_1"][positions] = lag1
            features["KG_JR_H_lag_FF_simple_2"][positions] = lag2
            features["KG_JR_H_diff_1_FF"][positions] = lag1 - lag2

        std_state = kgha_values.rolling(STD_WINDOW, min_periods=MIN_PERIODS).std().to_numpy()
        slope_state = (
            kgha_values.rolling(SLOPE_WINDOW, min_periods=MIN_PERIODS)
            .apply(_slope_of_window, raw=True)
            .to_numpy()
        )
        features[f"KG_HA_std_FF_{STD_WINDOW}"][positions] = _state_at_cutoff(std_state, cutoffs)
        features[f"KG_HA_slope_FF_{SLOPE_WINDOW}"][positions] = _state_at_cutoff(
            slope_state, cutoffs
        )
        if flags["target_volatility"]:
            target_std = (
                pd.Series(target_values)
                .rolling(STD_WINDOW, min_periods=MIN_PERIODS)
                .std()
                .to_numpy()
            )
            features[f"KG_JR_H_std_FF_{STD_WINDOW}"][positions] = _state_at_cutoff(
                target_std, cutoffs
            )
        if flags["feature_lags"]:
            feature_cutoffs = _query_cutoffs(frame, query_dates, positions, same_day=True)
            for value_col, value_name in (("P/BAYA", "PBAYA"), ("DPC", "DPC")):
                series = pd.to_numeric(frame[value_col], errors="coerce")
                for window in (7, 30):
                    state = series.rolling(window, min_periods=MIN_PERIODS).median().to_numpy()
                    features[f"{value_name}_lag_FF_{window}"][positions] = _state_at_cutoff(
                        state, feature_cutoffs
                    )

        frame_dates = frame[DATE_COLUMN].to_numpy(dtype="datetime64[ns]")
        q_dates = query_dates.iloc[positions].to_numpy(dtype="datetime64[ns]")
        valid_last = (cutoffs > 0) & ~pd.isna(q_dates)
        day_gap = np.full(len(positions), np.nan)
        day_gap[valid_last] = (
            (q_dates[valid_last] - frame_dates[cutoffs[valid_last] - 1])
            .astype("timedelta64[D]")
            .astype(float)
        )
        features["days_since_last_FF"][positions] = day_gap

        seasonal_specs = [
            (TARGET, "KG_JR_H_lag_FF_seasonal", SEASONAL_PERIOD_DAYS),
            (KG_HA_COL, "KG_HA_lag_FF_seasonal", SEASONAL_PERIOD_DAYS),
        ]
        if flags["seasonal_2y"]:
            seasonal_specs.append((TARGET, "KG_JR_H_lag_FF_seasonal_2y", 2 * SEASONAL_PERIOD_DAYS))
        dates_days = frame[DATE_COLUMN].to_numpy(dtype="datetime64[D]")
        for value_col, name, period in seasonal_specs:
            values = pd.to_numeric(frame[value_col], errors="coerce").to_numpy(dtype=float)
            for local_i, position in enumerate(positions):
                if pd.isna(q_dates[local_i]):
                    continue
                query_day = q_dates[local_i].astype("datetime64[D]")
                lo = np.searchsorted(
                    dates_days,
                    query_day - np.timedelta64(period + SEASONAL_TOLERANCE_DAYS, "D"),
                    side="left",
                )
                hi = np.searchsorted(
                    dates_days,
                    query_day - np.timedelta64(period - SEASONAL_TOLERANCE_DAYS, "D"),
                    side="right",
                )
                window_values = values[lo:hi]
                valid_values = window_values[np.isfinite(window_values)]
                if len(valid_values) >= MIN_PERIODS:
                    features[name][position] = float(np.median(valid_values))

    first_seen = out["FUNDO"].map(fundo_first_seen)
    features["tenure_FUNDO_days"] = (
        (query_dates - pd.to_datetime(first_seen, errors="coerce"))
        .dt.days.fillna(0)
        .to_numpy(float)
    )

    global_frame = hist.sort_values(DATE_COLUMN, kind="mergesort").reset_index(drop=True)
    global_cutoffs = _query_cutoffs(global_frame, query_dates, np.arange(n_rows), same_day=True)
    global_state = (
        pd.to_numeric(global_frame[KG_HA_COL], errors="coerce")
        .rolling(30, min_periods=MIN_PERIODS)
        .median()
        .to_numpy()
    )
    global_lag = _state_at_cutoff(global_state, global_cutoffs)

    current_kgha = pd.to_numeric(out[KG_HA_COL], errors="coerce").to_numpy(dtype=float)

    features["KG_HA_ratio_FF_30"] = _ratio_array(current_kgha, features["KG_HA_lag_FF_30"])
    features["KG_HA_ratio_FF_90"] = _ratio_array(current_kgha, features["KG_HA_lag_FF_90"])
    features["delta_KG_JR_H_30_90"] = _ratio_array(
        features["KG_JR_H_lag_FF_30"], features["KG_JR_H_lag_FF_90"]
    )
    features["KG_HA_REL_GLOBAL_30"] = _ratio_array(current_kgha, global_lag)
    features["KG_HA_REL_FORMATO_30"] = _ratio_array(
        features["KG_HA_lag_F_30"], features["KG_HA_lag_FMT_30"]
    )

    return _finalize_frozen_features(out, features, flags)


class LagFeatureTransformer(BaseEstimator, TransformerMixin):
    """Stateful transformer que calcula lags rolling/seasonal/ratios.

    Encapsula `add_lag_features` para que se ejecute DENTRO del Pipeline
    de sklearn. Memoriza el historial necesario en `fit`; en `transform`
    consulta ese historial para calcular lags de filas nuevas.

    Diseño
    ------
    - `fit(X, y)`        : guarda `self.history_` con (FUNDO, FORMATO,
      FECHA, KG/HA, target) extraido de los datos de entrenamiento.
    - `fit_transform(X, y)` : ademas devuelve X con las columnas de lag
      agregadas (segun `lag_output_columns(self.flags_)`), calculadas sobre
      el propio train (esto es lo que ven los siguientes pasos del pipeline
      durante fit).
    - `transform(X_new)` : consulta el snapshot de history por grupo/fecha y
      devuelve las filas nuevas con lags. Las filas del request nunca entran
      en el historial de otras filas del mismo batch.

    Comportamiento ante NaN del target
    ----------------------------------
    El target de inferencia no es necesario: todos los agregados del target
    salen exclusivamente de `history_`.
    """

    def __init__(self) -> None:
        pass

    def _flags(self) -> dict:
        """Snapshot horneado en fit; fallback al env actual para pickles
        legacy (pre-fix) que no tienen flags_ — mismo comportamiento que
        antes del fix."""
        return getattr(self, "flags_", None) or _current_flags()

    def _validate_input(self, X: pd.DataFrame) -> None:
        missing = [c for c in _history_cols(self._flags()) if c not in X.columns]
        if missing:
            raise ValueError(
                f"LagFeatureTransformer: columnas requeridas faltantes en X: {missing}"
            )

    def _build_history(self, X: pd.DataFrame, y) -> pd.DataFrame:
        """Crea snapshot historico minimo (FUNDO, FORMATO, FECHA, KG/HA, TARGET)."""
        history = X[_history_cols(self._flags())].copy()
        history[TARGET] = y.values if isinstance(y, pd.Series) else np.asarray(y, dtype=float)
        return history.reset_index(drop=True)

    def fit(self, X: pd.DataFrame, y=None) -> LagFeatureTransformer:
        if y is None:
            raise ValueError(
                "LagFeatureTransformer.fit requiere y (KG/JR_H) para construir history_."
            )
        self.flags_ = _current_flags()
        self._validate_input(X)
        self.history_ = self._build_history(X, y)
        fechas_fit = pd.to_datetime(X[DATE_COLUMN], errors="coerce")
        self.fundo_first_seen_: dict = fechas_fit.groupby(X["FUNDO"]).min().dropna().to_dict()
        return self

    def fit_transform(self, X: pd.DataFrame, y=None, **fit_params) -> pd.DataFrame:
        self.fit(X, y)
        df = X.copy()
        df[TARGET] = y.values if isinstance(y, pd.Series) else np.asarray(y, dtype=float)
        df_with_lags = add_lag_features(df, self._flags()).drop(columns=[TARGET])
        self._fit_X_ref_ = X
        self._fit_output_ = df_with_lags
        return df_with_lags

    def __getstate__(self):
        state = self.__dict__.copy()
        state.pop("_fit_X_ref_", None)
        state.pop("_fit_output_", None)
        return state

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        if not hasattr(self, "history_"):
            raise RuntimeError(
                "LagFeatureTransformer no fue ajustado. Llama fit/fit_transform primero."
            )
        cached_X = getattr(self, "_fit_X_ref_", None)
        if cached_X is not None and X is cached_X:
            return self._fit_output_

        self._validate_input(X)

        return _frozen_history_features(
            X,
            self.history_,
            self._flags(),
            getattr(self, "fundo_first_seen_", {}),
        )

    def get_feature_names_out(self, input_features=None) -> list[str]:
        base: list[str] = list(input_features) if input_features is not None else []
        base = [c for c in base if c != TARGET]
        return base + lag_output_columns(self._flags())


class ClosedYearLagTransformer(LagFeatureTransformer):
    """Nuevos fits: cada año usa únicamente historial de años ya cerrados.

    Se mantiene LagFeatureTransformer para cargar artefactos anteriores sin
    cambiar sus predicciones. Los años son calendario, no campañas inferidas.
    """

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        if not hasattr(self, "history_"):
            raise RuntimeError("ClosedYearLagTransformer requiere fit")
        self._validate_input(X)
        years = pd.to_datetime(X[DATE_COLUMN], errors="raise").dt.year
        if years.isna().any():
            raise ValueError("Historial anual requiere fechas válidas")
        history_years = pd.to_datetime(self.history_[DATE_COLUMN]).dt.year
        chunks = []
        for year in sorted(years.unique()):
            positions = np.flatnonzero(years.to_numpy() == year)
            past = self.history_.loc[history_years < year]
            first_seen = pd.to_datetime(past[DATE_COLUMN]).groupby(past["FUNDO"]).min().to_dict()
            chunk = _frozen_history_features(
                X.iloc[positions], past, self._flags(), first_seen,
            )
            chunk.index = positions
            chunks.append(chunk)
        if not chunks:
            return _frozen_history_features(X, self.history_.iloc[:0], self._flags(), {})
        out = pd.concat(chunks).sort_index()
        out.index = X.index
        return out

    def fit_transform(self, X: pd.DataFrame, y=None, **fit_params) -> pd.DataFrame:
        self.fit(X, y)
        return self.transform(X)
