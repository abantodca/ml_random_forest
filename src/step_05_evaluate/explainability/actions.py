"""Acciones recomendadas auto-generadas del analisis de errores.

Reglas (umbrales en config.py):
  - Si un FORMATO/FUNDO tiene MAPE >= REPORT_SUBGROUP_WARN_RATIO * global -> warning.
  - Si abs_gap > ABS_GAP_WARN -> warning de overfitting en lenguaje natural.
  - Si full_mape > FULL_MAPE_CRITICAL_PCT -> critical.
  - Si nada de arriba aplica -> info "todo OK".
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.config import (
    ABS_GAP_WARN,
    FULL_MAPE_CRITICAL_PCT,
    REPORT_SUBGROUP_MIN_N,
    REPORT_SUBGROUP_WARN_RATIO,
)
from src.step_05_evaluate.metrics import mape_safe


@dataclass(frozen=True)
class Action:
    """Recomendacion accionable auto-generada."""

    severity: str
    icon: str
    title: str
    body: str


def _global_actions(abs_gap: float, full_mape: float) -> list[Action]:
    actions: list[Action] = []
    if full_mape > FULL_MAPE_CRITICAL_PCT:
        actions.append(
            Action(
                severity="critical",
                icon="🚫",
                title="Error global alto",
                body=(
                    f"El error promedio del modelo ({full_mape:.1f}%) excede "
                    "el umbral aceptable. No usar predicciones para decisiones "
                    "operativas críticas hasta diagnosticar la causa."
                ),
            )
        )
    if abs_gap > ABS_GAP_WARN:
        actions.append(
            Action(
                severity="warning",
                icon="⚠",
                title="El modelo memorizó parte del entrenamiento",
                body=(
                    f"Hay una diferencia notable entre el error en datos vistos "
                    f"y datos nuevos (brecha = {abs_gap:.3f}). Esto suele "
                    "indicar que el modelo aprendió patrones específicos del "
                    "histórico que pueden no repetirse. Considerar reducir "
                    "complejidad o agregar más datos antes de desplegar."
                ),
            )
        )
    return actions


def _subgroup_action(
    *,
    column: str,
    category: str,
    mask: np.ndarray,
    real: np.ndarray,
    abs_errors: np.ndarray,
    global_mape: float,
    warning_threshold: float,
) -> Action | None:
    if mask.sum() < REPORT_SUBGROUP_MIN_N:
        return None
    category_real = real[mask]
    category_errors = abs_errors[mask]
    if not (category_real != 0).any():
        return None
    category_mape = mape_safe(category_real, category_real - category_errors)
    if category_mape < warning_threshold:
        return None
    ratio = category_mape / global_mape
    return Action(
        severity="warning",
        icon="⚠",
        title=f"{column} '{category}': error {ratio:.1f}× mayor que el promedio",
        body=(
            f"En este segmento ({int(mask.sum())} cosechas) el error "
            f"medio es {category_mape:.1f}% vs {global_mape:.1f}% del global. "
            "Recomendamos NO automatizar predicciones aquí — usar "
            "criterio operativo o entrenar modelo dedicado."
        ),
    )


def _subgroup_actions(
    abs_errors: np.ndarray,
    real: np.ndarray,
    X_aligned: pd.DataFrame | None,
    global_mape: float,
) -> list[Action]:
    if X_aligned is None or len(X_aligned) != abs_errors.size or global_mape <= 0:
        return []

    actions: list[Action] = []
    warning_threshold = global_mape * REPORT_SUBGROUP_WARN_RATIO
    for column in ("FORMATO", "FUNDO"):
        if column not in X_aligned.columns:
            continue
        groups = X_aligned[column].astype(str).reset_index(drop=True)
        for category in groups.unique():
            if pd.isna(category) or category == "":
                continue
            action = _subgroup_action(
                column=column,
                category=category,
                mask=(groups == category).to_numpy(),
                real=real,
                abs_errors=abs_errors,
                global_mape=global_mape,
                warning_threshold=warning_threshold,
            )
            if action is not None:
                actions.append(action)
    return actions


def recommended_actions(
    *,
    abs_errors: np.ndarray,
    real: np.ndarray,
    X_aligned: pd.DataFrame | None,
    global_mape: float,
    abs_gap: float,
    full_mape: float,
) -> list[Action]:
    """Genera 0-5 acciones a partir de subgroups y metricas globales."""
    actions = _global_actions(abs_gap, full_mape)
    actions.extend(_subgroup_actions(abs_errors, real, X_aligned, global_mape))

    if not actions:
        actions.append(
            Action(
                severity="info",
                icon="✅",
                title="No se detectaron problemas significativos",
                body=(
                    "Las métricas globales y por subgrupo están dentro de rangos "
                    "esperados. Continuar con el plan de despliegue y monitoreo."
                ),
            )
        )

    return actions
