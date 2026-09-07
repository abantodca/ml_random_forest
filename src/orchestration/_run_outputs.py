"""Helpers de cálculo y persistencia local de un run (sin MLflow).

Extraídos de `single_run.py` para separar el "qué se calcula/guarda en disco"
del "qué se loguea a MLflow" (`_run_mlflow_logging.py`) y del orquestador
(`train_model`). Todos son privados del paquete: los consume solo
`single_run.train_model`.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

import joblib
import numpy as np

from src.config import ARTIFACTS_DIR, TEMPORAL_MAPE_REL_FLOOR
from src.step_05_evaluate.metrics import calculate_regression_metrics
from src.step_06_track.business_validation import BusinessValidation
from src.utils.logger import json_scalar
from src.utils.sklearn_helpers import predict_for_training_evaluation


def full_dataset_metrics(
    final_pipeline,
    X,
    y,
    business_validation: BusinessValidation,
    logger=None,
) -> tuple[dict[str, float], dict[str, float], np.ndarray | None]:
    """Computa metricas sobre el DATASET COMPLETO (refit + predict all).

    Returns
    -------
    full_metrics_business : KG/JR (unidad de negocio). Vacio si faltan KG/JR/H-EF.
    full_metrics_h        : KG/JR_H (unidad del modelo).
    pred_h_full           : array de predicciones en KG/JR_H sobre todo X.
                            None si la prediccion fallo.

    Nota: in-sample es OPTIMISTA (modelo predice lo que entreno). Se usa
    como sanity check del modelo de produccion y para el panel de
    "Aplicacion Total" del dashboard, NO para decidir despliegue.
    """
    try:
        pred_h_full = np.asarray(predict_for_training_evaluation(final_pipeline, X), dtype=float)
    except Exception:
        if logger is not None:
            logger.warning(
                "full_metrics: final_pipeline.predict(X) fallo; "
                "se omite tarjeta 'Aplicacion Total'",
                exc_info=True,
            )
        pred_h_full = None

    full_metrics_h: dict[str, float] = {}
    if pred_h_full is not None:
        y_arr = np.asarray(y, dtype=float)
        finite = np.isfinite(y_arr)
        relative_floor = (
            max(
                1e-9,
                TEMPORAL_MAPE_REL_FLOOR * float(np.median(np.abs(y_arr[finite]))),
            )
            if finite.any()
            else 1e-9
        )
        full_metrics_h = calculate_regression_metrics(
            y_arr,
            pred_h_full,
            min_denom=relative_floor,
        )

    full_metrics_business = dict(business_validation.metrics_insample or {})

    return full_metrics_business, full_metrics_h, pred_h_full


def persist_pipeline_and_oof_locally(
    *,
    final_pipeline,
    oof: dict,
    variety: str,
    run_name: str,
    log,
):
    """Persiste pipeline (.joblib) y OOF (.npz) a disco ANTES de tocar MLflow.

    Devuelve (local_pipeline_path, oof_arr_path).

    Si MLflow falla a mitad del logging (e.g. run marcado deleted
    externamente), el modelo entrenado ya esta a salvo en disco -- 1+h de
    tuning no se pierden por un fallo de tracking. OOF arrays se preservan
    para GAMM Phase 0 (corrector de residuos) y post-mortems sin
    re-entrenamiento.
    """
    local_pipeline = ARTIFACTS_DIR / f"final_pipeline_{variety}_{run_name}.joblib"
    oof_arr_path = ARTIFACTS_DIR / f"oof_{variety}_{run_name}.npz"
    for path in (local_pipeline, oof_arr_path):
        if path.exists():
            raise FileExistsError(f"Artefacto existente protegido; usa otro run_name: {path}")
    _write_exclusive(local_pipeline, lambda handle: joblib.dump(final_pipeline, handle))
    log.info(f"Pipeline persistido localmente: {local_pipeline.name}")

    arrays = {key: oof[key] for key in ("y_true", "y_pred", "fold_id")}
    if "baseline_y_pred" in oof:
        arrays["baseline_y_pred"] = oof["baseline_y_pred"]
    _write_exclusive(oof_arr_path, lambda handle: np.savez(handle, **arrays))
    log.info(f"OOF persistido localmente: {oof_arr_path.name}")

    return local_pipeline, oof_arr_path


def _write_exclusive(path: Path, writer) -> None:
    """Publica un archivo completo sin sobrescribir otro run, incluso en una carrera."""
    with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.") as temporary:
        writer(temporary)
        temporary.flush()
        os.fsync(temporary.fileno())
        os.link(temporary.name, path)


def build_run_summary(
    *,
    variety: str,
    model_type: str,
    run_id: str,
    nested_metrics: dict[str, float],
    bv_oof_dump: dict[str, float],
    full_metrics_business: dict[str, float],
    full_metrics_h: dict[str, float],
    best_params: dict[str, object],
    local_pipeline,
    elapsed: float,
) -> dict:
    """Pure data construction: dict serializable del summary del run."""
    return {
        "variety": variety,
        "model_type": model_type,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "mlflow_run_id": run_id,
        "metrics": {k: float(v) for k, v in nested_metrics.items()},
        "business_metrics_oof": bv_oof_dump,
        "full_metrics_business": {k: float(v) for k, v in full_metrics_business.items()},
        "full_metrics_model": {k: float(v) for k, v in full_metrics_h.items()},
        "best_params": {k: json_scalar(v) for k, v in best_params.items()},
        "artifacts": {"pipeline": str(local_pipeline)},
        "elapsed_seconds": round(elapsed, 2),
    }
