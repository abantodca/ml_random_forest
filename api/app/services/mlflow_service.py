"""
Servicio MLflow para gestión de modelos de ML
==============================================
Maneja la carga, predicción y administración de modelos desde MLflow

Ciclo de vida de un modelo:
1. En startup: si preload=True, carga modelos disponibles
2. En predicción: si no está cargado, carga bajo demanda via _get_or_load
3. En reload: verifica nuevas versiones y actualiza solo las que cambiaron
4. En shutdown: limpia caches
"""

import asyncio
import logging
import threading
from dataclasses import dataclass
from typing import Any, TypedDict

import httpx
import mlflow
import mlflow.exceptions
import mlflow.pyfunc
import pandas as pd

import src  # noqa: F401
from app.core import (
    ModelNotAvailableError,
    PredictionError,
    settings,
)
from app.services.uncertainty import predict_with_halfwidths

logger = logging.getLogger(__name__)


class ModelVersionInfo(TypedDict):
    """Información de una versión de modelo obtenida desde MLflow."""

    version: str
    run_id: str
    params: dict


@dataclass(frozen=True)
class ServingSnapshot:
    """Identidad y objeto fijados para toda una solicitud de inferencia."""

    model: Any
    target: Any
    model_name: str
    model_version: str
    model_run_id: str

    def metadata(self) -> dict[str, str]:
        return {key: getattr(self, key) for key in
                ("model_name", "model_version", "model_run_id")}


