"""Sample weights basados en la distribucion del target.

Compensa el sesgo "regresion a la media" de los arboles dando mas peso a
regiones de target raras (cola alta/baja) sin amplificar outliers.

Esta logica vivia inline en `tuning.py`, pero es generica del target y
reutilizable. Extraerla aqui permite:
- Probar otras estrategias (qcut, kde-based) sin tocar el nested CV.
- Testear unitariamente el balanceo de pesos.
- Llamarla desde scripts/notebooks de exploracion.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import SAMPLE_WEIGHT_BINS, SAMPLE_WEIGHT_CAP


def _renormalize_mean1(weights: np.ndarray) -> np.ndarray:
    """Escala los pesos a media=1 para que el peso total no altere la escala
    de la loss (sigue siendo MAE en KG/JR_H). Paso final comun de ambas
    estrategias de pesos."""
    return weights * (len(weights) / weights.sum())


def compute_sample_weights(
    y: pd.Series,
    n_bins: int = 20,
    weight_cap: float = 5.0,
    min_rows_per_bin: int = 40,
) -> np.ndarray:
    """Pesos inversos a la densidad del target con bins de IGUAL ANCHO.

    `qcut` (igual frecuencia) daria pesos uniformes; `cut` (igual ancho)
    hace que las colas (target muy alto/bajo, poca masa) reciban mas peso.

    `n_bins` se RECORTA por n (fix multi-variedad 2026-07-01): con bins de igual
    ancho y n chico o alta varianza, los bins de la cola tienen 1-2 filas y
    reciben el peso maximo -> amplifican justo las filas mas ruidosas. Se limita
    a n//min_rows_per_bin (piso 3) para que cada bin tenga masa. n grande ->
    n_bins pedido (POP identico).

    Pipeline:
      1. Bins de igual ancho sobre el rango del target.
      2. Peso por fila = 1 / count(bin_de_la_fila).
      3. Cap a `weight_cap * mean` para evitar que 1-2 outliers extremos
         dominen el loss.
      4. `sqrt` para saturar la cola larga (con cap=5 y bins iguales el
         max post-norm subia a ~8x; sqrt comprime el rango dinamico
         conservando el ranking entre bins).
      5. Normalizar a media=1 para que el peso total no altere la escala
         de la loss (sigue siendo MAE en KG/JR_H).
    """
    y_arr = np.asarray(y, dtype=float)
    n = len(y_arr)

    n_bins_eff = min(n_bins, max(3, n // max(1, min_rows_per_bin)))

    bins = pd.cut(y_arr, bins=n_bins_eff, labels=False, include_lowest=True)
    bins = pd.Series(bins).fillna(-1).astype(int).to_numpy()
    counts = pd.Series(bins).value_counts().to_dict()

    weights = np.array(
        [1.0 if b == -1 else 1.0 / max(counts.get(int(b), 1), 1) for b in bins],
        dtype=float,
    )
    weights = np.minimum(weights, weight_cap * weights.mean())
    weights = np.sqrt(weights)
    return _renormalize_mean1(weights)


def compute_inv_target_weights(
    y: pd.Series,
    weight_cap: float = 5.0,
) -> np.ndarray:
    """Pesos ∝ 1/y para alinear la loss MAE con el MAPE de negocio.

    Motivacion (diagnostico 2026-06-10): el MAPE OOF del quintil bajo del
    target es ~22% vs ~14% del alto. MAE optimiza kilos absolutos, asi que
    un error de 1 kg pesa igual en y=2 (APE 50%) que en y=20 (APE 5%).
    Ponderar por 1/y hace que el optimizador "vea" el error relativo.

    Pipeline:
      1. w = mediana(y) / y  (mediana como referencia: w=1 en el centro).
      2. Filas con y<=0 o NaN reciben peso neutral 1.0.
      3. Cap a `weight_cap` para que la cola baja extrema no domine.
      4. Normalizar a media=1 (no altera la escala de la loss).

    Se combina MULTIPLICANDO con los pesos por bins de densidad
    (`compute_sample_weights`) — son ortogonales: bins compensa densidad,
    1/y compensa escala.
    """
    y_arr = np.asarray(y, dtype=float)
    n = len(y_arr)
    valid = np.isfinite(y_arr) & (y_arr > 0)
    if not valid.any():
        return np.ones(n, dtype=float)
    ref = float(np.median(y_arr[valid]))
    weights: np.ndarray = np.ones(n, dtype=float)
    weights[valid] = ref / y_arr[valid]
    weights = np.asarray(np.clip(weights, 1.0 / weight_cap, weight_cap), dtype=float)
    return _renormalize_mean1(weights)


def prepare_sample_weights(
    y: pd.Series,
    use_sample_weights: bool,
    logger,
    X: pd.DataFrame | None = None,
    high_season_months: tuple | None = None,
    high_season_toggle: bool | None = None,
    emit_log: bool = True,
    model_type: str | None = None,
) -> np.ndarray | None:
    """Computa sample_weights por densidad del target o devuelve None.

    XGBoost añade balance por FUNDO calculado exclusivamente con X del train.
    Sin FUNDO, sin pesos o sin backend explícito se conserva la política anterior.

    Capas opcionales (config-driven, se multiplican y renormalizan a media=1):
      - `SAMPLE_WEIGHT_INV_Y` (Fase B.4): pesos ∝ 1/y (alineacion MAE->MAPE).
      - boost de temporada alta (autopsia OOF 2026-06-11: peor 5% de errores
        2-3x sobre-representado en ago-oct). Requiere `X` con la columna fecha.

    `high_season_toggle` (VarietyConfig.sample_weight_high_season): activa/apaga
    el boost POR VARIEDAD; None = env global SAMPLE_WEIGHT_HIGH_SEASON.
    `high_season_months`: meses pico POR VARIEDAD. Si es None y el boost esta
    activo, se DERIVAN de los datos (misma logica que las dummies TEMPORADA,
    2026-07-01) en vez de caer al POP 8,9,10 — evita boostear los meses
    equivocados en variedades con otro calendario.
    """
    if not use_sample_weights:
        return None
    from src.config import (
        DATE_COLUMN,
        SAMPLE_WEIGHT_HIGH_SEASON,
        SAMPLE_WEIGHT_HIGH_SEASON_BOOST,
        SAMPLE_WEIGHT_HIGH_SEASON_MONTHS,
        SAMPLE_WEIGHT_INV_Y,
        SAMPLE_WEIGHT_INV_Y_CAP,
    )

    high_season_on = (
        high_season_toggle if high_season_toggle is not None else SAMPLE_WEIGHT_HIGH_SEASON
    )

    sw = compute_sample_weights(
        y,
        n_bins=SAMPLE_WEIGHT_BINS,
        weight_cap=SAMPLE_WEIGHT_CAP,
    )
    extra_tags = ""
    if SAMPLE_WEIGHT_INV_Y:
        sw = sw * compute_inv_target_weights(y, weight_cap=SAMPLE_WEIGHT_INV_Y_CAP)
        sw = sw * (len(sw) / sw.sum())
        extra_tags += f" | inv_y ON (cap={SAMPLE_WEIGHT_INV_Y_CAP})"
    if high_season_on and X is not None and DATE_COLUMN in X.columns:
        meses_pico = high_season_months
        if meses_pico is None:
            from src.step_03_features.feature_engineering import FeatureGenerator

            alta_d, _ = FeatureGenerator._derive_season_months(X[DATE_COLUMN], y)
            meses_pico = alta_d if alta_d is not None else SAMPLE_WEIGHT_HIGH_SEASON_MONTHS
        months = pd.to_datetime(X[DATE_COLUMN], errors="coerce").dt.month
        boost = np.where(
            months.isin(meses_pico).to_numpy(),
            SAMPLE_WEIGHT_HIGH_SEASON_BOOST,
            1.0,
        )
        sw = sw * boost
        sw = sw * (len(sw) / sw.sum())
        extra_tags += (
            f" | high_season ON (meses={list(meses_pico)} x{SAMPLE_WEIGHT_HIGH_SEASON_BOOST})"
        )
    # Balance conservador solo para XGBoost: frecuencias del train actual.
    # Los artefactos antiguos sin model_type conservan su política de pesos.
    if model_type == "xgb" and X is not None and "FUNDO" in X.columns and len(X):
        if len(X) != len(sw):
            raise ValueError("X e y deben tener el mismo número de filas para balancear FUNDO")
        groups = X["FUNDO"].astype(object).fillna("__missing__")
        counts = groups.value_counts()
        factor = np.sqrt(len(X) / (len(counts) * groups.map(counts).to_numpy()))
        factor = np.clip(factor, 0.5, 2.0)
        sw = _renormalize_mean1(sw * factor)
        extra_tags += " | fundo balance ON (sqrt inverse frequency, factor=0.5..2)"
    if emit_log:
        logger.info(
            f"Sample weights ON | n_bins={SAMPLE_WEIGHT_BINS} | "
            f"cap={SAMPLE_WEIGHT_CAP}{extra_tags} | "
            f"min={sw.min():.3f} max={sw.max():.3f} mean={sw.mean():.3f}"
        )
    return sw
