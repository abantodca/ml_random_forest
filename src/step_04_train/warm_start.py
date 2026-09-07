"""Warm-start de Optuna desde el campeon ya registrado (2026-06-25).

Lee los `best_params` del modelo `rnd-forest-<variety>` que ya vive en el
MLflow Model Registry y los devuelve listos para `study.enqueue_trial(...)`.
Asi el tuning ARRANCA desde la configuracion que ya funciona y el resto de
los trials solo busca MEJORARLA, en vez de re-explorar a ciegas. Es el
mecanismo concreto de "usar lo ya entrenado para mejorar lo que tenemos".

Si no hay con que sembrar (variedad nueva, registry vacio, campeon de otro
backend, o cualquier fallo) devuelve None y el caller arranca en frio.

Decisiones de ROBUSTEZ y SEGURIDAD (lo que lo hace seguro):
  - Lee SOLO `run.data.params` (strings planos). NUNCA descarga ni
    deserializa el `.joblib` del modelo -> cero superficie de ejecucion de
    codigo arbitrario por pickle (el propio MLflow advierte de ese riesgo
    al guardar sklearn). El warm-start no toca artefactos binarios.
  - TODO va envuelto en try/except -> ante red caida, auth vencida, registry
    file://, parse roto, etc. se absorbe con warning y se arranca en frio.
    El warm-start jamas rompe un training (mismo contrato que
    _temporal_honesty_check).
  - Solo siembra si el campeon previo es del MISMO backend (signature-check
    por una clave exclusiva del espacio). Evita meter params de lgb en un
    estudio xgb (y viceversa).
  - Ajusta profundidad y hojas a los límites vigentes para el tamaño de
    entrenamiento y convierte las hojas a la coordenada normalizada de búsqueda.
  - Filtra a claves del search space (descarta metadata: git commit, sha,
    n_rows, perfil de tuning...).
  - Normaliza cada valor contra la distribucion vigente de su clave (MLflow
    devuelve strings, y un campeon reconciliado guardo los bools como '1.0';
    sembrar eso tal cual puede invalidar el trial; _ValidatedSeed lo normaliza).
  - Toggle por env `WARM_START_FROM_REGISTRY` (default ON) para apagarlo sin
    rebuild si hiciera falta.
"""

from __future__ import annotations

import math
from typing import Any, cast

from src import config
from src.utils.model_registry import SERVING_ALIASES, registered_model_name

_SIGNATURE_KEY: dict[str, str] = {
    "lgb": "regressor__regressor__num_leaves",
    "xgb": "regressor__regressor__grow_policy",
}
_LEAVES_KEY: dict[str, str] = {
    "lgb": "regressor__regressor__num_leaves",
    "xgb": "regressor__regressor__max_leaves",
}
_DEPTH_KEY = "regressor__regressor__max_depth"
_SPACE_PREFIXES = ("regressor__", "preprocessor__")


def _coerce(value: str) -> object:
    """Convierte un param de MLflow (siempre string) a su tipo nativo.

    Orden importa: bool antes que int/float (para no mapear 'True'->error),
    int antes que float (max_depth='5' debe ser int, no 5.0), y string como
    fallback (categoricas: 'percentile', 'depthwise'). Ninguna categorica del
    espacio es numerica, asi que esta heuristica es segura aqui.
    """
    if value == "True":
        return True
    if value == "False":
        return False
    if value.lstrip("-").isdigit():
        return int(value)
    try:
        return float(value)
    except ValueError:
        return value


class _ValidatedSeed:
    """Recorre la rama real del espacio y normaliza todos sus parámetros."""

    def __init__(self, values, model_type, n_rows):
        self.values = values
        self.model_type = model_type
        self.n_rows = n_rows
        self.params = {}

    def suggest_categorical(self, name, choices):
        raw = self.values.get(name)
        value = next((c for c in choices if str(c) == str(raw) or c == raw), choices[0])
        self.params[name] = value
        return value

    def suggest_float(self, name, low, high, *, log=False):
        from src.step_04_train.search_spaces import LEAF_FRACTION, caps_for_n, leaves_bounds

        raw = self.values.get(name)
        if name == LEAF_FRACTION and raw is None:
            leaves = self.values.get(_LEAVES_KEY.get(self.model_type))
            if leaves is not None:
                _, cap, _ = caps_for_n(self.n_rows)
                lo, hi = leaves_bounds(self.model_type, self.params[_DEPTH_KEY], cap)
                try:
                    raw = (float(leaves) - lo) / (hi - lo) if hi > lo else 0.0
                except (TypeError, ValueError):
                    raw = None
        default = math.sqrt(low * high) if log else (low + high) / 2
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = default
        if not math.isfinite(value):
            value = default
        value = max(low, min(high, value))
        self.params[name] = value
        return value

    def suggest_int(self, name, low, high, *, log=False):
        value = int(round(self.suggest_float(name, low, high, log=log)))
        self.params[name] = value
        return value