class MLflowService:
    """
    Servicio para interactuar con MLflow y gestionar modelos de ML.

    Características:
    - Carga y cache de modelos en memoria
    - Predicciones individuales y batch
    - Recarga inteligente de modelos (solo si cambia el alias aprobado)
    - Verificación de conectividad con MLflow
    """

    _MAX_REGISTERED_MODELS: int = settings.mlflow_max_registered_models

    def __init__(
        self,
        tracking_uri: str,
        experiment_prefix: str = "rnd-forest-",
        preload: bool = True,
    ):
        """
        Inicializa el servicio MLflow.

        Args:
            tracking_uri: URL del servidor MLflow
            experiment_prefix: Prefijo de los nombres de modelos
            preload: Si precarga todos los modelos disponibles
        """
        self.tracking_uri = tracking_uri
        self.experiment_prefix = experiment_prefix
        self.preload = preload

        self._model_cache: dict[str, Any] = {}
        self._model_versions: dict[str, str] = {}
        self._info_cache: dict[str, dict] = {}
        self._dashboard_cache: dict[str, tuple[str, str]] = {}

        self._cache_lock = threading.RLock()

        mlflow.set_tracking_uri(tracking_uri)

    def startup(self) -> None:
        """Precarga modelos si está habilitado."""
        if not self.preload:
            logger.info("⏸️  Precarga desactivada — modelos se cargarán bajo demanda")
            return

        available = self.get_available_models()

        if not available:
            logger.warning("⚠️  No se encontraron modelos en MLflow")
            logger.warning("   Los modelos se cargarán bajo demanda")
            return

        logger.info("📦 Modelos disponibles en MLflow: %d", len(available))
        logger.info("⏳ Precargando modelos...")

        loaded = 0
        failed = 0

        for variety in available:
            try:
                if self._load_model_if_new_version(variety):
                    loaded += 1
            except Exception as exc:
                failed += 1
                logger.debug("No se pudo cargar modelo '%s': %s", variety, exc, exc_info=True)

        if loaded > 0:
            logger.info("✅ Precarga completada: %d modelos cargados", loaded)
        if failed > 0:
            logger.warning("⚠️  %d modelos fallaron (se cargarán bajo demanda)", failed)

    def shutdown(self) -> None:
        """Limpia caches al detener el servicio."""
        with self._cache_lock:
            self._model_cache.clear()
            self._model_versions.clear()
            self._info_cache.clear()
            self._dashboard_cache.clear()
        logger.info("MLflow service shut down")

    def get_available_models(self) -> list[str]:
        """
        Obtiene la lista de modelos registrados en MLflow.

        Returns:
            Lista de nombres de variedades disponibles
        """
        try:
            client = mlflow.tracking.MlflowClient()
            registered_models = client.search_registered_models(
                max_results=self._MAX_REGISTERED_MODELS
            )

            available = []
            for model in registered_models:
                if model.name.startswith(self.experiment_prefix):
                    variety = model.name[len(self.experiment_prefix) :]
                    if self.get_latest_version_info(variety) is not None:
                        available.append(variety)

            return sorted(available)
        except Exception as exc:
            logger.error("Error consultando modelos disponibles: %s", exc, exc_info=True)
            return []

    def is_loaded(self, variety: str) -> bool:
        """Verifica si un modelo está cargado en memoria."""
        return variety in self._model_cache

    @property
    def models_loaded(self) -> int:
        """Cantidad de modelos cargados en memoria."""
        return len(self._model_cache)

    async def check_connection(self) -> bool:
        """Verifica que el servidor MLflow responde (async para no bloquear)."""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.tracking_uri}/health", timeout=2.0)
                return response.status_code == 200
        except Exception:
            return False

    async def reload_models(self) -> dict:
        """
        Recarga modelos cuyo alias aprobado cambió en MLflow.

        Cada variedad resuelve el alias y su run sin mirar versiones pending.

        Returns:
            Diccionario con información del reload:
            {
                'models_loaded': int,
                'models_available': int,
                'summary': {'loaded', 'updated', 'unchanged', 'failed'},
                'models': [{'variety', 'version', 'status', 'message'}]
            }
        """
        loop = asyncio.get_running_loop()
        available = await loop.run_in_executor(None, self.get_available_models)
        logger.info("♻️  Verificando versiones de %d modelos...", len(available))

        models_info = []
        summary = {"loaded": 0, "updated": 0, "unchanged": 0, "failed": 0}

        for variety in sorted(set(available) | set(self._model_cache)):
            try:
                info = await loop.run_in_executor(None, self._reload_single_variety, variety)
                models_info.append(info)
                summary[info["status"]] += 1
            except Exception as exc:
                logger.error("Error recargando '%s': %s", variety, exc, exc_info=True)
                models_info.append(
                    {
                        "variety": variety,
                        "version": "N/A",
                        "status": "failed",
                        "message": str(exc),
                    }
                )
                summary["failed"] += 1

        self._log_reload_summary(summary)

        return {
            "models_loaded": len(self._model_cache),
            "models_available": len(available),
            "summary": summary,
            "models": sorted(models_info, key=lambda x: x["variety"]),
        }

    async def predict_with_std(
        self,
        variety: str,
        features_df: pd.DataFrame,
    ) -> tuple[list[float], list[float] | None]:
        """Como `predict` pero devuelve ademas la std por fila.

        El pipeline de produccion es un `OOFEnsembleRegressor` (K=5 pipelines
        internos); la dispersion entre sus K predicciones es un proxy directo
        de incertidumbre del modelo (ver oof_ensemble.predict_with_std). La
        autopsia de errores 2026-06-11 mostro que el peor 5% del OOF son
        picos de temporada (sep/oct) impredecibles con las features actuales:
        esos errores no se pueden eliminar, pero SI senalizar — std alta =>
        revisar manualmente.

        Devuelve (preds, stds). `stds` es None si el modelo cargado no expone
        `predict_with_std` (p.ej. un pickle legacy pre-ensemble): los callers
        degradan a la respuesta sin banda, sin romper.
        """
        loop = asyncio.get_running_loop()
        try:
            preds, stds = await loop.run_in_executor(
                None, self._get_and_predict_with_std, variety, features_df
            )
            return (
                [float(p) for p in preds],
                [float(s) for s in stds] if stds is not None else None,
            )
        except (ModelNotAvailableError, PredictionError):
            raise
        except Exception as exc:
            raise PredictionError(variety, str(exc)) from exc

    def _get_and_predict_with_std(self, variety: str, df: pd.DataFrame):
        """Version con incertidumbre de `_get_and_predict` (threadpool).

        El modelo cacheado es un pyfunc wrapper; el sklearn real (el
        OOFEnsembleRegressor) vive en `_model_impl.sklearn_model`.

        Solo metadata temporal empírica habilita bandas. Modelos legacy sin ella
        conservan predicción puntual y devuelven incertidumbre ausente.
        """
        model = self._get_or_load(variety)
        impl = getattr(model, "_model_impl", None)
        skl = getattr(impl, "sklearn_model", None) if impl is not None else None
        target = skl if skl is not None else model
        try:
            return predict_with_halfwidths(target, df)
        except Exception as exc:
            raise PredictionError(variety, str(exc)) from exc

    def get_model_info(self, variety: str) -> dict:
        """Obtiene información y métricas del modelo.

        El resultado se cachea por variedad y se invalida automáticamente
        cuando `_load_version_if_needed` carga una versión nueva (vía reload o
        lazy-load), así que tras un `reload_models` que actualice la variedad
        el dashboard `/varieties/{v}` deja de servir métricas viejas. El fetch
        (red a MLflow) se hace FUERA del lock para no serializar round-trips de
        variedades distintas; el lock solo protege el read-modify-write del
        cache.
        """
        return self._fetch_model_info(variety)

    def get_winner_dashboard_html(self, variety: str) -> str:
        """Devuelve el HTML del reporte gerencial `Winner_<VARIETY>.html`.

        Localiza el run_id de la versión aprobada por alias en
        MLflow y descarga el artifact `winner_dashboard/Winner_<VARIETY>.html`
        a un directorio temporal del proceso. Cachea en memoria por (variety, run_id)
        para no rebajar el archivo en cada request.

        Raises:
            ModelNotAvailableError: si no hay versión registrada en MLflow.
            FileNotFoundError: si el run no contiene el artifact esperado.
        """
        with self._cache_lock:
            cache = self._dashboard_cache.get(variety)
        version_info = self.get_latest_version_info(variety)
        if not version_info:
            raise ModelNotAvailableError(variety)

        run_id = version_info["run_id"]
        if cache and cache[0] == run_id:
            return cache[1]

        try:
            client = mlflow.tracking.MlflowClient()
            entries = client.list_artifacts(run_id, "winner_dashboard")
            htmls = [e.path for e in entries if e.path.lower().endswith(".html")]
            if not htmls:
                raise FileNotFoundError(f"Sin .html en winner_dashboard del run {run_id}")
            artifact_path = next((p for p in htmls if variety.upper() in p.upper()), htmls[0])
            local = mlflow.artifacts.download_artifacts(
                run_id=run_id,
                artifact_path=artifact_path,
            )
        except FileNotFoundError:
            raise
        except Exception as exc:
            raise FileNotFoundError(
                f"No se pudo obtener el reporte HTML del run {run_id}: {exc}"
            ) from exc

        with open(local, encoding="utf-8") as fh:
            html = fh.read()

        with self._cache_lock:
            self._dashboard_cache[variety] = (run_id, html)
        return html

    def _invalidate(self, variety: str) -> None:
        with self._cache_lock:
            self._model_cache.pop(variety, None)
            self._model_versions.pop(variety, None)
            self._info_cache.pop(variety, None)
            self._dashboard_cache.pop(variety, None)

    def get_snapshot(self, variety: str) -> ServingSnapshot:
        """Resuelve aprobación por solicitud; una caída de registry bloquea el serving.

        Un fallo transitorio no borra la caché, pero tampoco autoriza servirla.
        Una revocación confirmada sí la invalida. El objeto retornado permanece
        fijado aunque otra solicitud recargue una versión posterior.
        """
        with self._cache_lock:
            try:
                info = self.get_latest_version_info(variety, strict=True)
            except Exception as exc:
                raise ModelNotAvailableError(variety) from exc
            if info is None:
                self._invalidate(variety)
                raise ModelNotAvailableError(variety)
            self._load_version_if_needed(variety, info["version"])
            model = self._model_cache[variety]
            impl = getattr(model, "_model_impl", None)
            target = getattr(impl, "sklearn_model", model)
            return ServingSnapshot(model, target, f"{self.experiment_prefix}{variety}",
                                   info["version"], info["run_id"])

    def _get_or_load(self, variety: str) -> Any:
        return self.get_snapshot(variety).model

    async def predict_with_context(self, variety: str, df: pd.DataFrame):
        def predict():
            snapshot = self.get_snapshot(variety)
            preds, widths = predict_with_halfwidths(snapshot.target, df)
            return list(map(float, preds)), None if widths is None else list(map(float, widths)), snapshot
        return await asyncio.get_running_loop().run_in_executor(None, predict)

    def _fetch_latest_run(self, variety: str) -> tuple[Any, Any] | None:
        """Consulta la versión aprobada (`champion`) y su run.

        Centraliza el round-trip (`get_model_version_by_alias` + `get_run`) que
        comparten `get_latest_version_info` y `_fetch_model_info`, evitando
        dos llamadas distintas que pedían lo mismo. Devuelve `(version, run)`
        o `None` si la variedad no tiene versión aprobada. No atrapa
        excepciones: cada caller decide cómo degradar.
        """
        client = mlflow.tracking.MlflowClient()
        model_name = f"{self.experiment_prefix}{variety}"
        approved = None
        for alias in ("champion", "production"):
            try:
                approved = client.get_model_version_by_alias(model_name, alias)
                break
            except mlflow.exceptions.MlflowException as exc:
                if exc.error_code != "RESOURCE_DOES_NOT_EXIST":
                    raise
                continue
        if approved is None:
            return None
        if approved.run_id is None:
            logger.warning("Alias aprobado sin run_id para '%s'", model_name)
            return None
        run = client.get_run(approved.run_id)
        return approved, run

    def get_latest_version_info(self, variety: str, *, strict: bool = False) -> ModelVersionInfo | None:
        """Versión aprobada + run_id + params en una sola consulta a MLflow.

        Público porque colaboradores externos (p. ej. `DriftService`)
        necesitan el run_id de la versión aprobada para invalidar su cache
        por (variety, run_id); exponerlo evita que alcancen un método
        privado de esta clase.

        Returns:
            ModelVersionInfo o None si no hay versión registrada.
        """
        try:
            fetched = self._fetch_latest_run(variety)
            if fetched is None:
                return None

            latest, run = fetched
            run_metrics = run.data.metrics
            run_params = run.data.params

            best_params = {
                k.replace("best_", ""): v
                for k, v in run_params.items()
                if k.startswith(("regressor__", "preprocessor__", "best_"))
            }

            params = {
                "version": latest.version,
                "run_id": run.info.run_id,
                "model_type": run_params.get("model_type", "unknown"),
                "best_params": best_params,
                "metrics": {
                    "test_mae": run_metrics.get("nested_cv_mae_mean"),
                    "test_r2": run_metrics.get("nested_cv_r2_mean"),
                    "test_mape": run_metrics.get("business_oof_mape"),
                    "train_mae": run_metrics.get("nested_cv_mae_train_mean"),
                    "train_r2": run_metrics.get("full_model_r2"),
                    "train_mape": run_metrics.get("business_insample_mape"),
                },
            }

            return ModelVersionInfo(
                version=latest.version,
                run_id=latest.run_id,
                params=params,
            )
        except Exception as exc:
            if strict:
                raise
            logger.warning(
                "Error consultando versión/params para '%s': %s",
                variety,
                exc,
                exc_info=True,
            )
            return None

    def _load_model_if_new_version(self, variety: str) -> bool:
        """
        Carga el modelo solo si hay una nueva versión.

        Usa get_latest_version_info para obtener la versión con una
        única llamada a MLflow.

        Raises:
            ModelNotAvailableError: Si no se encuentra versión registrada
        """
        version_info = self.get_latest_version_info(variety)
        if not version_info:
            raise ModelNotAvailableError(variety)

        return self._load_version_if_needed(variety, version_info["version"])

    def _load_version_if_needed(self, variety: str, latest_version: str) -> bool:
        """
        Carga la versión indicada solo si difiere de la cacheada.

        Returns:
            True si se cargó una nueva versión, False si ya estaba al día.

        Raises:
            ModelNotAvailableError: Si falla la carga desde MLflow
        """
        with self._cache_lock:
            cached_version = self._model_versions.get(variety)

            if cached_version == latest_version:
                return False

            try:
                model_name = f"{self.experiment_prefix}{variety}"
                uri = f"models:/{model_name}/{latest_version}"

                if cached_version:
                    logger.info(
                        "🔄 Actualizando '%s': v%s → v%s",
                        variety,
                        cached_version,
                        latest_version,
                    )
                else:
                    logger.info("📥 Cargando '%s' v%s", variety, latest_version)

                model = mlflow.pyfunc.load_model(uri)
                self._model_cache[variety] = model
                self._model_versions[variety] = latest_version
                self._info_cache.pop(variety, None)

                return True

            except mlflow.exceptions.MlflowException as exc:
                logger.error("❌ No se pudo cargar '%s': %s", variety, exc)
                raise ModelNotAvailableError(variety) from exc

    def _reload_single_variety(self, variety: str) -> dict:
        """
        Verifica y recarga el modelo de una variedad si hay nueva versión.

        Returns:
            Dict con variety, version, status y message.

        Raises:
            ModelNotAvailableError: Si falla la carga desde MLflow
        """
        version_info = self.get_latest_version_info(variety, strict=True)
        if not version_info:
            self._invalidate(variety)
            return {
                "variety": variety,
                "version": "N/A",
                "status": "failed",
                "message": "No se encontró versión en MLflow",
            }

        latest_version = version_info["version"]
        params = version_info["params"]
        cached_version = self._model_versions.get(variety)
        loaded = self._load_version_if_needed(variety, latest_version)

        if loaded:
            if cached_version:
                return {
                    "variety": variety,
                    "version": latest_version,
                    "status": "updated",
                    "message": f"Actualizado de v{cached_version} a v{latest_version}",
                    "training_params": params,
                }
            return {
                "variety": variety,
                "version": latest_version,
                "status": "loaded",
                "message": "Cargado exitosamente",
                "training_params": params,
            }

        return {
            "variety": variety,
            "version": latest_version,
            "status": "unchanged",
            "message": "Ya está en la versión aprobada",
            "training_params": params,
        }

    def _log_reload_summary(self, summary: dict) -> None:
        """Registra el resumen de una operación de recarga."""
        if summary["loaded"] > 0 or summary["updated"] > 0:
            logger.info("✅ %d nuevos, %d actualizados", summary["loaded"], summary["updated"])
        if summary["unchanged"] > 0:
            logger.info("⏭️  %d sin cambios", summary["unchanged"])
        if summary["failed"] > 0:
            logger.warning("❌ %d fallaron", summary["failed"])

    def _fetch_model_info(self, variety: str) -> dict:
        """Info del modelo desde el REGISTRY (no in-memory): version, model_type,
        métricas curadas y best_params. Reusa `get_latest_version_info` (una sola
        consulta) y alimenta el dashboard MLOps de `GET /varieties/{variety}`.

        Devuelve `{}` si no hay versión registrada.
        """
        info = self.get_latest_version_info(variety)
        if info is None:
            return {}
        params = info["params"]
        try:
            version = int(params["version"])
        except (TypeError, ValueError):
            version = None
        return {
            "version": version,
            "model_name": f"{self.experiment_prefix}{variety}",
            "model_run_id": info["run_id"],
            "loaded_version": self._model_versions.get(variety),
            "model_type": params.get("model_type"),
            "metrics": {k: v for k, v in params["metrics"].items() if v is not None},
            "best_params": params.get("best_params", {}),
        }


    def get_group_diagnostics(self, variety: str) -> dict:
        import json
        import tempfile
        from pathlib import Path

        info = self.get_latest_version_info(variety, strict=True)
        if info is None:
            raise ModelNotAvailableError(variety)
        client = mlflow.tracking.MlflowClient()
        run = client.get_run(info["run_id"])
        response = {"variety": variety, "model_version": info["version"],
                    "model_run_id": info["run_id"],
                    "model_type": info["params"].get("model_type", "unknown"),
                    "weight_policy": run.data.params.get("sample_weight_policy"),
                    "available": False, "report": None}
        entries = client.list_artifacts(info["run_id"], "diagnostics")
        if not any(item.path == "diagnostics/groups_oof.json" for item in entries):
            return response
        with tempfile.TemporaryDirectory(prefix="group-diagnostics-") as directory:
            path = client.download_artifacts(info["run_id"], "diagnostics/groups_oof.json", directory)
            response["report"] = json.loads(Path(path).read_text())
        response["available"] = True
        return response
