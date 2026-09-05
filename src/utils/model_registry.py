"""Contratos compartidos de nombres y aliases del MLflow Model Registry."""

from __future__ import annotations

from src import config

SERVING_ALIASES: tuple[str, ...] = ("champion", "production")


def registered_model_name(variety: str, *, prefix: str | None = None) -> str:
    """Construye el nombre canónico usado por trainer, gates y warm-start."""
    registry_prefix = config.MODEL_REGISTRY_PREFIX if prefix is None else prefix
    return f"{registry_prefix}{variety}".strip("_")
