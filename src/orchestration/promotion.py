"""Single policy for explicit, serialized promotions of registered candidates."""
from __future__ import annotations

import logging
import re
from datetime import UTC, datetime

from src import config
from src.orchestration.quality_gate import (
    _find_served_version,
    _MetricPair,
    _passes_operational_quality,
    _passes_temporal_quality,
    _runs_have_comparable_provenance,
    _valid_quality_evidence,
)
from src.step_05_evaluate.champion import ModelResult
from src.utils.model_registry import registered_model_name
from src.utils.promotion_lock import promotion_lock

logger = logging.getLogger(__name__)


def validate_candidate(client, model_name: str, version: str, *, strict_lineage: bool = True):
    candidate = client.get_model_version(model_name, version)
    run = client.get_run(candidate.run_id)
    tags, metrics = run.data.tags, run.data.metrics
    variety = tags.get("variety", "")
    if not variety or registered_model_name(variety) != model_name:
        raise ValueError("Variedad/modelo no coinciden con el run")
    if run.info.status != "FINISHED" or getattr(run.info, "lifecycle_stage", "active") != "active":
        raise ValueError("Run no está FINISHED/active")
    if (tags.get("product_mode") != "nowcasting" or tags.get("exante_mode") != "false"
            or tags.get("tuning") not in {"dev", "prod", "prod_xl"}
            or tags.get("promotion_blocked") == "true"
            or tags.get("champion_walkover") == "true"
            or tags.get("require_temporal_gate") != "true" or not config.REQUIRE_TEMPORAL_GATE):
        raise ValueError("Contrato de producto/ejecución no permite promoción")
    if strict_lineage:
        for name, pattern in {"git_commit": r"[0-9a-f]{40}",
                              "dataset_sha256": r"[0-9a-f]{64}",
                              "image_digest": r"sha256:[0-9a-f]{64}"}.items():
            if not re.fullmatch(pattern, tags.get(name, "")):
                raise ValueError(f"Lineage inválido: {name}")
        for name in ("dataset_s3_key", "dataset_s3_version_id", "evaluation_contract_sha256"):
            if tags.get(name, "") in {"", "null", "unknown", "unversioned"}:
                raise ValueError(f"Lineage ausente: {name}")
        if tags.get("git_dirty", "").lower() != "false":
            raise ValueError("El release requiere git_dirty=false")
    result = ModelResult(
        model_type=tags.get("model_type", ""), metrics=metrics,
        business_metrics_oof={"mape": metrics.get("business_oof_mape"),
                              "r2": metrics.get("business_oof_r2")},
        best_params={}, mlflow_run_id=candidate.run_id, pipeline_path="", elapsed_seconds=0,
    )
    if not (_valid_quality_evidence(result, variety, logger)
            and _passes_operational_quality(result, variety, logger)
            and _passes_temporal_quality(result, variety, logger)):
        raise ValueError("Candidato rechazado por política de calidad")
    incumbent = _find_served_version(client, model_name)
    if incumbent is not None and str(incumbent.version) != str(version):
        previous = client.get_run(incumbent.run_id)
        if not _runs_have_comparable_provenance(run, previous):
            from src.orchestration.common_evaluation import common_evaluation_improves

            if not common_evaluation_improves(client, run, previous):
                raise ValueError("Falta evaluación común independiente que acredite mejora")
            return candidate, run, incumbent
        if previous.data.metrics.get("temporal_validation_nested") != 1.0:
            raise ValueError("Incumbent sin evaluación nested temporal")
        pair = _MetricPair.from_mapping(previous.data.metrics,
                                       mape_key="business_oof_mape", r2_key="business_oof_r2")
        if (not pair.is_finite
                or pair.mape - result.oof_mape < config.PROMOTION_MIN_MAPE_IMPROVEMENT_PP
                or metrics["business_oof_r2"] - pair.r2 < config.PROMOTION_MIN_R2_IMPROVEMENT):
            raise ValueError("No mejora conjuntamente MAPE y R²")
    return candidate, run, incumbent


def verify_model_artifacts(candidate) -> None:
    import mlflow

    info = mlflow.models.get_model_info(candidate.source)
    if info.signature is None or not info.saved_input_example_info:
        raise ValueError("Modelo sin signature/input example verificable")


def promote_registered_model(client, model_name: str, version: str, tracking_uri: str,
                             *, validate_only: bool = False, strict_lineage: bool = True):
    def validate():
        candidate, run, incumbent = validate_candidate(
            client, model_name, version, strict_lineage=strict_lineage)
        verify_model_artifacts(candidate)
        return candidate, run, incumbent

    if validate_only:
        validate()
        return  # Absolutely no tags, alias writes or lock mutations.
    with promotion_lock(model_name, tracking_uri):
        candidate, _, incumbent = validate()
        observed = _find_served_version(client, model_name)
        if (getattr(observed, "version", None), getattr(observed, "run_id", None)) != (
                getattr(incumbent, "version", None), getattr(incumbent, "run_id", None)):
            raise RuntimeError("Alias cambió durante la validación; reintentar")
        # One canonical alias avoids partially updated pairs of serving aliases.
        client.set_registered_model_alias(name=model_name, alias="champion", version=version)
        for key, value in {"validation_status": "passed",
                           "validated_at": datetime.now(UTC).isoformat(),
                           "deployment_status": "champion"}.items():
            client.set_model_version_tag(model_name, candidate.version, key, value)