def _clip_to_grid(params: dict, model_type: str, n_rows: int | None = None) -> dict:
    """Normaliza contra la rama y los límites efectivos, incluida capacidad por n."""
    from src.step_04_train.search_spaces import suggest_full_params

    trial = _ValidatedSeed(params, model_type, n_rows)
    suggest_full_params(cast(Any, trial), model_type, n_rows=n_rows)
    return trial.params


def _is_same_backend(space_params: dict, model_type: str) -> bool:
    """True si los params del campeon corresponden al backend que se va a tunear
    (la clave-firma del espacio esta presente)."""
    sig = _SIGNATURE_KEY.get(model_type)
    return bool(sig and sig in space_params)


def _fetch_champion_space(client, model_name: str) -> tuple[dict, str, str, dict] | None:
    """(params del search space, version, run_id, metrics) del campeón servido
    por alias, o None si no hay alias servido. Filtra metadata (git/sha/n_rows...):
    deja solo las claves del espacio (regressor__/preprocessor__). `metrics` trae
    las metricas del run (para el guard anti-overfit del caller)."""
    from mlflow.exceptions import MlflowException

    latest = None
    for alias in SERVING_ALIASES:
        try:
            latest = client.get_model_version_by_alias(model_name, alias)
            break
        except MlflowException as exc:
            if getattr(exc, "error_code", "") != "RESOURCE_DOES_NOT_EXIST":
                raise
    if latest is None:
        return None
    run_data = client.get_run(latest.run_id).data
    raw = run_data.params or {}
    space = {k: v for k, v in raw.items() if k.startswith(_SPACE_PREFIXES)}
    return space, latest.version, latest.run_id, dict(run_data.metrics or {})


def _prev_champion_overfit(metrics: dict) -> bool:
    """True si el campeon registrado quedo con gap_rel sobre el gate vigente.

    Guard 2026-07-01: un campeon puede registrarse CON warning de overfitting
    (el gap no bloquea, solo el MAPE). Sembrar la ronda final con esa config
    empuja al proximo reentreno hacia la MISMA zona memorizada — perpetua el
    overfit entre reentrenos. Si el gap_rel del run registrado supera
    CHAMPION_MAX_GAP_REL, mejor arranque frio (el TPE + los caps n-aware
    vigentes buscan una zona sana). Sin metricas suficientes -> False
    (no bloquea; fail-open como todo el warm-start).
    """
    gap = metrics.get("nested_cv_gap_mean")
    mae_test = metrics.get("nested_cv_mae_mean")
    if gap is None or mae_test is None or not mae_test > 0:
        return False
    return (abs(float(gap)) / float(mae_test)) > config.CHAMPION_MAX_GAP_REL


def build_warm_start_params(
    variety: str | None, model_type: str, logger, n_rows: int | None = None
) -> dict | None:
    """Params del campeon registrado para sembrar Optuna, o None (arranque frio).

    Orquesta: guard -> fetch (MLflow) -> mismo backend -> coerce + clip. Nunca
    lanza: cualquier problema -> warning + None (contrato fail-open).
    """
    if not config.WARM_START_FROM_REGISTRY or not variety:
        return None

    tag = f"[{variety}/{model_type}] warm-start"
    model_name = registered_model_name(variety)
    try:
        import mlflow

        fetched = _fetch_champion_space(mlflow.tracking.MlflowClient(), model_name)
        if fetched is None:
            logger.info(f"{tag}: sin modelo previo en Registry ({model_name}); arranque en frio.")
            return None

        space, version, run_id, prev_metrics = fetched
        if not _is_same_backend(space, model_type):
            logger.info(f"{tag}: el campeon {model_name} v{version} es de otro backend; frio.")
            return None
        if _prev_champion_overfit(prev_metrics):
            logger.info(
                f"{tag}: campeon previo {model_name} v{version} registro con gap_rel sobre "
                f"el gate ({config.CHAMPION_MAX_GAP_REL}); NO se siembra su config "
                f"(evita perpetuar el overfit). Arranque en frio."
            )
            return None

        seed = _clip_to_grid({k: _coerce(v) for k, v in space.items()}, model_type, n_rows)
        from src.step_04_train.search_spaces import materialize_params

        actual = materialize_params(seed, model_type, n_rows)
        dropped = len(set(space) - set(actual))
        logger.info(
            f"{tag} ON | siembra desde {model_name} v{version} (run={run_id[:8]}) | "
            f"{len(seed)} params (depth={seed.get(_DEPTH_KEY)}, "
            f"leaves={actual.get(_LEAVES_KEY.get(model_type, ''))})"
            + (f" | {dropped} descartados (fuera del espacio vigente)" if dropped else "")
        )
        return seed
    except Exception as exc:
        logger.warning(f"{tag} fallo (arranque en frio): {exc}")
        return None
